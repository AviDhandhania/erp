"""SIS (Shop-in-Shop) vs Buy & Sell discount rate helpers and hooks."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import flt

from sales_erp.security import has_retailer_access

RETAILER_TYPE_SIS = "SIS (Shop-in-Shop)"
SIS_DISCOUNT_DOCTYPES = ("Sales Order", "Delivery Note", "Sales Invoice")


def get_default_sis_discount_percentage() -> float:
    """Return global default SIS discount percentage from Clothing Sales Settings."""
    if not frappe.db.exists("DocType", "Clothing Sales Settings"):
        return 0.0
    val = flt(frappe.db.get_single_value("Clothing Sales Settings", "sis_default_discount_percentage"))
    return max(0.0, min(val, 100.0))


def get_sis_discount_percentage(customer: str | None) -> float:
    """Return effective discount percentage for a customer (per-customer override, or SIS global default)."""
    cust = (customer or "").strip()
    if not cust:
        return 0.0
    row = frappe.db.get_value(
        "Customer",
        cust,
        ["customer_group", "custom_sis_discount_percentage"],
        as_dict=True,
    )
    if not row:
        return 0.0
    pct = flt(row.get("custom_sis_discount_percentage"))
    if pct <= 0 and (row.get("customer_group") or "").strip() == RETAILER_TYPE_SIS:
        pct = get_default_sis_discount_percentage()
    return max(0.0, min(pct, 100.0))


@frappe.whitelist()
def get_customer_sis_discount(customer: str | None = None) -> dict:
    """Return whether customer is SIS (Shop-in-Shop) and its effective discount percentage."""
    cust = (customer or "").strip()
    if not cust:
        return {
            "is_sis": False,
            "discount_percentage": 0.0,
            "default_sis_discount_percentage": get_default_sis_discount_percentage(),
        }
    if not frappe.has_permission("Customer", "read") and not has_retailer_access(cust):
        frappe.throw(_("Not permitted to access Customer {0}").format(cust), frappe.PermissionError)

    group = (frappe.db.get_value("Customer", cust, "customer_group") or "").strip()
    is_sis = group == RETAILER_TYPE_SIS
    return {
        "is_sis": is_sis,
        "discount_percentage": get_sis_discount_percentage(cust),
        "default_sis_discount_percentage": get_default_sis_discount_percentage(),
    }


def on_customer_validate(doc, method=None):
    """Validate Default Discount (%) on Customer and prefill SIS default for new SIS customers."""
    if not doc.meta.has_field("custom_sis_discount_percentage"):
        return
    pct = flt(doc.get("custom_sis_discount_percentage"))
    if pct < 0 or pct > 100:
        frappe.throw(_("Default Discount (%) must be between 0 and 100."))
    if (doc.get("customer_group") or "").strip() == RETAILER_TYPE_SIS and pct == 0 and doc.is_new():
        default_pct = get_default_sis_discount_percentage()
        if default_pct > 0:
            doc.custom_sis_discount_percentage = default_pct


def apply_sis_discount_on_doc(doc, method=None):
    """Apply SIS discount on draft Sales Order / Delivery Note / Sales Invoice when not manually overridden."""
    if doc.docstatus != 0 or not doc.get("customer"):
        return
    discount = get_sis_discount_percentage(doc.get("customer"))
    if discount > 0 and not flt(doc.get("additional_discount_percentage")) and not flt(doc.get("discount_amount")):
        doc.apply_discount_on = "Net Total"
        doc.additional_discount_percentage = discount
