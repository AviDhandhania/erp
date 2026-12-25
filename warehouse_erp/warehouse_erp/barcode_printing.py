"""High-resolution 45x60mm barcode label & clothing hang-tag printing (HTML & PDF)."""

from __future__ import annotations

from datetime import datetime
import io
import json
import re
from typing import Any

import barcode as python_barcode
from barcode.writer import SVGWriter
import frappe
from frappe import _
from frappe.utils import cint, escape_html, flt, getdate, now_datetime

from warehouse_erp.barcode_generator import log_barcode_audit
from warehouse_erp.barcode_numbering import extract_item_metadata


def generate_barcode_svg(value: str, symbology: str = "Code 128") -> str:
    """Render a crisp vector SVG barcode without embedded text (text rendered cleanly in HTML)."""
    clean = str(value or "").strip()
    if not clean:
        return ""

    sym_key = "ean13" if symbology in ("EAN-13", "EAN") and clean.isdigit() and len(clean) == 13 else "code128"
    cls = python_barcode.get_barcode_class(sym_key)
    buf = io.BytesIO()
    writer = SVGWriter()
    code_obj = cls(clean[:12] if sym_key == "ean13" else clean, writer=writer)
    code_obj.write(
        buf,
        options={
            "write_text": False,
            "module_width": 0.28,
            "module_height": 11.5,
            "quiet_zone": 2.0,
            "background": "white",
            "foreground": "black",
        },
    )
    svg = buf.getvalue().decode("utf-8")
    # Strip XML declaration so SVG embeds cleanly inside HTML5
    svg = re.sub(r"<\?xml[^>]*\?>", "", svg).strip()
    svg = re.sub(r"<!DOCTYPE[^>]*>", "", svg).strip()
    # Convert mm attributes to unitless viewBox coordinates so CSS width/height scales cleanly without clipping
    w_m = re.search(r'width="([0-9.]+)mm"', svg)
    h_m = re.search(r'height="([0-9.]+)mm"', svg)
    if w_m and h_m:
        w_val, h_val = w_m.group(1), h_m.group(1)
        svg = re.sub(r'\s+width="[^"]+"', "", svg, count=1)
        svg = re.sub(r'\s+height="[^"]+"', "", svg, count=1)
        svg = re.sub(r'([xy]|width|height)="([0-9.]+)mm"', r'\1="\2"', svg)
        svg = svg.replace(
            "<svg ",
            f'<svg viewBox="0 0 {w_val} {h_val}" preserveAspectRatio="none" shape-rendering="crispEdges" ',
            1,
        )
    else:
        svg = svg.replace("<svg ", '<svg shape-rendering="crispEdges" ', 1)
    return svg


def _resolve_template(layout_type: str, template_name: str | None = None, brand: str | None = None, item_group: str | None = None) -> dict[str, Any]:
    settings = frappe.get_single("Barcode Settings")

    tpl_doc = None
    if template_name and frappe.db.exists("Barcode Label Template", template_name):
        tpl_doc = frappe.get_doc("Barcode Label Template", template_name)
    elif brand:
        match = frappe.db.get_value(
            "Barcode Label Template",
            {"layout_type": layout_type, "brand": brand},
            "name",
        )
        if match:
            tpl_doc = frappe.get_doc("Barcode Label Template", match)
    if not tpl_doc and item_group:
        match = frappe.db.get_value(
            "Barcode Label Template",
            {"layout_type": layout_type, "item_group": item_group},
            "name",
        )
        if match:
            tpl_doc = frappe.get_doc("Barcode Label Template", match)
    if not tpl_doc:
        default_name = (
            settings.default_hang_tag_template
            if layout_type == "Clothing Hang Tag"
            else settings.default_label_template
        )
        if default_name and frappe.db.exists("Barcode Label Template", default_name):
            tpl_doc = frappe.get_doc("Barcode Label Template", default_name)

    if tpl_doc:
        return tpl_doc.as_dict()

    is_tag = layout_type == "Clothing Hang Tag"
    return {
        "layout_type": layout_type,
        "width_mm": flt(settings.hang_tag_width_mm if is_tag else settings.label_width_mm) or 45.0,
        "height_mm": flt(settings.hang_tag_height_mm if is_tag else settings.label_height_mm) or 60.0,
        "margin_mm": flt(settings.label_margin_mm) or 2.0,
        "font_scale": 1.0,
        "show_brand": 1,
        "show_article_number": 1,
        "show_size": 1,
        "show_colour": 1,
        "show_mrp": 1,
        "show_packed_on": 1 if is_tag else 0,
        "show_quantity": 1 if is_tag else 0,
        "show_marketed_by": 1 if is_tag else 0,
        "show_barcode_number": 1,
        "custom_footer_text": "",
    }


