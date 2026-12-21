"""Complete product tracking history from ERPNext Stock Ledger & transaction records."""

from __future__ import annotations

from typing import Any

import frappe
from frappe import _
from frappe.utils import flt

from warehouse_erp.barcode_scanning import scan_barcode


@frappe.whitelist()
def get_barcode_history(barcode_text: str) -> dict[str, Any]:
    """Return full product lifecycle & Stock Ledger history for a barcode."""
    frappe.has_permission("Item", "read", throw=True)
    scan_info = scan_barcode(barcode_text)
    if not scan_info.get("found"):
        return scan_info

    item_code = scan_info["item_code"]
    barcode = scan_info["barcode"]
    from warehouse_erp.security import has_any_role
    from warehouse_erp.roles import ROLE_BUSINESS_ADMIN

    is_privileged = has_any_role({ROLE_BUSINESS_ADMIN, "Stock Manager"})

    item_meta = frappe.db.get_value(
        "Item",
        item_code,
        ["creation", "modified", "disabled"],
        as_dict=True,
    ) or {}
    reg_fields = [
        "status",
        "last_purchase_receipt",
        "packed_on_date",
        "print_count",
        "last_printed_on",
    ]
    if is_privileged:
        reg_fields.extend(
            [
                "last_supplier",
                "last_purchase_invoice",
                "last_purchase_rate",
                "generated_by",
                "generated_on",
            ]
        )
    reg = (
        frappe.db.get_value(
            "Barcode Registry",
            barcode,
            reg_fields,
            as_dict=True,
        )
        or {}
    )

    sle_rows = frappe.db.sql(
        """
        SELECT
            posting_date,
            posting_time,
            voucher_type,
            voucher_no,
            warehouse,
            actual_qty,
            qty_after_transaction,
            is_cancelled
        FROM `tabStock Ledger Entry`
        WHERE item_code = %s AND IFNULL(is_cancelled, 0) = 0
        ORDER BY posting_date DESC, posting_time DESC, creation DESC
        LIMIT 100
        """,
        (item_code,),
        as_dict=True,
    )

    timeline = []
    for row in sle_rows:
        party_type = ""
        party = ""
        is_return = 0
        vtype = row.voucher_type
        vno = row.voucher_no

        can_read_voucher = frappe.has_permission(vtype, "read", doc=vno)
        if can_read_voucher:
            if vtype in ("Purchase Receipt", "Purchase Invoice"):
                info = frappe.db.get_value(vtype, vno, ["supplier", "is_return"], as_dict=True)
                if info:
                    party_type = "Supplier"
                    party = info.supplier or ""
                    is_return = info.is_return or 0
            elif vtype in ("Delivery Note", "Sales Invoice"):
                info = frappe.db.get_value(vtype, vno, ["customer", "is_return"], as_dict=True)
                if info:
                    party_type = "Customer"
                    party = info.customer or ""
                    is_return = info.is_return or 0

        event_label = vtype
        if is_return and vtype in ("Delivery Note", "Sales Invoice"):
            event_label = f"Sales Return ({vtype})"
        elif is_return and vtype in ("Purchase Receipt", "Purchase Invoice"):
            event_label = f"Purchase Return ({vtype})"

        timeline.append(
            {
                "posting_date": str(row.posting_date),
                "posting_time": str(row.posting_time),
                "voucher_type": vtype,
                "voucher_no": vno,
                "event_label": event_label,
                "warehouse": row.warehouse,
                "actual_qty": flt(row.actual_qty),
                "qty_after_transaction": flt(row.qty_after_transaction),
                "party_type": party_type,
                "party": party if can_read_voucher else "",
                "can_open": bool(can_read_voucher),
            }
        )

    audit_logs = frappe.get_all(
        "Barcode Audit Log",
        filters={"item_code": item_code},
        fields=["event_type", "barcode", "user", "event_timestamp", "reference_doctype", "reference_name", "quantity", "details"],
        order_by="creation desc",
        limit_page_length=30,
    )

    return {
        "found": True,
        "product": scan_info,
        "item_creation": str(item_meta.get("creation") or ""),
        "disabled": bool(item_meta.get("disabled")),
        "registry": reg,
        "timeline": timeline,
        "audit_logs": audit_logs,
    }
