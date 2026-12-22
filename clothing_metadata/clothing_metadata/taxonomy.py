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
    """No-op: Clothing Metadata starts empty so Admin defines all fields and values."""
    return


def slugify_field_key(field_key: str) -> str:
    """Convert any free-form field name (e.g. 'Sleeve Type') to a safe Item custom fieldname."""
    import re

    slug = re.sub(r"[^a-z0-9]+", "_", str(field_key or "").strip().lower()).strip("_")
    return f"custom_clothing_{slug}" if slug else ""


def _get_all_field_keys() -> list[str]:
    keys: list[str] = list(FIELD_KEY_TO_ITEM_FIELD.keys())
    if not frappe.db.exists("DocType", "Clothing Metadata Settings"):
        return keys
    settings = frappe.get_single("Clothing Metadata Settings")
    for row in settings.get("options") or []:
        fk = (row.get("field_key") or "").strip()
        if fk and fk not in keys:
            keys.append(fk)
    return keys


def _get_options_by_field(
    category: str | None = None, product_type: str | None = None
) -> dict[str, list[str]]:
    keys = _get_all_field_keys()
    result: dict[str, list[str]] = {k: [] for k in keys}
    if not frappe.db.exists("DocType", "Clothing Metadata Settings"):
        return result
    settings = frappe.get_single("Clothing Metadata Settings")
    for row in settings.get("options") or []:
        if not cint(row.get("enabled")):
            continue
        fk = (row.get("field_key") or "").strip()
        val = (row.get("value") or "").strip()
        row_cat = (row.get("category") or "All").strip()
        if not fk or not val:
            continue
        result.setdefault(fk, [])
        if (category or product_type) and fk != "Category":
            allowed = {"all"}
            if category:
                allowed.add(category.strip().lower())
            if product_type:
                allowed.add(product_type.strip().lower())
            if row_cat.lower() not in allowed:
                continue
        if val not in result[fk]:
            result[fk].append(val)
    return result


def sync_item_metadata_select_options() -> None:
    """Dynamically create missing Custom Fields on Item and sync Select options from Clothing Metadata Settings."""
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    grouped = _get_options_by_field(category=None)
    to_create: list[dict] = []
    insert_after = "custom_clothing_pattern" if frappe.db.exists("Custom Field", {"dt": "Item", "fieldname": "custom_clothing_pattern"}) else "custom_clothing_metadata_section"

    for field_key, values in grouped.items():
        item_field = FIELD_KEY_TO_ITEM_FIELD.get(field_key) or slugify_field_key(field_key)
        if not item_field:
            continue
        options_str = "\n".join([""] + values)
        if frappe.db.exists("Custom Field", {"dt": "Item", "fieldname": item_field}):
            frappe.db.set_value(
                "Custom Field",
                {"dt": "Item", "fieldname": item_field},
                {"fieldtype": "Select", "options": options_str, "label": field_key},
            )
        else:
            to_create.append(
                {
                    "fieldname": item_field,
                    "label": field_key,
                    "fieldtype": "Select",
                    "options": options_str,
                    "insert_after": insert_after,
                }
            )
            insert_after = item_field

    if to_create:
        create_custom_fields({"Item": to_create}, update=True)

    # Remove stale custom_clothing_* metadata fields on Item that are no longer in Clothing Metadata Settings
    active_fields = {
        FIELD_KEY_TO_ITEM_FIELD.get(fk) or slugify_field_key(fk)
        for fk in grouped
    } | {"custom_clothing_metadata_section", "custom_clothing_product_images"}
    existing_cf = frappe.get_all(
        "Custom Field",
        filters={"dt": "Item", "fieldname": ["like", "custom_clothing_%"]},
        fields=["name", "fieldname"],
    )
    for cf in existing_cf:
        if cf.fieldname not in active_fields:
            frappe.delete_doc("Custom Field", cf.name, ignore_permissions=True, force=True)

    frappe.clear_cache(doctype="Item")


@frappe.whitelist()
def get_clothing_metadata_options(
    category: str | None = None, product_type: str | None = None
) -> dict[str, list[str]]:
    """Return enabled Clothing Metadata options for all dynamic fields, optionally filtered by Category or Product Type."""
    return _get_options_by_field(
        category=(category or "").strip() or None,
        product_type=(product_type or "").strip() or None,
    )


