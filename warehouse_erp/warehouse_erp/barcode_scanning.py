"""Universal barcode lookup and transaction scanning API."""

from __future__ import annotations

from typing import Any

import frappe
from frappe import _
from frappe.utils import flt

from warehouse_erp.barcode_numbering import extract_item_metadata


@frappe.whitelist()
def scan_barcode(barcode_text: str, warehouse: str | None = None) -> dict[str, Any]:
    """Resolve a scanned barcode (Item Barcode, Barcode Registry, Serial No, or Item Code)."""
    frappe.has_permission("Item", "read", throw=True)
    raw = str(barcode_text or "").strip()
    if raw.startswith("{"):
        try:
            parsed = frappe.parse_json(raw)
            if isinstance(parsed, dict):
                raw = str(parsed.get("scan_text") or parsed.get("barcode") or (parsed.get("details") or {}).get("barcode") or "").strip()
        except Exception:
            pass
    if not raw:
        frappe.throw(_("Please enter or scan a barcode."))

    item_code = None
    barcode = raw
    barcode_type = "Code 128"
    serial_no = None

    # 1. Check native Item Barcode
    ib = frappe.db.get_value(
        "Item Barcode", {"barcode": raw}, ["parent", "barcode_type"], as_dict=True
    )
    if ib:
        item_code = ib.parent
        barcode_type = ib.barcode_type or "Code 128"

    # 2. Check Barcode Registry
    if not item_code:
        reg = frappe.db.get_value(
            "Barcode Registry", raw, ["item_code", "barcode_type", "status"], as_dict=True
        )
        if reg:
            if reg.status == "Deleted":
                frappe.throw(_("Barcode '{0}' belongs to a deleted product ({1}).").format(raw, reg.item_code))
            item_code = reg.item_code
            barcode_type = reg.barcode_type or "Code 128"

    # 3. Check Serial No
    if not item_code and frappe.db.exists("Serial No", raw):
        sn = frappe.db.get_value("Serial No", raw, ["item_code", "warehouse"], as_dict=True)
        if sn:
            item_code = sn.item_code
            serial_no = raw
            if not warehouse and sn.warehouse:
                warehouse = sn.warehouse

    # 4. Direct Item Code fallback
    if not item_code and frappe.db.exists("Item", raw):
        item_code = raw

    if not item_code or not frappe.db.exists("Item", item_code):
        return {
            "found": False,
            "barcode": raw,
            "message": _("No product found for barcode '{0}'.").format(raw),
        }

    item_doc = frappe.get_doc("Item", item_code)
    meta = extract_item_metadata(item_doc)
    primary_barcode = (
        item_doc.get("custom_primary_barcode")
        or (item_doc.barcodes[0].barcode if item_doc.get("barcodes") else barcode)
    )

    bins = frappe.get_all(
        "Bin",
        filters={"item_code": item_code},
        fields=["warehouse", "actual_qty", "reserved_qty", "projected_qty"],
        order_by="actual_qty desc",
    )
    total_qty = sum(flt(b.actual_qty) for b in bins)
    wh_qty = total_qty
    if warehouse:
        wh_qty = sum(flt(b.actual_qty) for b in bins if b.warehouse == warehouse)

    default_wh = warehouse or (bins[0].warehouse if bins else "")

    return {
        "found": True,
        "barcode": primary_barcode or raw,
        "barcode_type": barcode_type,
        "serial_no": serial_no,
        "item_code": item_doc.item_code,
        "item_name": item_doc.item_name,
        "brand": item_doc.brand or "",
        "item_group": item_doc.item_group or "",
        "article_number": meta["article_number"],
        "size": meta["size"],
        "colour": meta["colour"],
        "mrp": meta["mrp"],
        "selling_price": meta["selling_price"],
        "stock_uom": item_doc.stock_uom,
        "available_qty": flt(wh_qty),
        "total_stock_qty": flt(total_qty),
        "default_warehouse": default_wh,
        "warehouse_stock": bins,
    }
