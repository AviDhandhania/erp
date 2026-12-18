"""Admin-managed Clothing Metadata taxonomy and Item field synchronization."""

from __future__ import annotations

import frappe
from frappe.utils import cint

FIELD_KEY_TO_ITEM_FIELD = {
    "Category": "custom_clothing_category",
    "Product Type": "custom_clothing_product_type",
    "Size": "custom_clothing_size",
    "Fit": "custom_clothing_fit",
    "Pattern": "custom_clothing_pattern",
}

DEFAULT_METADATA_OPTIONS: list[tuple[str, str, str]] = [
    # Category
    ("Category", "All", "Bottom"),
    ("Category", "All", "Top"),
    # Bottom Types
    ("Product Type", "Bottom", "Denim"),
    ("Product Type", "Bottom", "Travellers Pant"),
    ("Product Type", "Bottom", "Boxer Shorts"),
    ("Product Type", "Bottom", "Cargo Chino"),
    ("Product Type", "Bottom", "Cargo"),
    # Top Types
    ("Product Type", "Top", "Shirt"),
    ("Product Type", "Top", "T-Shirt"),
    # Bottom Sizes
    ("Size", "Bottom", "30"),
    ("Size", "Bottom", "32"),
    ("Size", "Bottom", "34"),
    ("Size", "Bottom", "36"),
    ("Size", "Bottom", "38"),
    ("Size", "Bottom", "40"),
    # Top Sizes
    ("Size", "Top", "S"),
    ("Size", "Top", "M"),
    ("Size", "Top", "L"),
    ("Size", "Top", "XL"),
    ("Size", "Top", "XXL"),
    ("Size", "Top", "3XL"),
    # Bottom Fits
    ("Fit", "Bottom", "Flare"),
    ("Fit", "Bottom", "Core"),
    ("Fit", "Bottom", "Sculp"),
    ("Fit", "Bottom", "Relax"),
    # Top Fits
    ("Fit", "Top", "Slim"),
    ("Fit", "Top", "Regular"),
    # Bottom Patterns
    ("Pattern", "Bottom", "Plain Weave"),
    ("Pattern", "Bottom", "Knit Weave"),
    ("Pattern", "Bottom", "3x1 Weave"),
    ("Pattern", "Bottom", "Dobby Weave"),
    ("Pattern", "Bottom", "Slub Weave"),
    # Top Patterns
    ("Pattern", "Top", "Plain"),
    ("Pattern", "Top", "Print"),
    ("Pattern", "Top", "Checked"),
    ("Pattern", "Top", "Striped"),
]


def seed_default_clothing_metadata() -> None:
    """Seed Clothing Metadata Settings with the standard taxonomy if empty."""
    if not frappe.db.exists("DocType", "Clothing Metadata Settings"):
        return
    settings = frappe.get_single("Clothing Metadata Settings")
    if settings.get("options"):
        return
    for field_key, category, value in DEFAULT_METADATA_OPTIONS:
        settings.append(
            "options",
            {
                "field_key": field_key,
                "category": category,
                "value": value,
                "enabled": 1,
            },
        )
    settings.save(ignore_permissions=True)


def _get_options_by_field(category: str | None = None) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {k: [] for k in FIELD_KEY_TO_ITEM_FIELD}
    if not frappe.db.exists("DocType", "Clothing Metadata Settings"):
        return result
    settings = frappe.get_single("Clothing Metadata Settings")
    for row in settings.get("options") or []:
        if not cint(row.get("enabled")):
            continue
        fk = row.get("field_key")
        val = (row.get("value") or "").strip()
        row_cat = (row.get("category") or "All").strip()
        if fk not in result or not val:
            continue
        if category and fk != "Category" and row_cat not in ("All", category):
            continue
        if val not in result[fk]:
            result[fk].append(val)
    return result


def sync_item_metadata_select_options() -> None:
    """Sync Select options on Item's custom_clothing_* fields from Clothing Metadata Settings."""
    grouped = _get_options_by_field(category=None)
    for field_key, item_field in FIELD_KEY_TO_ITEM_FIELD.items():
        if not frappe.db.exists("Custom Field", {"dt": "Item", "fieldname": item_field}):
            continue
        options_str = "\n".join([""] + grouped.get(field_key, []))
        frappe.db.set_value(
            "Custom Field",
            {"dt": "Item", "fieldname": item_field},
            {"fieldtype": "Select", "options": options_str},
        )
    frappe.clear_cache(doctype="Item")


@frappe.whitelist()
def get_clothing_metadata_options(category: str | None = None) -> dict[str, list[str]]:
    """Return enabled Clothing Metadata options, optionally filtered by Category (Bottom / Top)."""
    return _get_options_by_field(category=(category or "").strip() or None)
