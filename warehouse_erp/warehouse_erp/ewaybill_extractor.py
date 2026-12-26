"""Automatic e-Way Bill (PDF / JSON / Text) data extraction for Purchase Invoice & Purchase Receipt."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from typing import Any

import frappe
from frappe import _
from frappe.utils import flt


def _parse_indian_date(raw: str | None) -> str:
    val = (raw or "").strip()
    if not val:
        return ""
    date_part = val.split()[0]
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y"):
        try:
            return datetime.strptime(date_part, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def parse_ewaybill_text(text: str) -> dict[str, Any]:
    """Extract structured fields from NIC e-Way Bill PDF/printout text."""
    clean = text or ""

    def _find(pattern: str, flags: int = re.IGNORECASE) -> str:
        m = re.search(pattern, clean, flags)
        return m.group(1).strip() if m else ""

    ewb_raw = _find(r"E-?Way\s*Bill\s*No\.?\s*:?\s*([0-9][0-9\s]{10,16})")
    ewaybill_no = re.sub(r"\s+", "", ewb_raw)[:12]

    ewb_date_raw = _find(r"E-?Way\s*Bill\s*Date\s*:?\s*([0-9]{2}[/-][0-9]{2}[/-][0-9]{2,4})")

    sup_line = _find(r"GSTIN\s*of\s*Supplier\s*:?\s*([^\n\r]+)")
    sup_gstin = ""
    sup_name = ""
    if sup_line:
        m_g = re.search(r"([0-9]{2}[A-Z0-9]{13})", sup_line.replace(" ", "").upper())
        if m_g:
            sup_gstin = m_g.group(1)
        if "," in sup_line:
            sup_name = sup_line.split(",", 1)[1].strip()

    rec_line = _find(r"GSTIN\s*of\s*Recipient\s*:?\s*([^\n\r]+)")
    rec_gstin = ""
    rec_name = ""
    if rec_line:
        m_g = re.search(r"([0-9]{2}[A-Z0-9]{13})", rec_line.replace(" ", "").upper())
        if m_g:
            rec_gstin = m_g.group(1)
        if "," in rec_line:
            rec_name = rec_line.split(",", 1)[1].strip()

    doc_no = _find(r"Document\s*No\.?\s*:?\s*([A-Za-z0-9/_-]+)")
    doc_date_raw = _find(r"Document\s*Date\s*:?\s*([0-9]{2}[/-][0-9]{2}[/-][0-9]{2,4})")
    val_raw = _find(r"Value\s*of\s*Goods\s*:?\s*([0-9,]+(?:\.[0-9]+)?)")
    hsn_code = _find(r"HSN\s*Code\s*:?\s*([0-9]{4,8})")
    place_dispatch = _find(r"Place\s*of\s*Dispatch\s*:?\s*([^\n\r]+)")
    place_delivery = _find(r"Place\s*of\s*Delivery\s*:?\s*([^\n\r]+)")

    # Part-B: Road DL01LT5792 West Delhi ...
    vehicle_no = ""
    mode = ""
    m_partb = re.search(
        r"\b(Road|Rail|Air|Ship)\s+([A-Z]{2}[0-9]{1,2}[A-Z]{0,3}[0-9]{3,4})\b",
        clean,
        re.IGNORECASE,
    )
    if m_partb:
        mode = m_partb.group(1).title()
        vehicle_no = m_partb.group(2).upper()

    return {
        "ewaybill_no": ewaybill_no,
        "ewaybill_date": _parse_indian_date(ewb_date_raw),
        "supplier_gstin": sup_gstin,
        "supplier_name": sup_name,
        "recipient_gstin": rec_gstin,
        "recipient_name": rec_name,
        "document_no": doc_no,
        "document_date": _parse_indian_date(doc_date_raw),
        "total_value": flt(val_raw.replace(",", "")) if val_raw else 0.0,
        "hsn_code": hsn_code,
        "place_of_dispatch": place_dispatch,
        "place_of_delivery": place_delivery,
        "vehicle_no": vehicle_no,
        "mode_of_transport": mode,
        "items": [],
    }


def parse_ewaybill_json(data: dict[str, Any]) -> dict[str, Any]:
    """Extract structured fields from official NIC e-Way Bill JSON."""
    mode_map = {"1": "Road", "2": "Rail", "3": "Air", "4": "Ship"}
    raw_mode = str(data.get("transMode") or "").strip()
    items = []
    for row in data.get("itemList") or []:
        items.append(
            {
                "product_name": row.get("productName") or "",
                "hsn_code": str(row.get("hsnCode") or ""),
                "qty": flt(row.get("quantity") or 0),
                "uom": row.get("qtyUnit") or "",
                "amount": flt(row.get("taxableAmount") or 0),
            }
        )

    return {
        "ewaybill_no": str(data.get("ewbNo") or "").strip(),
        "ewaybill_date": _parse_indian_date(str(data.get("ewayBillDate") or "")),
        "supplier_gstin": str(data.get("fromGstin") or "").strip().upper(),
        "supplier_name": str(data.get("fromTrdName") or "").strip(),
        "recipient_gstin": str(data.get("toGstin") or "").strip().upper(),
        "recipient_name": str(data.get("toTrdName") or "").strip(),
        "document_no": str(data.get("docNo") or "").strip(),
        "document_date": _parse_indian_date(str(data.get("docDate") or "")),
        "total_value": flt(data.get("totInvValue") or data.get("totalValue") or 0),
        "hsn_code": str(data.get("hsnCode") or (items[0]["hsn_code"] if items else "")),
        "place_of_dispatch": str(data.get("fromPlace") or "").strip(),
        "place_of_delivery": str(data.get("toPlace") or "").strip(),
        "vehicle_no": str(data.get("vehicleNo") or "").strip().upper(),
        "mode_of_transport": mode_map.get(raw_mode, raw_mode),
        "items": items,
    }


MAX_EWAYBILL_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_EWAYBILL_TEXT_LEN = 500_000
MAX_PDF_PAGES = 20
ALLOWED_EXTENSIONS = {".pdf", ".json", ".txt"}


def _read_file_text_or_json(file_url: str) -> tuple[str, dict[str, Any] | None]:
    clean_url = (file_url or "").strip()
    if not (clean_url.startswith("/files/") or clean_url.startswith("/private/files/")):
        frappe.throw(_("Invalid e-Way Bill file path."))

    file_doc = frappe.get_doc("File", {"file_url": clean_url})
    file_doc.check_permission("read")

    full_path = os.path.realpath(file_doc.get_full_path())
    site_root = os.path.realpath(frappe.get_site_path())
    if not full_path.startswith(site_root + os.sep) or not os.path.isfile(full_path):
        frappe.throw(_("Uploaded e-Way Bill file not found on disk."))

    if os.path.getsize(full_path) > MAX_EWAYBILL_BYTES:
        frappe.throw(_("Uploaded e-Way Bill file exceeds 10 MB limit."))

    ext = os.path.splitext(full_path)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        frappe.throw(_("Only PDF, JSON, or TXT e-Way Bill files are allowed."))

    if ext == ".json":
        with open(full_path, encoding="utf-8") as fh:
            try:
                obj = json.load(fh)
            except json.JSONDecodeError:
                frappe.throw(_("Invalid e-Way Bill JSON file."))
        if not isinstance(obj, dict):
            frappe.throw(_("e-Way Bill JSON must be a JSON object."))
        return "", obj

    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(full_path)
        if len(reader.pages) > MAX_PDF_PAGES:
            frappe.throw(_("e-Way Bill PDF exceeds maximum allowed pages ({0}).").format(MAX_PDF_PAGES))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
        return text[:MAX_EWAYBILL_TEXT_LEN], None

    with open(full_path, encoding="utf-8", errors="ignore") as fh:
        return fh.read(MAX_EWAYBILL_TEXT_LEN), None


@frappe.whitelist(methods=["POST"])
def extract_ewaybill_data(file_url: str | None = None, raw_text: str | None = None) -> dict[str, Any]:
    """Extract e-Way Bill details from uploaded PDF/JSON or pasted text and match Supplier."""
    if not (
        frappe.has_permission("Purchase Invoice", "read")
        or frappe.has_permission("Purchase Receipt", "read")
    ):
        frappe.throw(_("Insufficient permissions to import e-Way Bill data."), frappe.PermissionError)

    if not file_url and not raw_text:
        frappe.throw(_("Upload an e-Way Bill PDF/JSON or paste e-Way Bill text."))

    if file_url:
        text, json_obj = _read_file_text_or_json(file_url)
        parsed = parse_ewaybill_json(json_obj) if json_obj is not None else parse_ewaybill_text(text)
    else:
        stripped = (raw_text or "").strip()
        if len(stripped) > MAX_EWAYBILL_TEXT_LEN:
            frappe.throw(_("Pasted e-Way Bill text exceeds maximum allowed length."))
        if stripped.startswith("{"):
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError:
                frappe.throw(_("Invalid e-Way Bill JSON."))
            if not isinstance(obj, dict):
                frappe.throw(_("e-Way Bill JSON must be a JSON object."))
            parsed = parse_ewaybill_json(obj)
        else:
            parsed = parse_ewaybill_text(stripped)

    matched_supplier = None
    if frappe.has_permission("Supplier", "read"):
        if parsed.get("supplier_gstin"):
            matched_supplier = frappe.db.get_value(
                "Supplier", {"gstin": parsed["supplier_gstin"]}, "name"
            )
        if not matched_supplier and parsed.get("supplier_name"):
            matched_supplier = frappe.db.get_value(
                "Supplier", {"supplier_name": ["like", f"%{parsed['supplier_name'][:30]}%"]}, "name"
            )

    parsed["matched_supplier"] = matched_supplier
    return parsed