@frappe.whitelist()
def get_hsn_taxes(hsn_code: str | None = None) -> list[dict]:
    """Return Item Tax rows configured on a GST HSN Code."""
    code = (hsn_code or "").strip()
    if not code:
        return []
    return frappe.get_all(
        "Item Tax",
        filters={"parenttype": "GST HSN Code", "parent": code},
        fields=["item_tax_template", "tax_category", "valid_from", "minimum_net_rate", "maximum_net_rate"],
        order_by="idx asc",
    )


@frappe.whitelist(methods=["POST"])
def set_hsn_taxes(hsn_code: str, taxes: str | list[dict]) -> list[dict]:
    """Update Item Tax rows on a GST HSN Code (affects all items using this HSN)."""
    frappe.has_permission("GST HSN Code", "write", throw=True)
    code = (hsn_code or "").strip()
    if not code or not frappe.db.exists("GST HSN Code", code):
        frappe.throw(_("Valid GST HSN Code is required."))
    rows = json.loads(taxes) if isinstance(taxes, str) else (taxes or [])
    hsn_doc = frappe.get_doc("GST HSN Code", code)
    hsn_doc.set("taxes", [])
    for r in rows:
        tpl = (r.get("item_tax_template") or "").strip()
        if not tpl:
            continue
        entry = {"item_tax_template": tpl}
        if (r.get("tax_category") or "").strip():
            entry["tax_category"] = (r.get("tax_category") or "").strip()
        hsn_doc.append("taxes", entry)
    hsn_doc.save()
    return get_hsn_taxes(code)


def _sync_item_taxes_to_hsn(doc) -> None:
    code = (doc.get("gst_hsn_code") or "").strip()
    if not code or not frappe.db.exists("GST HSN Code", code):
        return
    if not frappe.has_permission("GST HSN Code", "write"):
        return
    item_rows = [
        {
            "item_tax_template": r.get("item_tax_template"),
            "tax_category": r.get("tax_category") or "",
            "valid_from": r.get("valid_from"),
            "minimum_net_rate": r.get("minimum_net_rate") or 0,
            "maximum_net_rate": r.get("maximum_net_rate") or 0,
        }
        for r in (doc.get("taxes") or [])
        if r.get("item_tax_template")
    ]
    hsn_doc = frappe.get_doc("GST HSN Code", code)
    existing_rows = [
        {
            "item_tax_template": r.get("item_tax_template"),
            "tax_category": r.get("tax_category") or "",
            "valid_from": r.get("valid_from"),
            "minimum_net_rate": r.get("minimum_net_rate") or 0,
            "maximum_net_rate": r.get("maximum_net_rate") or 0,
        }
        for r in (hsn_doc.get("taxes") or [])
        if r.get("item_tax_template")
    ]
    if item_rows != existing_rows:
        hsn_doc.set("taxes", [])
        for r in item_rows:
            hsn_doc.append("taxes", r)
        hsn_doc.save()


@frappe.whitelist()
def get_hsn_for_metadata(category: str | None = None, product_type: str | None = None) -> str:
    """Return configured GST HSN Code for the given Product Type or Category."""
    if not frappe.db.exists("DocType", "Clothing Metadata Settings"):
        return ""
    settings = frappe.get_single("Clothing Metadata Settings")
    pt = (product_type or "").strip().lower()
    cat = (category or "").strip().lower()
    cat_match = ""
    for row in settings.get("options") or []:
        if not cint(row.get("enabled")):
            continue
        hsn = (row.get("gst_hsn_code") or "").strip()
        if not hsn:
            continue
        fk = (row.get("field_key") or "").strip().lower()
        val = (row.get("value") or "").strip().lower()
        if pt and fk == "product type" and val == pt:
            return hsn
        if not cat_match and cat and fk == "category" and val == cat:
            cat_match = hsn
    return cat_match


def _apply_hsn_from_metadata(doc) -> None:
    if doc.get("gst_hsn_code") or doc.get("variant_of"):
        return
    hsn = get_hsn_for_metadata(
        category=doc.get("custom_clothing_category"),
        product_type=doc.get("custom_clothing_product_type"),
    )
    if hsn:
        doc.gst_hsn_code = hsn


@frappe.whitelist()
def get_dynamic_metadata_field_map() -> dict[str, str]:
    """Return mapping of free-form field_key -> Item custom fieldname for all configured fields."""
    return {
        fk: (FIELD_KEY_TO_ITEM_FIELD.get(fk) or slugify_field_key(fk))
        for fk in _get_all_field_keys()
        if (FIELD_KEY_TO_ITEM_FIELD.get(fk) or slugify_field_key(fk))
    }


