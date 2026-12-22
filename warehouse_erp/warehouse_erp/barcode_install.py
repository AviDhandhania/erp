"""Installation & migration hooks for barcode_erp."""

from __future__ import annotations

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def after_install():
    _create_custom_fields()
    _ensure_default_templates()
    _ensure_default_settings()


def after_migrate():
    _create_custom_fields()
    _ensure_default_templates()
    _ensure_default_settings()


def _create_custom_fields():
    custom_fields = {
        "Item": [
            {
                "fieldname": "custom_barcode_section",
                "label": "Barcode & Hang Tag Details",
                "fieldtype": "Section Break",
                "insert_after": "barcodes",
                "collapsible": 0,
            },
            {
                "fieldname": "custom_primary_barcode",
                "label": "Primary Barcode",
                "fieldtype": "Data",
                "insert_after": "custom_barcode_section",
                "read_only": 1,
                "in_standard_filter": 1,
                "search_index": 1,
            },
            {
                "fieldname": "custom_barcode_symbology",
                "label": "Barcode Symbology",
                "fieldtype": "Data",
                "insert_after": "custom_primary_barcode",
                "read_only": 1,
            },
            {
                "fieldname": "custom_article_number",
                "label": "Article Number",
                "fieldtype": "Data",
                "insert_after": "item_code",
                "search_index": 1,
            },
            {
                "fieldname": "custom_barcode_col_break",
                "fieldtype": "Column Break",
                "insert_after": "custom_barcode_symbology",
            },
        ],
        "Purchase Receipt": [
            {
                "fieldname": "custom_carton_log_section",
                "label": "Carton Log",
                "fieldtype": "Section Break",
                "insert_after": "items",
                "collapsible": 0,
            },
            {
                "fieldname": "custom_carton_log",
                "label": "Carton Log",
                "fieldtype": "Table",
                "options": "Purchase Receipt Carton Log",
                "insert_after": "custom_carton_log_section",
                "read_only": 0,
            },
        ],
        "Purchase Receipt Item": [
            {
                "fieldname": "custom_barcode",
                "label": "Product Barcode",
                "fieldtype": "Data",
                "insert_after": "barcode",
                "read_only": 1,
            }
        ],
        "Purchase Invoice Item": [
            {
                "fieldname": "custom_barcode",
                "label": "Product Barcode",
                "fieldtype": "Data",
                "insert_after": "item_code",
                "read_only": 1,
            }
        ],
        "Delivery Note Item": [
            {
                "fieldname": "custom_barcode",
                "label": "Product Barcode",
                "fieldtype": "Data",
                "insert_after": "barcode",
                "read_only": 1,
            }
        ],
        "Sales Invoice Item": [
            {
                "fieldname": "custom_barcode",
                "label": "Product Barcode",
                "fieldtype": "Data",
                "insert_after": "barcode",
                "read_only": 1,
            }
        ],
        "Stock Entry Detail": [
            {
                "fieldname": "custom_barcode",
                "label": "Product Barcode",
                "fieldtype": "Data",
                "insert_after": "barcode",
                "read_only": 1,
            }
        ],
    }
    photo_field = {
        "fieldname": "custom_item_image",
        "label": "Photo",
        "fieldtype": "Data",
        "insert_after": "item_code",
        "fetch_from": "item_code.image",
        "read_only": 1,
        "in_list_view": 1,
        "columns": 1,
    }
    for item_dt in (
        "Purchase Order Item",
        "Purchase Receipt Item",
        "Purchase Invoice Item",
        "Sales Order Item",
        "Delivery Note Item",
        "Sales Invoice Item",
    ):
        custom_fields.setdefault(item_dt, []).append(dict(photo_field))

    create_custom_fields(custom_fields, update=True)

    # Ensure Photo (custom_item_image) fits within Frappe's 10-column grid budget on item tables
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter

    for item_dt, col_overrides in (
        ("Purchase Order Item", {"schedule_date": ("columns", 1, "Int"), "warehouse": ("in_list_view", 0, "Check"), "item_code": ("columns", 2, "Int")}),
        ("Purchase Receipt Item", {"warehouse": ("columns", 1, "Int"), "uom": ("columns", 1, "Int")}),
        ("Purchase Invoice Item", {"uom": ("columns", 1, "Int")}),
        ("Sales Order Item", {"delivery_date": ("columns", 1, "Int"), "uom": ("columns", 1, "Int")}),
        ("Delivery Note Item", {"uom": ("columns", 1, "Int")}),
        ("Sales Invoice Item", {"uom": ("columns", 1, "Int")}),
    ):
        for fname, (prop, val, ptype) in col_overrides.items():
            if frappe.db.exists("DocField", {"parent": item_dt, "fieldname": fname}):
                make_property_setter(item_dt, fname, prop, val, ptype)


