"""Installation and migration hooks for Clothing Metadata."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def after_install():
    after_migrate()


def after_migrate():
    ensure_clothing_item_groups()
    ensure_item_clothing_metadata_fields()
    remove_colour_from_clothing_metadata()
    from clothing_metadata.taxonomy import (
        seed_default_clothing_metadata,
        sync_item_metadata_select_options,
    )

    seed_default_clothing_metadata()
    sync_item_metadata_select_options()


def remove_colour_from_clothing_metadata():
    """Remove Colour custom field and options from Clothing Metadata (colour lives on Item Variants)."""
    if frappe.db.exists("Custom Field", "Item-custom_clothing_colour"):
        frappe.delete_doc("Custom Field", "Item-custom_clothing_colour", force=1, ignore_permissions=True)
    if frappe.db.exists("DocType", "Clothing Metadata Option"):
        for opt_name in frappe.get_all("Clothing Metadata Option", filters={"field_key": "Colour"}, pluck="name"):
            frappe.delete_doc("Clothing Metadata Option", opt_name, force=1, ignore_permissions=True)


def ensure_clothing_item_groups():
    """Ensure the hierarchical Apparel Item Group tree exists under All Item Groups."""
    root_name = frappe.db.get_value("Item Group", {"is_group": 1, "parent_item_group": ["in", ["", None]]}, "name") or "All Item Groups"
    if not frappe.db.exists("Item Group", root_name):
        return

    tree = [
        ("Apparel", root_name, 1),
        ("Topwear", "Apparel", 1),
        ("Shirts", "Topwear", 0),
        ("T-Shirts", "Topwear", 0),
        ("Bottomwear", "Apparel", 1),
        ("Denim", "Bottomwear", 0),
        ("Trousers", "Bottomwear", 0),
        ("Outerwear", "Apparel", 1),
        ("Jackets", "Outerwear", 0),
    ]
    for group_name, parent, is_group in tree:
        if not frappe.db.exists("Item Group", group_name):
            frappe.get_doc(
                {
                    "doctype": "Item Group",
                    "item_group_name": group_name,
                    "parent_item_group": parent,
                    "is_group": is_group,
                }
            ).insert(ignore_permissions=True)


def ensure_item_clothing_metadata_fields():
    """Ensure Clothing Metadata section exists on ERPNext Item."""
    create_custom_fields(
        {
            "Item": [
                {
                    "fieldname": "custom_clothing_metadata_section",
                    "label": "Clothing Metadata",
                    "fieldtype": "Section Break",
                    "insert_after": "custom_clothing_product_images",
                    "collapsible": 0,
                    "depends_on": "eval:doc.has_variants",
                },
                {
                    "fieldname": "custom_item_status_section",
                    "label": "",
                    "fieldtype": "Section Break",
                    "insert_after": "custom_clothing_washing_dnm",
                    "collapsible": 0,
                },
                {
                    "fieldname": "custom_hsn_tax_summary",
                    "label": "HSN Taxes",
                    "fieldtype": "Data",
                    "insert_after": "gst_hsn_code",
                    "read_only": 1,
                },
            ]
        },
        update=True,
    )
