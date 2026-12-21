"""Role-tailored Home dashboard API for Warehouse ERP."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import frappe
from frappe.utils import cint, flt, getdate, nowdate

from warehouse_erp.security import assigned_warehouses, is_warehouse_admin


@frappe.whitelist()
def get_warehouse_home_data() -> dict[str, Any]:
    user = frappe.session.user
    is_admin = is_warehouse_admin(user)
    full_name = frappe.db.get_value("User", user, "full_name") or user
    today = getdate(nowdate())
    start_14d = today - timedelta(days=13)
    allowed_wh = None if is_admin else list(assigned_warehouses(user) or [])

    fulfillment_orders = len(
        frappe.get_list(
            "Sales Order",
            filters={"docstatus": 1, "status": ["in", ["To Deliver and Bill", "To Deliver"]]},
            fields=["name"],
            limit_page_length=500,
        )
    )
    open_pick_lists = len(
        frappe.get_list("Pick List", filters={"docstatus": 0}, fields=["name"], limit_page_length=500)
    )
    draft_delivery_notes = len(
        frappe.get_list("Delivery Note", filters={"docstatus": 0}, fields=["name"], limit_page_length=500)
    )
    pending_handoffs = 0
    if frappe.db.exists("DocType", "Delivery Handoff") and frappe.has_permission("Delivery Handoff", "read"):
        pending_handoffs = len(
            frappe.get_list(
                "Delivery Handoff",
                filters={"status": ["in", ["Pending", "Out for Delivery", "Dispatched"]]},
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

    total_barcodes = frappe.db.count("Barcode Registry", {"status": ["!=", "Deleted"]})
    printed_today = cint(
        frappe.db.sql(
            """
            SELECT IFNULL(SUM(quantity), 0)
            FROM `tabBarcode Audit Log`
            WHERE event_type IN ('Printed', 'Reprinted') AND DATE(event_timestamp) = %s
            """,
            (nowdate(),),
        )[0][0]
    )

    recent_dns = frappe.get_list(
        "Delivery Note",
        filters={"docstatus": 1, "posting_date": [">=", str(start_14d)]},
        fields=["posting_date"],
        limit_page_length=500,
    )
    day_counts: dict[str, int] = {str(start_14d + timedelta(days=i)): 0 for i in range(14)}
    for dn in recent_dns:
        d = str(dn.posting_date)
        if d in day_counts:
            day_counts[d] += 1

    if allowed_wh is not None:
        if allowed_wh:
            wh_bins = frappe.db.sql(
                """
                SELECT warehouse, SUM(actual_qty) AS total_qty, SUM(stock_value) AS total_val
                FROM `tabBin`
                WHERE actual_qty > 0 AND warehouse IN %s
                GROUP BY warehouse
                ORDER BY total_qty DESC
                LIMIT 8
                """,
                (tuple(allowed_wh),),
                as_dict=True,
            )
        else:
            wh_bins = []
    else:
        wh_bins = frappe.db.sql(
            """
            SELECT warehouse, SUM(actual_qty) AS total_qty, SUM(stock_value) AS total_val
            FROM `tabBin`
            WHERE actual_qty > 0
            GROUP BY warehouse
            ORDER BY total_qty DESC
            LIMIT 8
            """,
            as_dict=True,
        )

    total_stock_qty = sum(flt(b.total_qty) for b in wh_bins)
    total_stock_val = sum(flt(b.total_val) for b in wh_bins) if is_admin else 0.0

    # Warehouse Reminders (warehouse-scoped via frappe.get_list, zero buying prices)
    today_date = frappe.utils.getdate(nowdate())
    incoming_pos = frappe.get_list(
        "Purchase Order",
        filters={"docstatus": 1, "status": ["in", ["To Receive and Bill", "To Receive"]]},
        fields=["name", "supplier", "schedule_date", "per_received"],
        order_by="schedule_date asc",
        limit_page_length=8,
    )
    reminders: list[dict[str, Any]] = []
    for po in incoming_pos:
        sched = frappe.utils.getdate(po.schedule_date) if po.schedule_date else None
        if sched and sched < today_date:
            urgency, badge = "red", "Overdue"
        elif sched and sched == today_date:
            urgency, badge = "orange", "Due Today"
        else:
            urgency, badge = "blue", "Upcoming"
        reminders.append(
            {
                "title": f"Incoming PO {po.name}",
                "subtitle": f"{po.supplier} • Expected: {po.schedule_date or 'TBD'} ({flt(po.per_received):.0f}% received)",
                "badge": badge,
                "color": urgency,
                "route": ["Form", "Purchase Order", po.name],
            }
        )
    draft_prs = frappe.get_list(
        "Purchase Receipt",
        filters={"docstatus": 0},
        fields=["name", "supplier", "posting_date"],
        order_by="modified desc",
        limit_page_length=5,
    )
    for pr in draft_prs:
        reminders.append(
            {
                "title": f"Draft Purchase Receipt {pr.name}",
                "subtitle": f"{pr.supplier} • Posted: {pr.posting_date} — Ready to verify & submit",
                "badge": "Draft",
                "color": "orange",
                "route": ["Form", "Purchase Receipt", pr.name],
            }
        )
    if open_pick_lists:
        reminders.append(
            {
                "title": f"{open_pick_lists} Open Pick List(s) to Pick & Pack",
                "subtitle": "Complete picking and packing for pending fulfillment orders",
                "badge": "Action",
                "color": "blue",
                "route": ["List", "Pick List"],
            }
        )
    if pending_quarantine:
        reminders.append(
            {
                "title": f"{pending_quarantine} Return Quarantine Item(s) Pending",
                "subtitle": "Inspect returned stock before restocking",
                "badge": "Quarantine",
                "color": "red",
                "route": ["List", "Return Quarantine"],
            }
        )

    return {
        "is_admin": is_admin,
        "full_name": full_name,
        "reminders": reminders,
        "kpis": {
            "fulfillment_orders": fulfillment_orders,
            "open_pick_lists": open_pick_lists,
            "draft_delivery_notes": draft_delivery_notes,
            "pending_handoffs": pending_handoffs,
            "pending_quarantine": pending_quarantine,
            "total_stock_qty": total_stock_qty,
            "total_stock_val": total_stock_val,
            "total_barcodes": total_barcodes,
            "printed_today": printed_today,
        },
        "charts": {
            "labels": [d[5:] for d in day_counts.keys()],
            "dispatch_counts": list(day_counts.values()),
            "wh_labels": [b.warehouse.replace(" - TCED", "") for b in wh_bins] or ["No Stock"],
            "wh_qtys": [flt(b.total_qty) for b in wh_bins] or [0],
        },
    }
