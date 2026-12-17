"""Role-tailored Home dashboard API for Quality ERP."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import frappe
from frappe.utils import getdate, nowdate


def _detect_quality_role(user: str) -> str:
    roles = set(frappe.get_roles(user))
    if user == "Administrator" or roles & {"System Manager", "Clothing Business Administrator"}:
        return "admin"
    if "Clothing Quality Manager" in roles:
        return "manager"
    if "Clothing Quality Inspector" in roles:
        return "inspector"
    return "quality"


@frappe.whitelist()
def get_quality_home_data() -> dict[str, Any]:
    user = frappe.session.user
    role_key = _detect_quality_role(user)
    today = getdate(nowdate())
    start_14d = today - timedelta(days=13)
    start_30d = today - timedelta(days=29)

    pending_sqi = 0
    approved_30d = 0
    rejected_30d = 0
    day_counts: dict[str, int] = {str(start_14d + timedelta(days=i)): 0 for i in range(14)}
    status_counts: dict[str, int] = {}

    if frappe.db.exists("DocType", "Supplier Quality Inspection") and frappe.has_permission("Supplier Quality Inspection", "read"):
        pending_sqi = len(
            frappe.get_list("Supplier Quality Inspection", filters={"docstatus": 0}, fields=["name"], limit_page_length=500)
        )
        recent_sqi = frappe.get_list(
            "Supplier Quality Inspection",
            filters={"creation": [">=", str(start_30d)]},
            fields=["creation", "status", "docstatus"],
            limit_page_length=500,
        )
        for row in recent_sqi:
            d = str(getdate(row.creation))
            if d in day_counts:
                day_counts[d] += 1
            st = row.status or "Draft"
            status_counts[st] = status_counts.get(st, 0) + 1
            if st in ("Approved", "Passed", "Accepted"):
                approved_30d += 1
            elif st in ("Rejected", "Failed", "Hold"):
                rejected_30d += 1

    active_cycles = 0
    if frappe.db.exists("DocType", "Production Quality Cycle") and frappe.has_permission("Production Quality Cycle", "read"):
        active_cycles = len(
            frappe.get_list(
                "Production Quality Cycle",
                filters={"status": ["not in", ["Completed", "Closed", "Cancelled"]]},
                fields=["name"],
                limit_page_length=500,
            )
        )

    open_claims = 0
    if frappe.db.exists("DocType", "Supplier Quality Claim") and frappe.has_permission("Supplier Quality Claim", "read"):
        open_claims = len(
            frappe.get_list(
                "Supplier Quality Claim",
                filters={"status": ["not in", ["Closed", "Resolved", "Cancelled"]]},
                fields=["name"],
                limit_page_length=500,
            )
        )

    pending_quarantine = 0
    if frappe.db.exists("DocType", "Return Quarantine") and frappe.has_permission("Return Quarantine", "read"):
        pending_quarantine = len(
            frappe.get_list(
                "Return Quarantine",
                filters={"inspection_status": ["in", ["Quarantined", "Pending Inspection"]]},
                fields=["name"],
                limit_page_length=500,
            )
        )

    total_decided = approved_30d + rejected_30d
    pass_rate = round((approved_30d / total_decided) * 100, 1) if total_decided else 0.0

    return {
        "role_key": role_key,
        "kpis": {
            "pending_sqi": pending_sqi,
            "active_cycles": active_cycles,
            "open_claims": open_claims,
            "pending_quarantine": pending_quarantine,
            "approved_30d": approved_30d,
            "rejected_30d": rejected_30d,
            "pass_rate": pass_rate,
        },
        "charts": {
            "labels": [d[5:] for d in day_counts.keys()],
            "inspection_counts": list(day_counts.values()),
            "status_labels": list(status_counts.keys()) or ["None"],
            "status_values": list(status_counts.values()) or [0],
        },
    }
