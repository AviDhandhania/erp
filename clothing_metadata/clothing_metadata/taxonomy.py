"""Admin-managed Clothing Metadata taxonomy and Item field synchronization."""

from __future__ import annotations

import frappe
from frappe.utils import cint

FIELD_KEY_TO_ITEM_FIELD = {
    "Category": "custom_clothing_category",
    "Product Type": "custom_clothing_product_type",
    "Fit": "custom_clothing_fit",
    "Pattern": "custom_clothing_pattern",
}

DEFAULT_METADATA_OPTIONS: list[tuple[str, str, str]] = [
    ("Category", "All", "Bottom"),
    ("Category", "All", "Top"),
    ("Product Type", "Bottom", "Denim"),
    ("Product Type", "Bottom", "Travellers Pant"),
    ("Product Type", "Bottom", "Boxer Shorts"),
    ("Product Type", "Bottom", "Cargo Chino"),
    ("Product Type", "Bottom", "Cargo"),
    ("Product Type", "Top", "Shirt"),
    ("Product Type", "Top", "T-Shirt"),
    ("Fit", "Bottom", "Flare"),
    ("Fit", "Bottom", "Core"),
    ("Fit", "Bottom", "Sculp"),
    ("Fit", "Bottom", "Relax"),
    ("Fit", "Top", "Slim"),
    ("Fit", "Top", "Regular"),
    ("Pattern", "Bottom", "Plain Weave"),
    ("Pattern", "Bottom", "Knit Weave"),
    ("Pattern", "Bottom", "3x1 Weave"),
    ("Pattern", "Bottom", "Dobby Weave"),
    ("Pattern", "Bottom", "Slub Weave"),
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


_TOKEN_RE_PATTERN = r"\{([a-zA-Z0-9_]+)\}"


def generate_item_name_from_doc(doc_or_dict, template: str | None = None, separator: str | None = None) -> str:
    """Build an Item Name from Clothing Metadata fields using the configured Naming Culture template."""
    import re

    if template is None or separator is None:
        if not frappe.db.exists("DocType", "Clothing Metadata Settings"):
            return ""
        settings = frappe.get_single("Clothing Metadata Settings")
        if not cint(settings.get("enable_auto_item_naming")):
            return ""
        template = template if template is not None else (settings.get("naming_template") or "")
        separator = separator if separator is not None else (
            settings.get("naming_separator") if settings.get("naming_separator") not in (None, "") else " "
        )

    tokens = re.findall(_TOKEN_RE_PATTERN, template or "")
    parts: list[str] = []
    for tok in tokens:
        val = doc_or_dict.get(tok) if isinstance(doc_or_dict, dict) else getattr(doc_or_dict, tok, None)
        clean = str(val or "").strip()
        if clean:
            parts.append(clean)
    return separator.join(parts)


def on_item_validate(doc, method=None):
    """Auto-generate item_name from Clothing Metadata Naming Culture for non-variant Items."""
    if doc.get("variant_of"):
        return
    if not frappe.db.exists("DocType", "Clothing Metadata Settings"):
        return
    settings = frappe.get_single("Clothing Metadata Settings")
    if not cint(settings.get("enable_auto_item_naming")):
        return
    generated = generate_item_name_from_doc(doc)
    if generated:
        doc.item_name = generated


@frappe.whitelist()
def preview_item_name(doc: str | dict) -> str:
    """Return the auto-generated Item Name for an unsaved Item form."""
    if isinstance(doc, str):
        doc = frappe.parse_json(doc) or {}
    if doc.get("variant_of"):
        return ""
    return generate_item_name_from_doc(doc)
