"""Automatic, permanent barcode generation & Item lifecycle hooks."""

from __future__ import annotations

import json
from typing import Any

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from warehouse_erp.barcode_numbering import (
    allocate_next_barcode,
    extract_item_metadata,
    is_barcode_taken,
    validate_gs1_check_digit,
)


def log_barcode_audit(
    event_type: str,
    barcode: str | None = None,
    item_code: str | None = None,
    reference_doctype: str | None = None,
    reference_name: str | None = None,
    quantity: int = 1,
    details: str | None = None,
) -> None:
    try:
        frappe.get_doc(
            {
                "doctype": "Barcode Audit Log",
                "event_type": event_type,
                "barcode": barcode or "",
                "item_code": item_code or "",
                "user": frappe.session.user,
                "event_timestamp": now_datetime(),
                "reference_doctype": reference_doctype or "",
                "reference_name": reference_name or "",
                "quantity": cint(quantity or 1),
                "details": (details or "")[:500],
            }
        ).insert(ignore_permissions=True)
    except Exception:
        frappe.log_error(frappe.get_traceback(), "Barcode Audit Log Error")


def _upsert_barcode_registry(item_doc, barcode: str, barcode_type: str, event_type: str = "Generated") -> None:
    meta = extract_item_metadata(item_doc)
    status = "Discontinued" if cint(item_doc.get("disabled")) else "Active"

    if frappe.db.exists("Barcode Registry", barcode):
        reg = frappe.get_doc("Barcode Registry", barcode)
        if reg.item_code != item_doc.item_code:
            frappe.throw(
                _("Barcode '{0}' is permanently assigned to item '{1}' and cannot be reassigned.").format(
                    barcode, reg.item_code
                )
            )
        reg.item_name = item_doc.item_name
        reg.article_number = meta["article_number"]
        reg.brand = item_doc.brand
        reg.item_group = item_doc.item_group
        reg.size = meta["size"]
        reg.colour = meta["colour"]
        reg.mrp = meta["mrp"]
        reg.selling_price = meta["selling_price"]
        reg.packed_on_date = item_doc.get("custom_packed_on_date") or reg.packed_on_date
        reg.status = status
        reg.save(ignore_permissions=True)
        return

    frappe.get_doc(
        {
            "doctype": "Barcode Registry",
            "barcode": barcode,
            "barcode_type": barcode_type or "Code 128",
            "status": status,
            "item_code": item_doc.item_code,
            "item_name": item_doc.item_name,
            "article_number": meta["article_number"],
            "brand": item_doc.brand,
            "item_group": item_doc.item_group,
            "size": meta["size"],
            "colour": meta["colour"],
            "mrp": meta["mrp"],
            "selling_price": meta["selling_price"],
            "packed_on_date": item_doc.get("custom_packed_on_date"),
            "generated_by": frappe.session.user,
            "generated_on": now_datetime(),
        }
    ).insert(ignore_permissions=True)
    log_barcode_audit(
        event_type=event_type,
        barcode=barcode,
        item_code=item_doc.item_code,
        reference_doctype="Item",
        reference_name=item_doc.item_code,
        details=f"Symbology: {barcode_type}",
    )