def _ensure_default_templates():
    templates = [
        {
            "template_name": "Standard 45x60 Inventory Label",
            "layout_type": "Inventory Label",
            "is_default": 1,
            "width_mm": 45,
            "height_mm": 60,
            "margin_mm": 2,
            "font_scale": 1.0,
            "show_brand": 1,
            "show_article_number": 1,
            "show_size": 1,
            "show_colour": 1,
            "show_mrp": 1,
            "show_packed_on": 0,
            "show_quantity": 1,
            "show_marketed_by": 1,
            "show_barcode_number": 1,
        },
        {
            "template_name": "Standard Clothing Hang Tag",
            "layout_type": "Clothing Hang Tag",
            "is_default": 1,
            "width_mm": 45,
            "height_mm": 60,
            "margin_mm": 2.5,
            "font_scale": 1.0,
            "show_brand": 1,
            "show_article_number": 1,
            "show_size": 1,
            "show_colour": 1,
            "show_mrp": 1,
            "show_packed_on": 0,
            "show_quantity": 1,
            "show_marketed_by": 1,
            "show_barcode_number": 1,
        },
    ]
    for tpl in templates:
        if not frappe.db.exists("Barcode Label Template", tpl["template_name"]):
            doc = frappe.get_doc({"doctype": "Barcode Label Template", **tpl})
            doc.insert(ignore_permissions=True)


def _ensure_default_settings():
    settings = frappe.get_single("Barcode Settings")
    changed = False
    if not settings.barcode_symbology:
        settings.barcode_symbology = "Code 128"
        changed = True
    if not settings.numbering_strategy:
        settings.numbering_strategy = "Sequential Numeric"
        changed = True
    if not settings.barcode_prefix:
        settings.barcode_prefix = "CLB"
        changed = True
    if not settings.next_sequence_number:
        settings.next_sequence_number = 100001
        changed = True
    if not settings.label_width_mm:
        settings.label_width_mm = 45
        changed = True
    if not settings.label_height_mm:
        settings.label_height_mm = 60
        changed = True
    if not settings.hang_tag_width_mm:
        settings.hang_tag_width_mm = 45
        changed = True
    if not settings.hang_tag_height_mm:
        settings.hang_tag_height_mm = 60
        changed = True
    if not settings.default_label_template and frappe.db.exists(
        "Barcode Label Template", "Standard 45x60 Inventory Label"
    ):
        settings.default_label_template = "Standard 45x60 Inventory Label"
        changed = True
    if not settings.default_hang_tag_template and frappe.db.exists(
        "Barcode Label Template", "Standard Clothing Hang Tag"
    ):
        settings.default_hang_tag_template = "Standard Clothing Hang Tag"
        changed = True
    if not settings.marketed_by_company:
        default_company = frappe.db.get_single_value("Global Defaults", "default_company")
        if default_company:
            settings.marketed_by_company = default_company
            changed = True
    if changed:
        settings.save(ignore_permissions=True)
