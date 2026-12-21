"""Concurrency-safe, permanent barcode numbering & product metadata helpers."""

from __future__ import annotations

import re
from contextlib import contextmanager
from typing import Any

import frappe
from frappe import _
from frappe.utils import cint, flt


def compute_gs1_mod10_check_digit(digits: str) -> int:
    clean = str(digits or "").strip()
    if not clean.isdigit():
        raise ValueError(f"GS1 input must be numeric, got '{clean}'")
    total = sum(
        int(d) * (3 if i % 2 == 0 else 1)
        for i, d in enumerate(reversed(clean))
    )
    return (10 - (total % 10)) % 10


def validate_gs1_check_digit(barcode: str) -> bool:
    clean = str(barcode or "").strip()
    if not clean.isdigit() or len(clean) < 8:
        return False
    return compute_gs1_mod10_check_digit(clean[:-1]) == int(clean[-1])


def is_barcode_taken(barcode: str, exclude_item_code: str | None = None) -> bool:
    """Return True if barcode exists in Barcode Registry or tabItem Barcode."""
    clean = str(barcode or "").strip()
    if not clean:
        return True

    reg_item = frappe.db.get_value("Barcode Registry", clean, "item_code")
    if reg_item:
        # Even if deleted/discontinued, a registered barcode is never reused for another item.
        if not exclude_item_code or reg_item != exclude_item_code:
            return True

    rows = frappe.db.sql(
        "SELECT parent FROM `tabItem Barcode` WHERE barcode = %s",
        (clean,),
        as_dict=True,
    )
    for row in rows:
        if not exclude_item_code or row.parent != exclude_item_code:
            return True

    return False


@contextmanager
def _barcode_allocation_lock(timeout_sec: int = 10):
    """Acquire a database-level named lock for concurrency-safe sequence allocation."""
    lock_name = f"barcode_erp_alloc_{frappe.local.site}"
    acquired = frappe.db.sql("SELECT GET_LOCK(%s, %s)", (lock_name, timeout_sec))[0][0]
    if not acquired:
        frappe.throw(_("Could not acquire barcode allocation lock. Please retry."))
    try:
        yield
    finally:
        try:
            frappe.db.sql("SELECT RELEASE_LOCK(%s)", (lock_name,))
        except Exception:
            pass


def extract_item_metadata(item_doc) -> dict[str, Any]:
    """Extract Size, Colour, Article Number, MRP, and Selling Price for an Item."""
    size = ""
    colour = (item_doc.get("custom_clothing_colour") or "").strip()
    if not colour and item_doc.get("variant_of"):
        colour = (
            frappe.db.get_value("Item", item_doc.variant_of, "custom_clothing_colour") or ""
        ).strip()
    for attr in item_doc.get("attributes") or []:
        attr_name = (attr.attribute or "").strip().lower()
        val = (attr.attribute_value or "").strip()
        if not val:
            continue
        if attr_name in ("size", "apparel size", "garment size", "clothing size"):
            size = val
        elif not colour and attr_name in ("colour", "color", "shade"):
            colour = val

    article_number = (
        item_doc.get("custom_article_number")
        or item_doc.get("custom_clothing_style_code")
        or item_doc.get("variant_of")
        or item_doc.item_code
    )
    if item_doc.get("variant_of") and not item_doc.get("custom_article_number"):
        parent_style = frappe.db.get_value(
            "Item",
            item_doc.variant_of,
            ["custom_article_number", "custom_clothing_style_code"],
            as_dict=True,
        )
        if parent_style:
            article_number = (
                parent_style.get("custom_article_number")
                or parent_style.get("custom_clothing_style_code")
                or item_doc.variant_of
            )

    selling_price = flt(
        frappe.db.get_value(
            "Item Price",
            {"item_code": item_doc.item_code, "selling": 1},
            "price_list_rate",
        )
        or item_doc.get("standard_rate")
        or 0
    )
    mrp = flt(item_doc.get("custom_mrp") or selling_price or 0)

    return {
        "article_number": str(article_number or item_doc.item_code).strip(),
        "size": size,
        "colour": colour,
        "mrp": mrp,
        "selling_price": selling_price,
    }


def allocate_next_barcode(item_doc) -> tuple[str, str]:
    """Allocate a guaranteed-unique, permanent barcode and symbology for an Item."""
    settings = frappe.get_single("Barcode Settings")
    strategy = settings.numbering_strategy or "Sequential Numeric"
    symbology = settings.barcode_symbology or "Code 128"

    with _barcode_allocation_lock():
        if strategy == "GS1 EAN-13 (Requires Prefix)":
            prefix = (settings.gs1_company_prefix or "").strip()
            if not prefix.isdigit() or not (6 <= len(prefix) <= 10):
                frappe.throw(
                    _("Valid GS1 Company Prefix (6-10 digits) is required for GS1 EAN-13 strategy.")
                )
            seq = cint(settings.next_sequence_number or 1)
            item_digits_len = 12 - len(prefix)
            while True:
                body = f"{prefix}{str(seq).zfill(item_digits_len)}"
                if len(body) > 12:
                    frappe.throw(_("GS1 sequence overflow for prefix {0}.").format(prefix))
                candidate = f"{body}{compute_gs1_mod10_check_digit(body)}"
                seq += 1
                if not is_barcode_taken(candidate, exclude_item_code=item_doc.item_code):
                    break
            frappe.db.set_single_value("Barcode Settings", "next_sequence_number", seq)
            return candidate, "EAN-13"

        if strategy == "Article-Variant SKU":
            meta = extract_item_metadata(item_doc)
            clean_art = re.sub(r"[^A-Za-z0-9]", "", meta["article_number"]).upper()[:14]
            clean_col = re.sub(r"[^A-Za-z0-9]", "", meta["colour"]).upper()[:4]
            clean_size = re.sub(r"[^A-Za-z0-9]", "", meta["size"]).upper()[:4]
            parts = [p for p in (clean_art, clean_col, clean_size) if p]
            base = "-".join(parts) if parts else re.sub(r"[^A-Za-z0-9_-]", "-", item_doc.item_code).upper()
            candidate = base
            suffix = 1
            while is_barcode_taken(candidate, exclude_item_code=item_doc.item_code):
                candidate = f"{base}-{suffix}"
                suffix += 1
            return candidate, "Code 128"

        # Default: Sequential Numeric (Code 128)
        prefix = re.sub(r"[^A-Za-z0-9]", "", (settings.barcode_prefix or "CLB").strip()).upper()
        seq = cint(settings.next_sequence_number or 100001)
        while True:
            candidate = f"{prefix}{str(seq).zfill(6)}"
            seq += 1
            if not is_barcode_taken(candidate, exclude_item_code=item_doc.item_code):
                break
        frappe.db.set_single_value("Barcode Settings", "next_sequence_number", seq)
        return candidate, (symbology if symbology == "Code 128" else "Code 128")