def on_item_validate(doc, method=None):
    """Validate barcode uniqueness and preserve existing permanent barcodes."""
    seen_in_doc = set()
    for row in doc.get("barcodes") or []:
        bcode = (row.barcode or "").strip()
        if not bcode:
            continue
        row.barcode = bcode
        if bcode in seen_in_doc:
            frappe.throw(_("Duplicate barcode '{0}' on the same Item.").format(bcode))
        seen_in_doc.add(bcode)

        if row.barcode_type in ("EAN", "EAN-13", "UPC-A", "EAN-8", "GTIN-14"):
            if not validate_gs1_check_digit(bcode):
                frappe.throw(
                    _("Invalid GS1 check digit for {0} barcode '{1}'.").format(row.barcode_type, bcode)
                )

        if is_barcode_taken(bcode, exclude_item_code=doc.item_code):
            log_barcode_audit(
                "Duplicate Blocked",
                barcode=bcode,
                item_code=doc.item_code,
                details="Blocked duplicate barcode assignment during Item validate.",
            )
            frappe.throw(
                _("Barcode '{0}' is already permanently assigned to another product.").format(bcode)
            )

    # Preserve existing primary barcode if already assigned in DB
    if not doc.is_new():
        existing_primary = frappe.db.get_value("Item", doc.item_code, "custom_primary_barcode")
        if existing_primary:
            # Ensure primary barcode remains in child table if not intentionally removed
            existing_codes = {(r.barcode or "").strip() for r in (doc.get("barcodes") or [])}
            if existing_primary in existing_codes:
                doc.custom_primary_barcode = existing_primary
                return

    if doc.get("barcodes"):
        first = doc.barcodes[0]
        doc.custom_primary_barcode = first.barcode
        doc.custom_barcode_symbology = first.barcode_type or "Code 128"


def _get_clothing_root_group_bounds() -> tuple[str, int, int] | None:
    """Return (root_name, lft, rgt) for the configured Clothing Root Item Group."""
    root = "Apparel"
    if frappe.db.exists("DocType", "Clothing Metadata Settings"):
        val = (frappe.db.get_single_value("Clothing Metadata Settings", "clothing_root_item_group") or "").strip()
        if val:
            root = val
    bounds = frappe.db.get_value("Item Group", root, ["lft", "rgt"], as_dict=True)
    if not bounds:
        return None
    return root, cint(bounds.lft), cint(bounds.rgt)


def _is_apparel_item(item_doc) -> bool:
    """Return True if item_doc belongs to the configured Clothing Root Item Group or its subgroups."""
    item_group = (item_doc.get("item_group") or "").strip() if hasattr(item_doc, "get") else str(item_doc or "").strip()
    if not item_group:
        return False
    try:
        from clothing_metadata.taxonomy import is_clothing_item_group
        return bool(is_clothing_item_group(item_group))
    except ImportError:
        bounds = _get_clothing_root_group_bounds()
        if not bounds:
            return False
        _, root_lft, root_rgt = bounds
        grp_bounds = frappe.db.get_value("Item Group", item_group, ["lft", "rgt"], as_dict=True)
        if not grp_bounds:
            return False
        return root_lft <= cint(grp_bounds.lft) and cint(grp_bounds.rgt) <= root_rgt


def _ensure_item_has_barcode(item_doc, event_type: str = "Generated") -> dict[str, Any]:
    """Ensure a sellable Apparel Item has a permanent barcode; never overwrite an existing one."""
    if cint(item_doc.get("has_variants")):
        return {"item_code": item_doc.item_code, "skipped": True, "reason": "Template item"}
    if not _is_apparel_item(item_doc):
        return {"item_code": item_doc.item_code, "skipped": True, "reason": "Non-apparel item"}

    # If item already has barcodes, preserve the first one and ensure registry sync
    if item_doc.get("barcodes"):
        first = item_doc.barcodes[0]
        bcode = (first.barcode or "").strip()
        btype = first.barcode_type or "Code 128"
        if bcode:
            _upsert_barcode_registry(item_doc, bcode, btype, event_type=event_type)
            if item_doc.get("custom_primary_barcode") != bcode:
                frappe.db.set_value(
                    "Item",
                    item_doc.item_code,
                    {
                        "custom_primary_barcode": bcode,
                        "custom_barcode_symbology": btype,
                    },
                    update_modified=False,
                )
            return {"item_code": item_doc.item_code, "barcode": bcode, "barcode_type": btype, "is_existing": True}

    barcode, symbology = allocate_next_barcode(item_doc)
    meta = extract_item_metadata(item_doc)

    item_doc.append(
        "barcodes",
        {
            "barcode": barcode,
            "barcode_type": "Code-128" if symbology == "Code 128" else symbology,
        },
    )
    item_doc.custom_primary_barcode = barcode
    item_doc.custom_barcode_symbology = symbology
    if not item_doc.get("custom_article_number"):
        item_doc.custom_article_number = meta["article_number"]

    item_doc.flags.ignore_permissions = True
    item_doc.save(ignore_permissions=True)

    _upsert_barcode_registry(item_doc, barcode, symbology, event_type=event_type)
    return {"item_code": item_doc.item_code, "barcode": barcode, "barcode_type": symbology, "is_existing": False}


