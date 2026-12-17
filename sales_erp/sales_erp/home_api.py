"""Role-tailored Home dashboard API for Sales ERP."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import frappe
from frappe.utils import cint, flt, getdate, nowdate


def _detect_sales_role(user: str) -> tuple[str, str]:
    roles = set(frappe.get_roles(user))
    if user == "Administrator" or roles & {"System Manager", "Clothing Business Administrator"}:
        return "admin", "Business Administrator"
    if "Clothing Regional Sales Manager" in roles:
        return "rsm", "Regional Sales Manager"
    if "Clothing Area Sales Manager" in roles:
        return "asm", "Area Sales Manager"
    return "sales", "Sales Team"


@frappe.whitelist()
def get_sales_home_data() -> dict[str, Any]:
    user = frappe.session.user
    role_key, role_label = _detect_sales_role(user)
    today = getdate(nowdate())
    month_start = today.replace(day=1)
    start_14d = today - timedelta(days=13)

    open_orders = frappe.get_list(
        "Sales Order",
        filters={"docstatus": 1, "status": ["not in", ["Completed", "Closed", "Cancelled"]]},
        fields=["name", "territory", "transaction_date", "grand_total", "status"],
        limit_page_length=500,
    )
    month_orders = frappe.get_list(
        "Sales Order",
        filters={"docstatus": 1, "transaction_date": [">=", str(month_start)]},
        fields=["name", "grand_total", "transaction_date"],
        limit_page_length=500,
    )
    retailers_count = len(
        frappe.get_list("Customer", filters={"disabled": 0}, fields=["name"], limit_page_length=2000)
    )

    pending_apps = 0
    if frappe.has_permission("Retailer Application", "read"):
        pending_apps = len(
            frappe.get_list(
                "Retailer Application",
                filters={"status": ["in", ["Pending", "Under Review", "Submitted"]]},
                fields=["name"],
                limit_page_length=500,
            )
        )

    pending_visits = 0
    visit_dt = "RSM Visit Obligation" if role_key == "rsm" else "ASM Visit Obligation"
    if frappe.db.exists("DocType", visit_dt) and frappe.has_permission(visit_dt, "read"):
        pending_visits = len(
            frappe.get_list(
                visit_dt,
                filters={"status": ["in", ["Pending", "Overdue", "Due"]]},
                fields=["name"],
                limit_page_length=500,
            )
        )

    month_visits = 0
    if frappe.db.exists("DocType", "Retailer Visit") and frappe.has_permission("Retailer Visit", "read"):
        month_visits = len(
            frappe.get_list(
                "Retailer Visit",
                filters={"visit_date": [">=", str(month_start)]},
                fields=["name"],
                limit_page_length=500,
            )
        )

    pending_followups = 0
    if frappe.db.exists("DocType", "Delivery Follow-Up Obligation") and frappe.has_permission("Delivery Follow-Up Obligation", "read"):
        pending_followups = len(
            frappe.get_list(
                "Delivery Follow-Up Obligation",
                filters={"status": ["in", ["Pending", "Open", "Overdue"]]},
                fields=["name"],
                limit_page_length=500,
            )
        )

    pending_credit_reqs = 0
    if role_key in ("admin", "rsm") and frappe.db.exists("DocType", "Retailer Credit Limit Request"):
        if frappe.has_permission("Retailer Credit Limit Request", "read"):
            pending_credit_reqs = len(
                frappe.get_list(
                    "Retailer Credit Limit Request",
                    filters={"status": ["in", ["Pending", "Under Review"]]},
                    fields=["name"],
                    limit_page_length=500,
                )
            )

    invoiced_month = 0.0
    if role_key == "admin" and frappe.has_permission("Sales Invoice", "read"):
        invs = frappe.get_list(
            "Sales Invoice",
            filters={"docstatus": 1, "posting_date": [">=", str(month_start)]},
            fields=["grand_total"],
            limit_page_length=1000,
        )
        invoiced_month = sum(flt(i.grand_total) for i in invs)

    # 14-day order trend
    recent_orders = frappe.get_list(
        "Sales Order",
        filters={"docstatus": 1, "transaction_date": [">=", str(start_14d)]},
        fields=["transaction_date", "grand_total"],
        limit_page_length=500,
    )
    day_counts: dict[str, int] = {str(start_14d + timedelta(days=i)): 0 for i in range(14)}
    for o in recent_orders:
        d = str(o.transaction_date)
        if d in day_counts:
            day_counts[d] += 1

    status_counts: dict[str, int] = {}
    for o in open_orders:
        st = o.status or "Draft"
        status_counts[st] = status_counts.get(st, 0) + 1

    return {
        "role_key": role_key,
        "role_label": role_label,
        "kpis": {
            "open_orders": len(open_orders),
            "month_orders_count": len(month_orders),
            "month_orders_value": sum(flt(o.grand_total) for o in month_orders),
            "invoiced_month": invoiced_month,
            "retailers_count": retailers_count,
            "pending_visits": pending_visits,
            "month_visits": month_visits,
            "pending_followups": pending_followups,
            "pending_apps": pending_apps,
            "pending_credit_reqs": pending_credit_reqs,
        },
        "charts": {
            "labels": [d[5:] for d in day_counts.keys()],
            "order_counts": list(day_counts.values()),
            "status_labels": list(status_counts.keys()) or ["None"],
            "status_values": list(status_counts.values()) or [0],
        },
    }