def _format_packed_on_month_year(value: str | None) -> str:
    """Format a user-supplied packing date strictly as Month Year (e.g. 'Dec 2026')."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    for fmt in ("%Y-%m-%d", "%Y-%m", "%m/%Y", "%m-%Y", "%d-%m-%Y", "%d/%m/%Y", "%b %Y", "%B %Y"):
        try:
            return datetime.strptime(raw, fmt).strftime("%b %Y")
        except ValueError:
            continue
    try:
        return getdate(raw).strftime("%b %Y")
    except Exception:
        return raw


def _get_label_payload(
    item_code: str | None = None,
    barcode: str | None = None,
    packed_on: str | None = None,
) -> dict[str, Any]:
    if barcode and not item_code:
        item_code = frappe.db.get_value("Barcode Registry", barcode, "item_code") or frappe.db.get_value(
            "Item Barcode", {"barcode": barcode}, "parent"
        )
    if not item_code or not frappe.db.exists("Item", item_code):
        frappe.throw(_("Product not found for label printing."))

    item_doc = frappe.get_doc("Item", item_code)
    meta = extract_item_metadata(item_doc)

    resolved_barcode = (
        barcode
        or item_doc.get("custom_primary_barcode")
        or (item_doc.barcodes[0].barcode if item_doc.get("barcodes") else "")
    )
    if not resolved_barcode:
        frappe.throw(_("Item '{0}' does not have a barcode yet. Generate a barcode first.").format(item_code))

    symbology = (
        item_doc.get("custom_barcode_symbology")
        or (item_doc.barcodes[0].barcode_type if item_doc.get("barcodes") else "Code 128")
        or "Code 128"
    )
    reg = (
        frappe.db.get_value(
            "Barcode Registry",
            resolved_barcode,
            ["mrp", "selling_price", "print_count"],
            as_dict=True,
        )
        or {}
    )
    mrp = flt(meta["mrp"] or reg.get("mrp") or 0)

    return {
        "item_code": item_doc.item_code,
        "item_name": item_doc.item_name,
        "brand": item_doc.brand or "",
        "item_group": item_doc.item_group or "",
        "article_number": (item_doc.get("custom_article_number") or meta["article_number"] or "").strip(),
        "size": meta["size"] or "-",
        "colour": meta["colour"] or "-",
        "mrp": mrp,
        "packed_on_date": _format_packed_on_month_year(packed_on),
        "barcode": resolved_barcode,
        "barcode_type": symbology,
        "svg": generate_barcode_svg(resolved_barcode, symbology),
        "prior_print_count": cint(reg.get("print_count") or 0),
    }


def _record_print_audit(payload: dict[str, Any], qty: int, ref_doctype: str = "", ref_name: str = "") -> None:
    bcode = payload["barcode"]
    is_reprint = payload["prior_print_count"] > 0
    if frappe.db.exists("Barcode Registry", bcode):
        frappe.db.set_value(
            "Barcode Registry",
            bcode,
            {
                "print_count": payload["prior_print_count"] + qty,
                "last_printed_on": now_datetime(),
            },
            update_modified=False,
        )
    log_barcode_audit(
        event_type="Reprinted" if is_reprint else "Printed",
        barcode=bcode,
        item_code=payload["item_code"],
        reference_doctype=ref_doctype,
        reference_name=ref_name,
        quantity=qty,
        details=f"Printed {qty} label(s)",
    )


def build_labels_html(
    items: list[dict[str, Any]],
    layout_type: str = "Inventory Label",
    template_name: str | None = None,
    ref_doctype: str = "",
    ref_name: str = "",
    record_audit: bool = True,
    packed_on: str | None = None,
) -> str:
    """Build exact-dimension HTML document for 45x60mm Inventory Labels or Clothing Hang Tags."""
    settings = frappe.get_single("Barcode Settings")
    if not items:
        frappe.throw(_("No items provided for label printing."))

    first_payload = _get_label_payload(
        item_code=items[0].get("item_code"),
        barcode=items[0].get("barcode"),
    )
    tpl = _resolve_template(
        layout_type,
        template_name=template_name,
        brand=first_payload.get("brand"),
        item_group=first_payload.get("item_group"),
    )

    width_mm = flt(tpl.get("width_mm") or 45)
    height_mm = flt(tpl.get("height_mm") or 60)
    margin_mm = flt(tpl.get("margin_mm") or 2.0)
    scale = flt(tpl.get("font_scale") or 1.0)
    labels_per_row = max(1, min(2, cint(tpl.get("labels_per_row") or 1)))
    h_gap_mm = flt(tpl.get("horizontal_gap_mm") if tpl.get("horizontal_gap_mm") is not None else 2.0)
    page_width_mm = width_mm if labels_per_row == 1 else (width_mm * 2.0 + h_gap_mm)
    qty_text = escape_html(settings.default_packed_quantity_text or "1 PCS")
    marketed_by = escape_html(settings.marketed_by_company or "")
    marketed_addr = escape_html(settings.marketed_by_address or "").replace("\n", "<br>")
    marketed_contact = escape_html(settings.marketed_by_contact or "").replace("\n", "<br>")

    cards_html = []
    for entry in items:
        qty = max(1, min(500, cint(entry.get("qty") or settings.default_print_quantity or 1)))
        payload = _get_label_payload(
            item_code=entry.get("item_code"),
            barcode=entry.get("barcode"),
            packed_on=entry.get("packed_on") or packed_on,
        )
        if record_audit:
            _record_print_audit(payload, qty, ref_doctype=ref_doctype, ref_name=ref_name)

        brand_html = (
            f'<div class="lbl-brand">{escape_html(payload["brand"] or payload["item_name"])}</div>'
            if cint(tpl.get("show_brand"))
            else ""
        )

        spec_rows = []
        if cint(tpl.get("show_article_number")):
            spec_rows.append(f'<tr><td class="k">Article No:</td><td class="v">{escape_html(payload["article_number"])}</td></tr>')
        if cint(tpl.get("show_size")):
            spec_rows.append(f'<tr><td class="k">SIZE:-</td><td class="v">{escape_html(payload["size"])}</td></tr>')
        if cint(tpl.get("show_colour")):
            spec_rows.append(f'<tr><td class="k">COLOUR:</td><td class="v">{escape_html(payload["colour"])}</td></tr>')
        if cint(tpl.get("show_mrp")) and payload["mrp"] > 0:
            spec_rows.append(f'<tr><td class="k">MRP:-</td><td class="v">{payload["mrp"]:.2f}</td></tr>')
        if cint(tpl.get("show_quantity")):
            spec_rows.append(f'<tr><td class="k">QTY:-</td><td class="v">{qty_text}</td></tr>')
        if payload["packed_on_date"]:
            spec_rows.append(f'<tr><td class="k">PACKED ON:</td><td class="v">{escape_html(payload["packed_on_date"])}</td></tr>')

        specs_html = f'<table class="lbl-specs">{"".join(spec_rows)}</table>' if spec_rows else ""

        barcode_num_html = (
            f'<div class="lbl-bnum">{escape_html(payload["barcode"])}</div>'
            if cint(tpl.get("show_barcode_number"))
            else ""
        )
        marketed_html = ""
        if cint(tpl.get("show_marketed_by")) and (marketed_by or marketed_addr or marketed_contact):
            marketed_html = f"""
            <div class="lbl-footer">
                <div class="mkt-label">Marketed By</div>
                {f'<div>{marketed_by}</div>' if marketed_by else ''}
                {f'<div>{marketed_addr}</div>' if marketed_addr else ''}
                {f'<div>{marketed_contact}</div>' if marketed_contact else ''}
            </div>
            """
        elif tpl.get("custom_footer_text"):
            marketed_html = f'<div class="lbl-footer">{escape_html(tpl["custom_footer_text"])}</div>'

        card_cls = "label-page" if labels_per_row == 1 else "label-cell"
        card = f"""
        <div class="{card_cls}">
            <div class="label-inner">
                {brand_html}
                {specs_html}
                <div class="lbl-barcode-wrap">
                    <div class="lbl-svg">{payload["svg"]}</div>
                    {barcode_num_html}
                </div>
                {marketed_html}
            </div>
        </div>
        """
        for _ in range(qty):
            cards_html.append(card)

    if labels_per_row == 2:
        rows_html = []
        for idx in range(0, len(cards_html), 2):
            left = cards_html[idx]
            right = cards_html[idx + 1] if idx + 1 < len(cards_html) else '<div class="label-cell"></div>'
            rows_html.append(f'<div class="label-row">{left}{right}</div>')
        body_html = "".join(rows_html)
    else:
        body_html = "".join(cards_html)

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Barcode Labels ({escape_html(layout_type)})</title>
<style>
@page {{
    size: {page_width_mm}mm {height_mm}mm;
    margin: 0mm;
}}
* {{
    box-sizing: border-box;
    margin: 0;
    padding: 0;
}}
html, body {{
    font-family: Arial, Helvetica, sans-serif;
    font-weight: 400;
    color: #000000;
    background: #ffffff;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
}}
.label-row {{
    width: {page_width_mm}mm;
    height: {height_mm}mm;
    display: flex;
    flex-direction: row;
    gap: {h_gap_mm}mm;
    background: #ffffff;
    page-break-after: always;
    break-after: page;
    page-break-inside: avoid;
    break-inside: avoid;
    overflow: hidden;
}}
.label-row:last-child {{
    page-break-after: auto;
    break-after: auto;
}}
.label-page, .label-cell {{
    width: {width_mm}mm;
    height: {height_mm}mm;
    padding: {margin_mm}mm {margin_mm + 0.5}mm;
    background: #ffffff;
    overflow: hidden;
    display: flex;
    flex-direction: column;
    flex-shrink: 0;
}}
.label-page {{
    page-break-after: always;
    break-after: page;
    page-break-inside: avoid;
    break-inside: avoid;
}}
.label-page:last-child {{
    page-break-after: auto;
    break-after: auto;
}}
.label-inner {{
    width: 100%;
    height: 100%;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
}}
.lbl-brand {{
    flex-shrink: 0;
    font-size: {11.5 * scale:.1f}pt;
    font-weight: 400;
    text-transform: uppercase;
    text-align: center;
    letter-spacing: 0.4px;
    line-height: 1.15;
    margin-bottom: 1.2mm;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}}
.lbl-specs {{
    flex-shrink: 0;
    width: 100%;
    border-collapse: collapse;
}}
.lbl-specs td {{
    font-size: {7.8 * scale:.1f}pt;
    font-weight: 400;
    line-height: 1.28;
    padding: 0.2mm 0;
    vertical-align: top;
}}
.lbl-specs td.k {{
    width: 44%;
    text-align: left;
    white-space: nowrap;
}}
.lbl-specs td.v {{
    width: 56%;
    text-align: left;
    word-break: break-word;
}}
.lbl-barcode-wrap {{
    flex-shrink: 0;
    margin-top: 1.2mm;
    margin-bottom: 1mm;
    text-align: center;
    padding: 0 2mm;
}}
.lbl-svg svg {{
    width: 100%;
    height: 10mm;
    display: block;
}}
.lbl-bnum {{
    font-family: Arial, Helvetica, sans-serif;
    font-size: {7.4 * scale:.1f}pt;
    font-weight: 400;
    letter-spacing: 0.5px;
    margin-top: 0.4mm;
    text-align: center;
}}
.lbl-footer {{
    flex-shrink: 0;
    font-size: {5.3 * scale:.1f}pt;
    font-weight: 400;
    line-height: 1.18;
    text-align: left;
}}
@media screen {{
    body {{
        background: #f3f4f6;
        padding: 16px;
        display: flex;
        flex-wrap: wrap;
        gap: 16px;
        justify-content: center;
    }}
    .label-page, .label-row {{
        border-radius: 2mm;
        box-shadow: 0 2px 8px rgba(0, 0, 0, 0.14);
    }}
}}
@media print {{
    html, body {{
        width: {page_width_mm}mm !important;
        height: auto !important;
        margin: 0 !important;
        padding: 0 !important;
        background: #ffffff !important;
        display: block !important;
    }}
    .label-page, .label-row {{
        width: {page_width_mm}mm !important;
        height: {max(height_mm - 0.5, 10):.1f}mm !important;
        margin: 0 !important;
        border-radius: 0 !important;
        box-shadow: none !important;
        page-break-inside: avoid;
        break-inside: avoid;
    }}
}}
</style>
</head>
<body>
{body_html}
<script>
(function() {{
    document.querySelectorAll('.label-page, .label-cell').forEach(function(page) {{
        var inner = page.querySelector('.label-inner');
        if (!inner) return;
        var maxH = page.clientHeight - parseFloat(getComputedStyle(page).paddingTop) - parseFloat(getComputedStyle(page).paddingBottom);
        if (inner.scrollHeight > maxH && maxH > 0) {{
            var ratio = maxH / inner.scrollHeight;
            inner.style.transformOrigin = 'top left';
            inner.style.transform = 'scale(' + ratio.toFixed(4) + ')';
            inner.style.width = (100 / ratio).toFixed(2) + '%';
        }}
    }});
}})();
</script>
</body>
</html>"""


