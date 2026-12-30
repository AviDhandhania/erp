"""Safely re-open a Submitted document to Draft keeping the original document name (no -1 suffix)."""

from __future__ import annotations

import frappe
from frappe import _

from warehouse_erp.roles import ROLE_BUSINESS_ADMIN
from warehouse_erp.security import require_role

ALLOWED_AMEND_DOCTYPES = {
    "Purchase Order",
    "Purchase Receipt",
    "Purchase Invoice",
    "Sales Order",
    "Delivery Note",
    "Sales Invoice",
    "Stock Entry",
    "Payment Entry",
    "Journal Entry",
    "Employee Advance",
    "Expense Claim",
}


@frappe.whitelist(methods=["POST"])
def reopen_for_amend(doctype: str, docname: str) -> dict:
    """Cancel a submitted document cleanly, remove cancelled ledger rows, and reopen it as Draft with the same name."""
    require_role({ROLE_BUSINESS_ADMIN})

    if doctype not in ALLOWED_AMEND_DOCTYPES:
        frappe.throw(_("In-place amendment is not supported for {0}.").format(doctype))

    doc = frappe.get_doc(doctype, docname)
    frappe.has_permission(doctype, "cancel", doc=doc, throw=True)
    frappe.has_permission(doctype, "write", doc=doc, throw=True)

    if doc.docstatus != 1:
        frappe.throw(_("{0} {1} must be Submitted to amend in-place.").format(doctype, docname))

    if (doc.get("irn") or "").strip():
        frappe.throw(_("Cancel the e-Invoice (IRN) before amending {0}.").format(docname))
    if (doc.get("ewaybill") or "").strip():
        frappe.throw(_("Cancel the e-Waybill before amending {0}.").format(docname))

    # Native cancel reverses Bins, PO/SO billed/received progress, and validates no active downstream links exist.
    doc.cancel()

    # Remove cancelled/delinked ledger rows for this voucher so re-submitting with the same name stays clean.
    for ledger_dt, cancel_col in (
        ("GL Entry", "is_cancelled"),
        ("Stock Ledger Entry", "is_cancelled"),
        ("Payment Ledger Entry", "delinked"),
        ("Advance Payment Ledger Entry", "delinked"),
    ):
        if frappe.db.table_exists(ledger_dt):
            frappe.db.sql(
                f"DELETE FROM `tab{ledger_dt}` WHERE voucher_type = %s AND voucher_no = %s AND `{cancel_col}` = 1",
                (doctype, docname),
            )

    # Reset parent & child table docstatus back to 0 (Draft) keeping the exact original name.
    frappe.db.set_value(doctype, docname, {"docstatus": 0, "amended_from": None}, update_modified=True)
    meta = frappe.get_meta(doctype)
    for df in meta.get_table_fields():
        child_dt = df.options
        if child_dt and frappe.db.table_exists(child_dt):
            frappe.db.sql(
                f"UPDATE `tab{child_dt}` SET docstatus = 0 WHERE parent = %s AND parenttype = %s",
                (docname, doctype),
            )

    frappe.get_doc(
        {
            "doctype": "Comment",
            "comment_type": "Info",
            "reference_doctype": doctype,
            "reference_name": docname,
            "content": _("Re-opened to Draft for in-place amendment (keeping original ID) by {0}.").format(
                frappe.session.user
            ),
        }
    ).insert(ignore_permissions=True)

    frappe.db.commit()
    return {"doctype": doctype, "name": docname, "docstatus": 0}
