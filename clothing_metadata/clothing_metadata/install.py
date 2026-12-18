"""Installation and migration hooks for Clothing Metadata."""

from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def after_install():
    after_migrate()


def after_migrate():
    ensure_item_clothing_metadata_fields()
    from clothing_metadata.taxonomy import (
        seed_default_clothing_metadata,
        sync_item_metadata_select_options,
    )

    seed_default_clothing_metadata()
    sync_item_metadata_select_options()


def ensure_item_clothing_metadata_fields():
    """Ensure Clothing Metadata Custom Fields exist on ERPNext Item."""
    create_custom_fields(
        {
            "Item": [
                {
                    "fieldname": "custom_clothing_metadata_section",
                    "label": "Clothing Metadata",
                    "fieldtype": "Section Break",
                    "insert_after": "custom_clothing_product_images",
                    "collapsible": 1,
                },
                {
                    "fieldname": "custom_clothing_category",
                    "label": "Category",
                    "fieldtype": "Select",
                    "options": "\nBottom\nTop",
                    "insert_after": "custom_clothing_metadata_section",
                },
                {
                    "fieldname": "custom_clothing_product_type",
                    "label": "Product Type",
                    "fieldtype": "Select",
                    "options": "\nDenim\nTravellers Pant\nBoxer Shorts\nCargo Chino\nCargo\nShirt\nT-Shirt",
                    "insert_after": "custom_clothing_category",
                },
                {
                    "fieldname": "custom_clothing_size",
                    "label": "Size",
                    "fieldtype": "Select",
                    "options": "\n30\n32\n34\n36\n38\n40\nS\nM\nL\nXL\nXXL\n3XL",
                    "insert_after": "custom_clothing_product_type",
                },
                {
                    "fieldname": "custom_clothing_fit",
                    "label": "Fit",
                    "fieldtype": "Select",
                    "options": "\nFlare\nCore\nSculp\nRelax\nSlim\nRegular",
                    "insert_after": "custom_clothing_size",
                },
                {
                    "fieldname": "custom_clothing_pattern",
                    "label": "Pattern",
                    "fieldtype": "Select",
                    "options": "\nPlain Weave\nKnit Weave\n3x1 Weave\nDobby Weave\nSlub Weave\nPlain\nPrint\nChecked\nStriped",
                    "insert_after": "custom_clothing_fit",
                },
                {
                    "fieldname": "custom_clothing_style_code",
                    "label": "Style Code",
                    "fieldtype": "Data",
                    "insert_after": "custom_clothing_pattern",
                },
                {
                    "fieldname": "custom_clothing_collection",
                    "label": "Collection",
                    "fieldtype": "Data",
                    "insert_after": "custom_clothing_style_code",
                },
                {
                    "fieldname": "custom_clothing_fabric",
                    "label": "Fabric",
                    "fieldtype": "Data",
                    "insert_after": "custom_clothing_collection",
                },
                {
                    "fieldname": "custom_clothing_season",
                    "label": "Season",
                    "fieldtype": "Data",
                    "insert_after": "custom_clothing_fabric",
                },
            ]
        },
        update=True,
    )