@frappe.whitelist()
def render_labels_html(
    items: str | list[dict[str, Any]] | None = None,
    item_code: str | None = None,
    barcode: str | None = None,
    qty: int = 1,
    purchase_receipt: str | None = None,
    layout_type: str = "Inventory Label",
    template_name: str | None = None,
    auto_print: int = 0,
    packed_on: str | None = None,
) -> None:
    """Render printable 45x60mm HTML labels or clothing hang tags."""
    frappe.has_permission("Item", "read", throw=True)
    parsed_items: list[dict[str, Any]] = []
    ref_doctype = ""
    ref_name = ""

    if purchase_receipt:
        from warehouse_erp.barcode_purchasing import get_purchase_receipt_barcodes

        ref_doctype = "Purchase Receipt"
        ref_name = purchase_receipt
        parsed_items = get_purchase_receipt_barcodes(purchase_receipt)
    elif items:
        parsed_items = json.loads(items) if isinstance(items, str) else items
    elif item_code or barcode:
        parsed_items = [{"item_code": item_code, "barcode": barcode, "qty": cint(qty or 1)}]

    html = build_labels_html(
        parsed_items,
        layout_type=layout_type,
        template_name=template_name,
        ref_doctype=ref_doctype,
        ref_name=ref_name,
        record_audit=True,
        packed_on=packed_on,
    )
    if cint(auto_print):
        html = html.replace("</body>", "<script>window.onload=function(){window.print();};</script></body>")

    frappe.local.response.type = "download"
    frappe.local.response.filename = "barcode_labels.html"
    frappe.local.response.filecontent = html
    frappe.local.response.content_type = "text/html"
    frappe.local.response.display_content_as = "inline"


