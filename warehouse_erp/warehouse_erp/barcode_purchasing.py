"""Purchase Receipt & Purchase Invoice barcode integration."""

from __future__ import annotations

from typing import Any

import frappe
from frappe import _
from frappe.utils import cint, flt

from warehouse_erp.barcode_generator import _ensure_item_has_barcode, log_barcode_audit


def on_purchase_receipt_validate(doc, method=None):
    """Enforce target-warehouse scope for Warehouse Managers and populate item barcodes."""
    from warehouse_erp.security import assigned_warehouses, get_current_user, is_warehouse_admin, is_warehouse_manager

    user = get_current_user()
    if not is_warehouse_admin(user) and is_warehouse_manager(user):
        allowed = set(assigned_warehouses(user))
        target_whs = set()
        if doc.get("set_warehouse"):
            target_whs.add(doc.get("set_warehouse"))
        for row in doc.get("items") or []:
            if row.get("warehouse"):
                target_whs.add(row.get("warehouse"))
        if not target_whs or not target_whs.issubset(allowed):
            frappe.throw(
                _("You may only create or modify Purchase Receipts for your assigned target warehouse(s)."),
                frappe.PermissionError,
            )

    settings = frappe.get_single("Barcode Settings")
    auto_gen = cint(settings.generate_on_purchase_receipt)

    for row in doc.get("items") or []:
        if row.get("purchase_order_item"):
            po_qty = frappe.db.get_value("Purchase Order Item", row.purchase_order_item, "qty")
            if po_qty is not None:
                row.custom_ordered_qty = flt(po_qty)
        if not row.item_code:
            continue
        item_doc = frappe.get_doc("Item", row.item_code)
        if cint(item_doc.has_variants):
            continue

        barcode = item_doc.get("custom_primary_barcode")
        if not barcode and item_doc.get("barcodes"):
            barcode = item_doc.barcodes[0].barcode

        if not barcode and auto_gen:
            res = _ensure_item_has_barcode(item_doc, event_type="Generated")
            barcode = res.get("barcode")

        if barcode:
            row.custom_barcode = barcode
            if hasattr(row, "barcode") and not row.barcode:
                row.barcode = barcode


def on_purchase_receipt_submit(doc, method=None):
    """Link supplier, Purchase Receipt, rate, and serials to Barcode Registry."""
    for row in doc.get("items") or []:
        if row.get("purchase_order_item"):
            po_qty = frappe.db.get_value("Purchase Order Item", row.purchase_order_item, "qty")
            if po_qty is not None:
                row.custom_ordered_qty = flt(po_qty)
        if not row.item_code:
            continue
        barcode = row.get("custom_barcode") or frappe.db.get_value(
            "Item", row.item_code, "custom_primary_barcode"
        )
        if not barcode or not frappe.db.exists("Barcode Registry", barcode):
            continue

        updates = {
            "last_supplier": doc.supplier,
            "last_purchase_receipt": doc.name,
            "last_purchase_rate": flt(row.rate),
        }
        existing_packed = frappe.db.get_value("Barcode Registry", barcode, "packed_on_date")
        if not existing_packed:
            updates["packed_on_date"] = doc.posting_date

        frappe.db.set_value("Barcode Registry", barcode, updates, update_modified=True)

        if row.get("serial_no"):
            serials = [s.strip() for s in str(row.serial_no).replace(",", "\n").splitlines() if s.strip()]
            if serials:
                log_barcode_audit(
                    event_type="Serial Linked",
                    barcode=barcode,
                    item_code=row.item_code,
                    reference_doctype="Purchase Receipt",
                    reference_name=doc.name,
                    quantity=len(serials),
                    details=f"Serials: {', '.join(serials[:10])}",
                )