def on_item_after_insert(doc, method=None):
    settings = frappe.get_single("Barcode Settings")
    if not cint(settings.auto_generate_on_item_create):
        return
    if cint(doc.get("has_variants")):
        return
    if not _is_apparel_item(doc):
        return
    if doc.flags.get("skip_auto_barcode"):
        return
    _ensure_item_has_barcode(doc, event_type="Generated")


def on_item_update(doc, method=None):
    """Sync product metadata changes to Barcode Registry without changing barcode."""
    if cint(doc.get("has_variants")):
        return
    if not _is_apparel_item(doc):
        return
    for row in doc.get("barcodes") or []:
        if row.barcode:
            _upsert_barcode_registry(doc, row.barcode, row.barcode_type or "Code 128")


def on_item_trash(doc, method=None):
    """Mark Barcode Registry entries Deleted so barcode numbers are never reused."""
    regs = frappe.get_all("Barcode Registry", filters={"item_code": doc.item_code}, pluck="name")
    for reg_name in regs:
        frappe.db.set_value("Barcode Registry", reg_name, "status", "Deleted", update_modified=True)
        log_barcode_audit(
            "Item Deleted",
            barcode=reg_name,
            item_code=doc.item_code,
            details="Item deleted; barcode preserved in registry as Deleted to prevent reuse.",
        )


@frappe.whitelist(methods=["POST"])
def generate_barcode_for_item(item_code: str) -> dict[str, Any]:
    """Generate a permanent barcode for an existing Apparel Item if it does not already have one."""
    from warehouse_erp.roles import ROLE_BUSINESS_ADMIN
    from warehouse_erp.security import require_role

    require_role({ROLE_BUSINESS_ADMIN})
    frappe.has_permission("Item", "write", throw=True)
    doc = frappe.get_doc("Item", item_code)
    if cint(doc.has_variants):
        frappe.throw(_("Template items cannot be assigned sellable barcodes. Generate barcodes on variants."))
    if not _is_apparel_item(doc):
        bounds = _get_clothing_root_group_bounds()
        root_name = bounds[0] if bounds else "Apparel"
        frappe.throw(_("Barcodes are only generated for items under {0}.").format(root_name))
    return _ensure_item_has_barcode(doc, event_type="Generated")


@frappe.whitelist()
def get_items_without_barcodes(limit: int = 200) -> list[dict[str, Any]]:
    """Return sellable Apparel items (non-templates) that currently have no barcode."""
    from warehouse_erp.roles import ROLE_BUSINESS_ADMIN
    from warehouse_erp.security import require_role

    require_role({ROLE_BUSINESS_ADMIN})
    frappe.has_permission("Item", "read", throw=True)
    bounds = _get_clothing_root_group_bounds()
    if not bounds:
        return []
    _, root_lft, root_rgt = bounds
    rows = frappe.db.sql(
        """
        SELECT
            i.name AS item_code,
            i.item_name,
            i.brand,
            i.item_group,
            i.variant_of,
            i.custom_article_number,
            i.custom_mrp,
            i.standard_rate
        FROM `tabItem` i
        INNER JOIN `tabItem Group` ig ON ig.name = i.item_group
        LEFT JOIN `tabItem Barcode` ib ON ib.parent = i.name
        WHERE IFNULL(i.has_variants, 0) = 0
          AND IFNULL(i.disabled, 0) = 0
          AND ig.lft >= %s AND ig.rgt <= %s
          AND ib.name IS NULL
        ORDER BY i.creation DESC
        LIMIT %s
        """,
        (root_lft, root_rgt, cint(limit or 200)),
        as_dict=True,
    )
    return rows


