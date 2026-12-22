import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint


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
        if self.next_article_number is not None and cint(self.next_article_number) < 1:
            frappe.throw(_("Next Article Number must be at least 1."))

    def on_update(self):
        from clothing_metadata.taxonomy import sync_item_metadata_select_options

        prefix = (self.article_number_prefix or "").strip() or "ART-"
        target_current = max(0, cint(self.next_article_number or 1) - 1)
        if frappe.db.sql("SELECT name FROM `tabSeries` WHERE name = %s", (prefix,)):
            frappe.db.sql("UPDATE `tabSeries` SET current = %s WHERE name = %s", (target_current, prefix))
        else:
            frappe.db.sql("INSERT INTO `tabSeries` (name, current) VALUES (%s, %s)", (prefix, target_current))

        sync_item_metadata_select_options()
