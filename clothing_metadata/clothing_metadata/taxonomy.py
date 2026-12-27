"""Admin-managed Clothing Metadata taxonomy and Item field synchronization."""

from __future__ import annotations

import re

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
def get_hsn_tax_summary(hsn_code: str | None = None) -> str:
    """Return comma-separated Item Tax Templates configured on a GST HSN Code."""
    code = (hsn_code or "").strip()
    if not code:
        return ""
    rows = frappe.get_all(
        "Item Tax",
        filters={"parenttype": "GST HSN Code", "parent": code},
        fields=["item_tax_template", "tax_category"],
        order_by="idx asc",
    )
    parts = []
    for r in rows:
        tpl = (r.get("item_tax_template") or "").strip()
        if not tpl:
            continue
        cat = (r.get("tax_category") or "").strip()
        parts.append(f"{tpl} ({cat})" if cat else tpl)
    return ", ".join(parts)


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
    generated = make_autoname(f"{prefix}.####")
    row = frappe.db.sql("SELECT current FROM `tabSeries` WHERE name = %s", (prefix,))
    if row and frappe.db.exists("DocType", "Clothing Metadata Settings"):
        frappe.db.set_single_value("Clothing Metadata Settings", "next_article_number", cint(row[0][0]) + 1)
    return generated


def _generate_item_code(doc) -> str:
    if frappe.db.exists("DocType", "Clothing Metadata Settings"):
        tmpl = (frappe.db.get_single_value("Clothing Metadata Settings", "item_code_template") or "").strip()
        if tmpl and tmpl != "{custom_article_number}":
            generated = generate_item_name_from_doc(doc, template=tmpl, separator="-")
            if generated:
                return generated
    return (doc.get("custom_article_number") or "").strip()


def _advance_article_series_if_needed(article_no: str) -> None:
    """Keep tabSeries and Clothing Metadata Settings.next_article_number in sync when pre-filled."""
    clean = (article_no or "").strip()
    if not clean:
        return
    prefix = _get_article_prefix()
    m = re.match(rf"^{re.escape(prefix)}(\d+)$", clean)
    if not m:
        return
    num = cint(m.group(1))
    row = frappe.db.sql("SELECT current FROM `tabSeries` WHERE name = %s", (prefix,))
    current = cint(row[0][0]) if row else 0
    if num > current:
        if row:
            frappe.db.sql("UPDATE `tabSeries` SET current = %s WHERE name = %s", (num, prefix))
        else:
            frappe.db.sql("INSERT INTO `tabSeries` (name, current) VALUES (%s, %s)", (prefix, num))
        if frappe.db.exists("DocType", "Clothing Metadata Settings"):
            frappe.db.set_single_value("Clothing Metadata Settings", "next_article_number", num + 1)


def get_clothing_root_item_group() -> str:
    if frappe.db.exists("DocType", "Clothing Metadata Settings"):
        val = (frappe.db.get_single_value("Clothing Metadata Settings", "clothing_root_item_group") or "").strip()
        if val:
            return val
    return "Apparel"


def is_clothing_item_group(item_group: str | None) -> bool:
    """Return True if item_group is the configured Clothing root group or any descendant subgroup."""
    grp = (item_group or "").strip()
    if not grp:
        return False
    root = get_clothing_root_item_group()
    if grp == root:
        return True
    root_bounds = frappe.db.get_value("Item Group", root, ["lft", "rgt"], as_dict=True)
    grp_bounds = frappe.db.get_value("Item Group", grp, ["lft", "rgt"], as_dict=True)
    if not root_bounds or not grp_bounds:
        return False
    return root_bounds.lft <= grp_bounds.lft and grp_bounds.rgt <= root_bounds.rgt


@frappe.whitelist()
def is_clothing_item_group_api(item_group: str | None = None) -> bool:
    """Whitelisted check for Item form JS to toggle clothing metadata, article number, and pictures."""
    frappe.has_permission("Item", "read", throw=True)
    return is_clothing_item_group(item_group)


def _resolve_default_variant_attributes(settings, item_group: str | None) -> list[str]:
    """Return ordered default Item Attribute names for item_group, preferring group-specific rows over blank global rows."""
    if not cint(settings.get("enable_auto_variants")):
        return []
    rows = [r for r in (settings.get("default_variant_attributes") or []) if cint(r.get("enabled", 1)) and (r.get("attribute") or "").strip()]
    if not rows:
        return []

    grp = (item_group or "").strip()
    specific: list[str] = []
    if grp:
        # Check exact match first, then walk up ancestors within Clothing root
        cur = grp
        visited = set()
        while cur and cur not in visited:
            visited.add(cur)
            matched = [r.attribute.strip() for r in rows if (r.get("item_group") or "").strip() == cur]
            if matched:
                specific = matched
                break
            if cur == get_clothing_root_item_group():
                break
            cur = (frappe.db.get_value("Item Group", cur, "parent_item_group") or "").strip()

    chosen = specific if specific else [r.attribute.strip() for r in rows if not (r.get("item_group") or "").strip()]
    seen: set[str] = set()
    result: list[str] = []
    for attr in chosen:
        if attr not in seen:
            seen.add(attr)
            result.append(attr)
    return result