@frappe.whitelist()
def download_labels_pdf(
    items: str | list[dict[str, Any]] | None = None,
    item_code: str | None = None,
    barcode: str | None = None,
    qty: int = 1,
    purchase_receipt: str | None = None,
    layout_type: str = "Inventory Label",
    template_name: str | None = None,
    packed_on: str | None = None,
) -> None:
    """Generate and download exact-dimension PDF labels using WeasyPrint."""
    frappe.has_permission("Item", "read", throw=True)
    import weasyprint

    parsed_items: list[dict[str, Any]] = []
    ref_doctype = ""
    ref_name = ""

    if purchase_receipt:
        from warehouse_erp.barcode_purchasing import get_purchase_receipt_barcodes

        ref_doctype = "Purchase Receipt"
        ref_name = purchase_receipt
        parsed_items = get_purchase_receipt_barcodes(purchase_receipt)
    elif items:
        parsed_items = json.loads(items) if isinstance(items, str) else items
    elif item_code or barcode:
        parsed_items = [{"item_code": item_code, "barcode": barcode, "qty": cint(qty or 1)}]

    html = build_labels_html(
        parsed_items,
        layout_type=layout_type,
        template_name=template_name,
        ref_doctype=ref_doctype,
        ref_name=ref_name,
        record_audit=True,
        packed_on=packed_on,
    )
    pdf_bytes = weasyprint.HTML(string=html).write_pdf()
    frappe.local.response.filename = f"{layout_type.lower().replace(' ', '_')}_labels.pdf"
    frappe.local.response.filecontent = pdf_bytes
    frappe.local.response.type = "pdf"
