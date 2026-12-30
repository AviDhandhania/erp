"""Generate Retailer PT (Purchase Transfer) Excel files for any material transfer or sales document."""

from __future__ import annotations

import io
from typing import Any

import frappe
from frappe import _
from frappe.utils import flt
from openpyxl import Workbook
from openpyxl.styles import Font

from warehouse_erp.barcode_numbering import extract_item_metadata

ALLOWED_PT_DOCTYPES = {
    "Stock Entry",
    "Delivery Note",
    "Sales Invoice",
    "Sales Order",
    "Pick List",
}

PT_HEADERS = [
    "BarCode-No.",
    "Product",
    "Brand",
    "Style",
    "Size",
    "Colour",
    "Lot No.",
    "Mtr.",
    "Qty.",
    "Rate \\ W.S.P.",
    "M.R.P.",
    "NET. Amt.",
    "HSN \\ SAC",
]


def _get_doc_items(doc) -> list[Any]:
    """Return the child item rows for any supported material/sales document."""
    if doc.doctype == "Pick List":
        return list(doc.get("locations") or [])
    return list(doc.get("items") or [])


def _resolve_item_barcode(row, item_doc) -> str:
    """Return the best barcode for an item row, falling back to Item Code."""
    row_barcode = (row.get("barcode") or "").strip()
    if row_barcode:
        return row_barcode
    primary = (item_doc.get("custom_primary_barcode") or "").strip()
    if primary:
        return primary
    for b in item_doc.get("barcodes") or []:
        if (b.get("barcode") or "").strip():
            return b.get("barcode").strip()
    return item_doc.item_code


def build_pt_rows(doc) -> list[list[Any]]:
    """Build PT export rows matching the standard 13-column retailer PT format."""
    rows: list[list[Any]] = []
    item_cache: dict[str, Any] = {}

    for row in _get_doc_items(doc):
        item_code = (row.get("item_code") or "").strip()
        if not item_code:
            continue

        if item_code not in item_cache:
            item_cache[item_code] = frappe.get_cached_doc("Item", item_code)
        item_doc = item_cache[item_code]
        meta = extract_item_metadata(item_doc)

        barcode = _resolve_item_barcode(row, item_doc)
        product = (
            (item_doc.get("custom_clothing_product_type") or "").strip()
            or (item_doc.get("item_group") or "").strip()
            or (row.get("item_name") or item_doc.item_name or "").strip()
        )
        brand = (item_doc.get("brand") or row.get("brand") or "").strip()

        colour = (meta.get("colour") or "").strip()
        article_no = (meta.get("article_number") or item_doc.item_code or "").strip()
        style = f"{article_no} {colour}".strip() if colour else article_no

        size = (meta.get("size") or "").strip() or "NA"
        colour_col = colour or "NA"
        lot_no = (row.get("batch_no") or "").strip() or "NA"
        mtr = "--"

        qty = flt(row.get("qty") or row.get("picked_qty") or 0)
        has_header_discount = flt(doc.get("additional_discount_percentage")) > 0 or flt(doc.get("discount_amount")) > 0
        if has_header_discount and row.get("net_rate") is not None:
            rate = flt(row.get("net_rate"), 2)
            net_amt = flt(row.get("net_amount")) if row.get("net_amount") is not None else flt(qty * rate, 2)
        else:
            rate = flt(
                row.get("rate")
                if row.get("rate") is not None
                else (row.get("basic_rate") if row.get("basic_rate") is not None else meta.get("selling_price") or 0)
            )
            net_amt = flt(row.get("amount")) if row.get("amount") is not None else flt(qty * rate, 2)
        mrp = flt(meta.get("mrp") or rate or 0)
        hsn = (row.get("gst_hsn_code") or item_doc.get("gst_hsn_code") or "").strip()

        rows.append([
            barcode,
            product,
            brand,
            style,
            size,
            colour_col,
            lot_no,
            mtr,
            qty,
            rate,
            mrp,
            net_amt,
            hsn,
        ])

    return rows


def generate_pt_xlsx(doc) -> bytes:
    """Render an Excel (.xlsx) PT file with frozen header, auto-filter, and numeric formats."""
    wb = Workbook()
    ws = wb.active
    ws.title = "PT File"

    ws.append(PT_HEADERS)
    bold_font = Font(bold=True)
    for col_idx in range(1, len(PT_HEADERS) + 1):
        ws.cell(row=1, column=col_idx).font = bold_font

    data_rows = build_pt_rows(doc)
    for r in data_rows:
        ws.append(r)

    max_row = max(1, len(data_rows) + 1)
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = f"A1:M{max_row}"

    for r_idx in range(2, max_row + 1):
        ws.cell(row=r_idx, column=9).number_format = "0.000"   # Qty.
        ws.cell(row=r_idx, column=10).number_format = "0.00"   # Rate \ W.S.P.
        ws.cell(row=r_idx, column=11).number_format = "0.00"   # M.R.P.
        ws.cell(row=r_idx, column=12).number_format = "0.00"   # NET. Amt.

    col_widths = [16, 26, 14, 22, 10, 14, 12, 8, 12, 14, 12, 14, 14]
    for idx, width in enumerate(col_widths, start=1):
        col_letter = ws.cell(row=1, column=idx).column_letter
        ws.column_dimensions[col_letter].width = width

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@frappe.whitelist()
def download_pt_file(doctype: str, docname: str):
    """Download the PT Excel file for an authorized material transfer or sales document."""
    if doctype not in ALLOWED_PT_DOCTYPES:
        frappe.throw(_("PT file generation is not supported for {0}.").format(doctype))

    doc = frappe.get_doc(doctype, docname)
    frappe.has_permission(doctype, "read", doc=doc, throw=True)

    if not _get_doc_items(doc):
        frappe.throw(_("Cannot generate PT file because {0} has no items.").format(doc.name))

    content = generate_pt_xlsx(doc)
    safe_name = doc.name.replace("/", "-").replace(" ", "_")
    frappe.response["filename"] = f"PT_{safe_name}.xlsx"
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"