@frappe.whitelist()
def get_clothing_item_defaults(item_group: str | None = None) -> dict:
    """Return clothing-group status plus configured default Brand and Variant Attributes."""
    frappe.has_permission("Item", "read", throw=True)
    if not is_clothing_item_group(item_group):
        return {
            "is_clothing": False,
            "default_brand": "",
            "enable_auto_variants": False,
            "variant_attributes": [],
        }
    if not frappe.db.exists("DocType", "Clothing Metadata Settings"):
        return {
            "is_clothing": True,
            "default_brand": "",
            "enable_auto_variants": False,
            "variant_attributes": [],
        }
    settings = frappe.get_single("Clothing Metadata Settings")
    return {
        "is_clothing": True,
        "default_brand": (settings.get("default_brand") or "").strip(),
        "enable_auto_variants": bool(cint(settings.get("enable_auto_variants"))),
        "variant_attributes": _resolve_default_variant_attributes(settings, item_group),
    }


def _apply_clothing_item_defaults(doc, apply_variants: bool = False):
    """Apply configured default Brand and Variant Attributes to new Clothing template items."""
    if doc.get("variant_of") or not frappe.db.exists("DocType", "Clothing Metadata Settings"):
        return
    settings = frappe.get_single("Clothing Metadata Settings")
    default_brand = (settings.get("default_brand") or "").strip()
    if default_brand and not (doc.get("brand") or "").strip():
        doc.brand = default_brand

    if apply_variants and not (doc.get("attributes") or []):
        attrs = _resolve_default_variant_attributes(settings, doc.get("item_group"))
        if attrs:
            doc.has_variants = 1
            doc.variant_based_on = "Item Attribute"
            for attr in attrs:
                doc.append("attributes", {"attribute": attr})


def on_item_before_insert(doc, method=None):
    """Auto-generate Article Number, defaults, and Item Code for new Clothing Items; inherit Article Number on variants."""
    if doc.get("variant_of"):
        tmpl_art = (frappe.db.get_value("Item", doc.variant_of, "custom_article_number") or "").strip()
        if tmpl_art:
            doc.custom_article_number = tmpl_art
        return

    if not is_clothing_item_group(doc.get("item_group")):
        return
    _apply_clothing_item_defaults(doc, apply_variants=True)
    _apply_hsn_from_metadata(doc)
    if not doc.get("variant_of"):
        existing_art = (doc.get("custom_article_number") or "").strip()
        if not existing_art:
            doc.custom_article_number = _generate_next_article_number()
        elif frappe.db.exists("Item", {"custom_article_number": existing_art, "name": ["!=", doc.name or ""]}):
            new_art = _generate_next_article_number()
            if (doc.get("item_code") or "").strip() == existing_art:
                doc.item_code = new_art
            doc.custom_article_number = new_art
        else:
            _advance_article_series_if_needed(existing_art)
    if not (doc.get("item_code") or "").strip() and doc.get("custom_article_number"):
        doc.item_code = _generate_item_code(doc)


def on_item_validate(doc, method=None):
    """Auto-generate Article Number, defaults, Item Code, and item_name for Clothing Items."""
    if doc.get("gst_hsn_code"):
        doc.custom_hsn_tax_summary = get_hsn_tax_summary(doc.gst_hsn_code)
    elif doc.meta.has_field("custom_hsn_tax_summary"):
        doc.custom_hsn_tax_summary = ""

    if doc.get("variant_of"):
        tmpl_art = (frappe.db.get_value("Item", doc.variant_of, "custom_article_number") or "").strip()
        if tmpl_art:
            doc.custom_article_number = tmpl_art
        return

    if not is_clothing_item_group(doc.get("item_group")):
        return

    _apply_clothing_item_defaults(doc, apply_variants=doc.is_new())
    _apply_hsn_from_metadata(doc)
    if doc.get("gst_hsn_code"):
        doc.custom_hsn_tax_summary = get_hsn_tax_summary(doc.gst_hsn_code)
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
    if row:
        next_num = cint(row[0][0]) + 1
    else:
        next_num = cint(
            frappe.db.get_single_value("Clothing Metadata Settings", "next_article_number") or 1
        )
    return f"{prefix}{max(1, next_num):04d}"


@frappe.whitelist()
def preview_item_name(doc: str | dict) -> str:
    """Return the auto-generated Item Name for an unsaved Item form."""
    if isinstance(doc, str):
        doc = frappe.parse_json(doc) or {}
    if doc.get("variant_of"):
        return ""
    return generate_item_name_from_doc(doc)