_TOKEN_RE_PATTERN = r"\{([a-zA-Z0-9_]+)\}"


def generate_item_name_from_doc(doc_or_dict, template: str | None = None, separator: str | None = None) -> str:
    """Build an Item Name from Clothing Metadata fields using the configured Naming Culture template (and abbreviations when set)."""
    import re

    settings = None
    if frappe.db.exists("DocType", "Clothing Metadata Settings"):
        settings = frappe.get_single("Clothing Metadata Settings")

    if template is None or separator is None:
        if not settings or not cint(settings.get("enable_auto_item_naming")):
            return ""
        template = template if template is not None else (settings.get("naming_template") or "")
        separator = separator if separator is not None else (
            settings.get("naming_separator") if settings.get("naming_separator") not in (None, "") else " "
        )

    # Map Item custom fieldname -> {(value_lower): abbreviation}
    abbr_by_item_field: dict[str, dict[str, str]] = {}
    if settings:
        for row in settings.get("options") or []:
            if not cint(row.get("enabled")):
                continue
            fk = (row.get("field_key") or "").strip()
            val = (row.get("value") or "").strip()
            abbr = (row.get("abbreviation") or "").strip()
            if fk and val and abbr:
                item_field = FIELD_KEY_TO_ITEM_FIELD.get(fk) or slugify_field_key(fk)
                if item_field:
                    abbr_by_item_field.setdefault(item_field, {})[val.lower()] = abbr

    tokens = re.findall(_TOKEN_RE_PATTERN, template or "")
    parts: list[str] = []
    for tok in tokens:
        val = doc_or_dict.get(tok) if isinstance(doc_or_dict, dict) else getattr(doc_or_dict, tok, None)
        clean = str(val or "").strip()
        if clean:
            abbr = abbr_by_item_field.get(tok, {}).get(clean.lower())
            parts.append(abbr if abbr else clean)
    return separator.join(parts)


def _get_article_prefix() -> str:
    if frappe.db.exists("DocType", "Clothing Metadata Settings"):
        prefix = (frappe.db.get_single_value("Clothing Metadata Settings", "article_number_prefix") or "").strip()
        if prefix:
            return prefix
    return "ART-"


def _generate_next_article_number() -> str:
    from frappe.model.naming import make_autoname

    prefix = _get_article_prefix()
    return make_autoname(f"{prefix}.####")


def _generate_item_code(doc) -> str:
    if frappe.db.exists("DocType", "Clothing Metadata Settings"):
        tmpl = (frappe.db.get_single_value("Clothing Metadata Settings", "item_code_template") or "").strip()
        if tmpl and tmpl != "{custom_article_number}":
            generated = generate_item_name_from_doc(doc, template=tmpl, separator="-")
            if generated:
                return generated
    return (doc.get("custom_article_number") or "").strip()


def on_item_before_insert(doc, method=None):
    """Auto-generate Article Number and Item Code for new non-variant Items if left blank."""
    _apply_hsn_from_metadata(doc)
    if not doc.get("variant_of") and not (doc.get("custom_article_number") or "").strip():
        doc.custom_article_number = _generate_next_article_number()
    if not (doc.get("item_code") or "").strip() and doc.get("custom_article_number"):
        doc.item_code = _generate_item_code(doc)


def on_item_validate(doc, method=None):
    """Auto-generate Article Number, Item Code, and item_name from Clothing Metadata Naming Culture."""
    _apply_hsn_from_metadata(doc)
    if not doc.get("variant_of") and not (doc.get("custom_article_number") or "").strip():
        doc.custom_article_number = _generate_next_article_number()
    if not (doc.get("item_code") or "").strip() and doc.get("custom_article_number"):
        doc.item_code = _generate_item_code(doc)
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
def preview_next_article_number() -> str:
    """Return the next sequential Article Number using configured prefix without consuming the counter."""
    prefix = _get_article_prefix()
    row = frappe.db.sql("SELECT current FROM `tabSeries` WHERE name = %s", (prefix,))
    current = cint(row[0][0]) if row else 0
    return f"{prefix}{current + 1:04d}"


@frappe.whitelist()
def preview_item_name(doc: str | dict) -> str:
    """Return the auto-generated Item Name for an unsaved Item form."""
    if isinstance(doc, str):
        doc = frappe.parse_json(doc) or {}
    if doc.get("variant_of"):
        return ""
    return generate_item_name_from_doc(doc)
