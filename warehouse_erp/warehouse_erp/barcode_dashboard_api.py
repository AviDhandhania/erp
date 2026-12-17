"""API endpoints for the Barcode Management Workspace & Page."""

from __future__ import annotations

import json
from typing import Any

import frappe
from frappe.utils import cint, flt, nowdate


@frappe.whitelist()
def get_dashboard_summary(filters: str | dict[str, Any] | None = None) -> dict[str, Any]:
    frappe.has_permission("Item", "read", throw=True)
    if isinstance(filters, str):
        filters = json.loads(filters) if filters.strip() else {}
    filters = filters or {}

    total_barcodes = frappe.db.count("Barcode Registry", {"status": ["!=", "Deleted"]})
    total_active_items = frappe.db.count("Item", {"has_variants": 0, "disabled": 0})
    without_barcodes_count = frappe.db.sql(
        """
        SELECT COUNT(*)
        FROM `tabItem` i
        LEFT JOIN `tabItem Barcode` ib ON ib.parent = i.name
        WHERE IFNULL(i.has_variants, 0) = 0
          AND IFNULL(i.disabled, 0) = 0
          AND ib.name IS NULL
        """
    )[0][0]

    duplicate_rows = frappe.db.sql(
        """
        SELECT barcode, COUNT(*) AS cnt
        FROM `tabItem Barcode`
        GROUP BY barcode
        HAVING cnt > 1
        """,
        as_dict=True,
    )

    printed_today = frappe.db.sql(
        """
        SELECT IFNULL(SUM(quantity), 0)
        FROM `tabBarcode Audit Log`
        WHERE event_type IN ('Printed', 'Reprinted')
          AND DATE(event_timestamp) = %s
        """,
        (nowdate(),),
    )[0][0]

    conditions = ["br.status != 'Deleted'"]
    params: list[Any] = []
    if filters.get("barcode"):
        conditions.append("br.barcode LIKE %s")
        params.append(f"%{filters['barcode'].strip()}%")
    if filters.get("article_number"):
        conditions.append("br.article_number LIKE %s")
        params.append(f"%{filters['article_number'].strip()}%")
    if filters.get("item_code"):
        conditions.append("(br.item_code LIKE %s OR br.item_name LIKE %s)")
        val = f"%{filters['item_code'].strip()}%"
        params.extend([val, val])
    if filters.get("brand"):
        conditions.append("br.brand = %s")
        params.append(filters["brand"])
    if filters.get("size"):
        conditions.append("br.size LIKE %s")
        params.append(f"%{filters['size'].strip()}%")
    if filters.get("colour"):
        conditions.append("br.colour LIKE %s")
        params.append(f"%{filters['colour'].strip()}%")
    if filters.get("supplier"):
        conditions.append("br.last_supplier = %s")
        params.append(filters["supplier"])

    warehouse_join = ""
    if filters.get("warehouse"):
        warehouse_join = "INNER JOIN `tabBin` b_filter ON b_filter.item_code = br.item_code AND b_filter.warehouse = %s AND b_filter.actual_qty > 0"
        params_final = [filters["warehouse"], *params]
    else:
        params_final = params

    where_sql = " AND ".join(conditions)
    directory = frappe.db.sql(
        f"""
        SELECT
            br.barcode,
            br.barcode_type,
            br.status,
            br.item_code,
            br.item_name,
            br.article_number,
            br.brand,
            br.size,
            br.colour,
            br.mrp,
            br.last_supplier,
            br.last_purchase_receipt,
            br.print_count,
            br.last_printed_on,
            IFNULL((SELECT SUM(actual_qty) FROM `tabBin` b WHERE b.item_code = br.item_code), 0) AS total_stock
        FROM `tabBarcode Registry` br
        {warehouse_join}
        WHERE {where_sql}
        ORDER BY br.creation DESC
        LIMIT 100
        """,
        tuple(params_final),
        as_dict=True,
    )

    recent_prs = frappe.get_all(
        "Purchase Receipt",
        filters={"docstatus": ["<", 2]},
        fields=["name", "supplier", "posting_date", "status"],
        order_by="creation desc",
        limit_page_length=20,
    )

    recent_logs = frappe.get_all(
        "Barcode Audit Log",
        fields=["event_type", "barcode", "item_code", "user", "event_timestamp", "quantity", "reference_name", "details"],
        order_by="creation desc",
        limit_page_length=30,
    )

    return {
        "kpis": {
            "total_barcodes": cint(total_barcodes),
            "total_active_items": cint(total_active_items),
            "without_barcodes": cint(without_barcodes_count),
            "duplicate_warnings": len(duplicate_rows),
            "printed_today": cint(printed_today),
        },
        "duplicates": duplicate_rows,
        "directory": directory,
        "recent_purchase_receipts": recent_prs,
        "recent_logs": recent_logs,
    }
