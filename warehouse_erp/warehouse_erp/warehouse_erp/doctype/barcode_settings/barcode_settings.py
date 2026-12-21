from frappe.model.document import Document
import frappe
from frappe import _


class BarcodeSettings(Document):
    def validate(self):
        if not (frappe.flags.in_install or frappe.flags.in_patch or frappe.flags.in_migrate):
            from warehouse_erp.roles import ROLE_BUSINESS_ADMIN
            from warehouse_erp.security import require_role

            require_role({ROLE_BUSINESS_ADMIN, "Stock Manager"})
        if self.numbering_strategy == "GS1 EAN-13 (Requires Prefix)":
            prefix = (self.gs1_company_prefix or "").strip()
            if not prefix.isdigit() or not (6 <= len(prefix) <= 10):
                frappe.throw(
                    _("GS1 Company Prefix must be 6 to 10 numeric digits when using GS1 EAN-13.")
                )
        if (self.label_width_mm or 0) <= 0 or (self.label_height_mm or 0) <= 0:
            frappe.throw(_("Label dimensions must be positive."))
        if (self.hang_tag_width_mm or 0) <= 0 or (self.hang_tag_height_mm or 0) <= 0:
            frappe.throw(_("Hang tag dimensions must be positive."))