def on_purchase_invoice_submit(doc, method=None):
    """Link supplier and Purchase Invoice to Barcode Registry."""
    for row in doc.get("items") or []:
        if row.get("purchase_order_item"):
            po_qty = frappe.db.get_value("Purchase Order Item", row.purchase_order_item, "qty")
            if po_qty is not None:
                row.custom_ordered_qty = flt(po_qty)
        if not row.item_code:
            continue
        barcode = row.get("custom_barcode") or frappe.db.get_value(
            "Item", row.item_code, "custom_primary_barcode"
        )
        if not barcode or not frappe.db.exists("Barcode Registry", barcode):
            continue

        frappe.db.set_value(
            "Barcode Registry",
            barcode,
            {
                "last_supplier": doc.supplier,
                "last_purchase_invoice": doc.name,
                "last_purchase_rate": flt(row.rate),
            },
            update_modified=True,
        )


@frappe.whitelist()
def get_purchase_receipt_barcodes(purchase_receipt: str) -> list[dict[str, Any]]:
    """Return items and barcodes for a Purchase Receipt for immediate label printing."""
    frappe.has_permission("Purchase Receipt", "read", doc=purchase_receipt, throw=True)
    pr = frappe.get_doc("Purchase Receipt", purchase_receipt)
    result = []
    for row in pr.get("items") or []:
        barcode = row.get("custom_barcode") or frappe.db.get_value(
            "Item", row.item_code, "custom_primary_barcode"
        )
        if not barcode:
            item_doc = frappe.get_doc("Item", row.item_code)
            if not cint(item_doc.has_variants):
                res = _ensure_item_has_barcode(item_doc, event_type="Generated")
                barcode = res.get("barcode")
        result.append(
            {
                "item_code": row.item_code,
                "item_name": row.item_name,
                "barcode": barcode or "",
                "qty": cint(row.qty) or 1,
                "warehouse": row.warehouse,
            }
        )
    return result


@frappe.whitelist(methods=["POST"])
def get_po_ordered_quantities(po_items: list[str] | str) -> dict[str, float]:
    """Return Ordered Qty from Purchase Order Item names for Purchase Receipt comparison (no prices)."""
    if not frappe.has_permission("Purchase Receipt", "read"):
        frappe.throw(_("Not permitted"), frappe.PermissionError)
    if isinstance(po_items, str):
        po_items = frappe.parse_json(po_items) or []
    names = [str(n).strip() for n in po_items if n]
    if not names:
        return {}
    rows = frappe.get_all(
        "Purchase Order Item",
        filters={"name": ["in", names]},
        fields=["name", "qty"],
    )
    return {r["name"]: flt(r["qty"]) for r in rows}


@frappe.whitelist()
def get_pr_source_items(
    purchase_orders: list[str] | str | None = None,
    purchase_invoices: list[str] | str | None = None,
) -> list[dict[str, Any]]:
    """Return item codes and source references from linked POs/PIs (no prices) for carton receiving."""
    if not frappe.has_permission("Purchase Receipt", "read"):
        frappe.throw(_("Not permitted"), frappe.PermissionError)
    if isinstance(purchase_orders, str):
        purchase_orders = frappe.parse_json(purchase_orders) or []
    if isinstance(purchase_invoices, str):
        purchase_invoices = frappe.parse_json(purchase_invoices) or []

    out: list[dict[str, Any]] = []
    pos = [str(p).strip() for p in (purchase_orders or []) if p]
    pis = [str(p).strip() for p in (purchase_invoices or []) if p]

    if pos:
        for r in frappe.get_all(
            "Purchase Order Item",
            filters={"parent": ["in", pos]},
            fields=["name", "parent", "item_code", "qty", "uom", "warehouse"],
            order_by="idx asc",
        ):
            out.append(
                {
                    "item_code": r["item_code"],
                    "ordered_qty": flt(r["qty"]),
                    "uom": r.get("uom") or "",
                    "warehouse": r.get("warehouse") or "",
                    "purchase_order": r["parent"],
                    "purchase_order_item": r["name"],
                }
            )
    if pis:
        for r in frappe.get_all(
            "Purchase Invoice Item",
            filters={"parent": ["in", pis]},
            fields=["name", "parent", "item_code", "qty", "uom", "warehouse"],
            order_by="idx asc",
        ):
            out.append(
                {
                    "item_code": r["item_code"],
                    "ordered_qty": flt(r["qty"]),
                    "uom": r.get("uom") or "",
                    "warehouse": r.get("warehouse") or "",
                    "purchase_invoice": r["parent"],
                    "purchase_invoice_item": r["name"],
                }
            )
    return out


