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
