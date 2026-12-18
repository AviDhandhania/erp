import frappe
from frappe import _
from frappe.model.document import Document


class ClothingMetadataSettings(Document):
    def validate(self):
        roles = set(frappe.get_roles(frappe.session.user))
        if frappe.session.user != "Administrator" and not roles.intersection(
            {"System Manager", "Clothing Business Administrator"}
        ):
            frappe.throw(
                _("Only Administrator / Clothing Business Administrator can modify Clothing Metadata Settings."),
                frappe.PermissionError,
            )

    def on_update(self):
        from sales_erp.clothing_metadata import sync_item_metadata_select_options

        sync_item_metadata_select_options()