@frappe.whitelist(methods=["POST"])
def remove_non_apparel_barcodes() -> dict[str, Any]:
    """Remove Barcode Registry entries (and Item barcodes) for items outside Clothing Root Item Group."""
    from warehouse_erp.roles import ROLE_BUSINESS_ADMIN
    from warehouse_erp.security import require_role

    require_role({ROLE_BUSINESS_ADMIN})
    regs = frappe.get_all("Barcode Registry", fields=["name", "item_code"])
    removed_registry = []
    for reg in regs:
        item_group = frappe.db.get_value("Item", reg.item_code, "item_group") if reg.item_code else None
        if not _is_apparel_item(item_group):
            frappe.delete_doc("Barcode Registry", reg.name, ignore_permissions=True, force=True)
            removed_registry.append({"barcode": reg.name, "item_code": reg.item_code, "item_group": item_group})

    item_rows = frappe.db.sql(
        """
        SELECT DISTINCT i.name AS item_code, i.item_group
        FROM `tabItem` i
        INNER JOIN `tabItem Barcode` ib ON ib.parent = i.name
        """,
        as_dict=True,
    )
    cleared_items = []
    for row in item_rows:
        if not _is_apparel_item(row.item_group):
            frappe.db.delete("Item Barcode", {"parent": row.item_code})
            frappe.db.set_value(
                "Item",
                row.item_code,
                {"custom_primary_barcode": None, "custom_barcode_symbology": None},
                update_modified=False,
            )
            cleared_items.append({"item_code": row.item_code, "item_group": row.item_group})

    frappe.db.commit()
    return {
        "removed_registry_count": len(removed_registry),
        "removed_registry": removed_registry,
        "cleared_items_count": len(cleared_items),
        "cleared_items": cleared_items,
    }


@frappe.whitelist(methods=["POST"])
def sync_existing_barcodes_to_registry() -> dict[str, Any]:
    """Sync all existing Item Barcode rows into Barcode Registry without overwriting."""
    from warehouse_erp.roles import ROLE_BUSINESS_ADMIN
    from warehouse_erp.security import require_role

    require_role({ROLE_BUSINESS_ADMIN})
    rows = frappe.db.sql(
        """
        SELECT DISTINCT parent AS item_code
        FROM `tabItem Barcode`
        """,
        as_dict=True,
    )
    synced = 0
    for row in rows:
        if not frappe.db.exists("Item", row.item_code):
            continue
        doc = frappe.get_doc("Item", row.item_code)
        if cint(doc.has_variants):
            continue
        _ensure_item_has_barcode(doc, event_type="Migrated")
        synced += 1
    frappe.db.commit()
    return {"synced": synced}


@frappe.whitelist(methods=["POST"])
def bulk_generate_missing_barcodes(item_codes: list[str] | str | None = None) -> dict[str, Any]:
    """Bulk-generate permanent barcodes for existing items without barcodes."""
    from warehouse_erp.roles import ROLE_BUSINESS_ADMIN
    from warehouse_erp.security import require_role

    require_role({ROLE_BUSINESS_ADMIN})
    frappe.has_permission("Item", "write", throw=True)
    if isinstance(item_codes, str):
        item_codes = json.loads(item_codes)

    if not item_codes:
        item_codes = [r["item_code"] for r in get_items_without_barcodes(limit=500)]

    generated = []
    skipped = []
    errors = []
    for code in item_codes:
        try:
            doc = frappe.get_doc("Item", code)
            if cint(doc.has_variants):
                skipped.append({"item_code": code, "reason": "Template item"})
                continue
            if doc.get("barcodes"):
                skipped.append({"item_code": code, "reason": "Already has barcode"})
                continue
            res = _ensure_item_has_barcode(doc, event_type="Migrated")
            generated.append(res)
        except Exception as exc:
            errors.append({"item_code": code, "error": str(exc)})

    return {
        "generated_count": len(generated),
        "skipped_count": len(skipped),
        "error_count": len(errors),
        "generated": generated,
        "skipped": skipped,
        "errors": errors,
    }