def validate_po_no_duplicate_items(doc, method=None) -> None:
    """Prevent adding the same item_code more than once on a Purchase Order."""
    seen: dict[str, int] = {}
    for row in doc.get("items") or []:
        code = (row.get("item_code") or "").strip()
        if not code:
            continue
        if code in seen:
            frappe.throw(
                _("Item {0} is already added in Row #{1}. Please update its quantity instead of adding it twice.").format(
                    frappe.bold(code), seen[code]
                )
            )
        seen[code] = row.idx or len(seen) + 1


def populate_pr_rates_from_source(doc, method=None) -> None:
    """Server-side: allow zero qty on Draft Purchase Receipts (for carton counting) and populate zero rates from linked PO/PI items."""
    if cint(doc.docstatus) == 0:
        doc.flags.allow_zero_qty = True
    has_zero_ref_rate = False
    for row in doc.get("items") or []:
        if flt(row.rate) > 0:
            continue
        src_rate = 0.0
        has_ref = False
        if row.get("purchase_order_item"):
            has_ref = True
            src_rate = flt(
                frappe.db.get_value("Purchase Order Item", row.purchase_order_item, "rate")
            )
        elif row.get("purchase_invoice_item"):
            has_ref = True
            src_rate = flt(
                frappe.db.get_value("Purchase Invoice Item", row.purchase_invoice_item, "rate")
            )
        if not has_ref and not src_rate and row.get("item_code"):
            src_rate = flt(
                frappe.db.get_value(
                    "Item Price",
                    {"item_code": row.item_code, "buying": 1},
                    "price_list_rate",
                )
            )
        if src_rate > 0:
            row.rate = src_rate
            row.price_list_rate = src_rate
            if cint(row.get("allow_zero_valuation_rate")):
                row.allow_zero_valuation_rate = 0
        else:
            if has_ref:
                has_zero_ref_rate = True
            if cint(doc.docstatus) == 0:
                # Warehouse staff cannot see or edit buying rates; allow saving Draft PRs even if rate is 0
                row.allow_zero_valuation_rate = 1
    if has_zero_ref_rate:
        doc.buying_price_list = None


@frappe.whitelist()
def get_item_quick_preview(item_code: str) -> dict[str, Any]:
    """Return safe visual & identification details (image, article no, size, colour, metadata, barcode) for an Item (no buying prices)."""
    frappe.has_permission("Item", "read", throw=True)
    code = (item_code or "").strip()
    if not code or not frappe.db.exists("Item", code):
        return {}
    doc = frappe.get_doc("Item", code)
    from warehouse_erp.barcode_numbering import extract_item_metadata

    meta = extract_item_metadata(doc)
    image = ""
    # Prefer Clothing Product Image child table on item or template first
    for parent_code in [code, doc.get("variant_of")]:
        if not parent_code:
            continue
        img_row = frappe.db.get_value(
            "Clothing Product Image",
            {"parent": parent_code},
            "image",
            order_by="idx asc",
        )
        if img_row:
            image = img_row
            break
    if not image:
        image = (doc.get("image") or "").strip()
    if not image and doc.get("variant_of"):
        image = (frappe.db.get_value("Item", doc.variant_of, "image") or "").strip()

    def _meta_val(field: str) -> str:
        val = (doc.get(field) or "").strip()
        if not val and doc.get("variant_of"):
            val = (frappe.db.get_value("Item", doc.variant_of, field) or "").strip()
        return val

    return {
        "item_code": doc.item_code,
        "item_name": doc.item_name,
        "image": image,
        "brand": _meta_val("brand"),
        "item_group": doc.item_group or "",
        "stock_uom": doc.stock_uom or "",
        "article_number": meta.get("article_number") or "",
        "size": meta.get("size") or "",
        "colour": meta.get("colour") or "",
        "category": _meta_val("custom_clothing_category"),
        "product_type": _meta_val("custom_clothing_product_type"),
        "fit": _meta_val("custom_clothing_fit"),
        "pattern": _meta_val("custom_clothing_pattern"),
        "barcode": (doc.get("custom_primary_barcode") or "").strip(),
    }
