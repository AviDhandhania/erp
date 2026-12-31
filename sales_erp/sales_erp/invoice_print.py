"""Print format data helpers for Sales Invoice (Clothing GST Tax Invoice)."""

from __future__ import annotations

import base64
import io
import json
import os
import re
from collections import defaultdict
from typing import Any

import frappe
from frappe.utils import flt, format_datetime, formatdate, money_in_words


def _clean_str(val: Any) -> str:
	return str(val or "").strip()


_ONES = (
	"", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
	"Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
	"Seventeen", "Eighteen", "Nineteen",
)
_TENS = ("", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety")


def _two_digits_words(n: int) -> str:
	if n < 20:
		return _ONES[n]
	return f"{_TENS[n // 10]} {_ONES[n % 10]}".strip()


def _int_to_words_indian(n: int) -> str:
	if n == 0:
		return "Zero"
	parts = []
	crore, n = divmod(n, 10_000_000)
	if crore:
		parts.append(f"{_int_to_words_indian(crore)} Crore")
	lakh, n = divmod(n, 100_000)
	if lakh:
		parts.append(f"{_two_digits_words(lakh)} Lakh")
	thousand, n = divmod(n, 1_000)
	if thousand:
		parts.append(f"{_two_digits_words(thousand)} Thousand")
	hundred, n = divmod(n, 100)
	if hundred:
		parts.append(f"{_ONES[hundred]} Hundred")
	if n:
		parts.append(_two_digits_words(n))
	return " ".join(parts)


def _format_money_in_words(amount: float, currency: str = "INR") -> str:
	"""Format Indian currency in words: no commas, no 'and' within rupees, '& Paise' before paise."""
	amt = abs(flt(amount, 2))
	if currency and currency.upper() != "INR":
		raw = _clean_str(money_in_words(amt, currency)).replace(",", "")
		return re.sub(r"\bAnd\b", "&", raw, flags=re.IGNORECASE)
	total_paise = int(round(amt * 100))
	rupees, paise = divmod(total_paise, 100)
	rupees_words = _int_to_words_indian(rupees)
	if paise:
		paise_words = _two_digits_words(paise)
		return f"Rupees {rupees_words} & Paise {paise_words} Only."
	return f"Rupees {rupees_words} Only."


def _extract_cin(company_doc: dict[str, Any]) -> str:
	cin = _clean_str(company_doc.get("custom_cin")) or _clean_str(company_doc.get("cin"))
	if cin:
		return cin
	reg = _clean_str(company_doc.get("registration_details"))
	m = re.search(r"\b([LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6})\b", reg)
	return m.group(1) if m else ""


def _format_party_address(addr: dict[str, Any]) -> tuple[str, str]:
	"""Return (multi-line street+city+state+code string, 'CITY, STATE' string)."""
	if not addr:
		return "", ""
	lines = []
	for k in ("address_line1", "address_line2"):
		v = _clean_str(addr.get(k))
		if v:
			lines.append(v.upper())

	city = _clean_str(addr.get("city")).upper()
	pincode = _clean_str(addr.get("pincode"))
	state = _clean_str(addr.get("gst_state") or addr.get("state")).upper()
	state_code = _clean_str(addr.get("gst_state_number"))

	city_pin = f"{city} - {pincode}" if (city and pincode) else (city or pincode)
	last_parts = [p for p in (city_pin, state) if p]
	last_line = ", ".join(last_parts)
	if state_code:
		last_line = f"{last_line} [STATE CODE : {state_code}]" if last_line else f"[STATE CODE : {state_code}]"
	if last_line:
		lines.append(last_line)

	city_state = ", ".join(p for p in (city, state) if p)
	return "\n".join(lines), city_state


def _format_company_address_single_line(addr: dict[str, Any]) -> str:
	if not addr:
		return ""
	parts = [
		_clean_str(addr.get("address_line1")).strip(" ,"),
		_clean_str(addr.get("address_line2")).strip(" ,"),
		_clean_str(addr.get("city")).strip(" ,"),
	]
	city_state_pin = ", ".join(p for p in parts if p)
	state = _clean_str(addr.get("gst_state") or addr.get("state")).strip(" ,")
	pin = _clean_str(addr.get("pincode")).strip(" ,")
	tail = f"{state} - {pin}" if (state and pin) else (state or pin)
	joined = ", ".join(p for p in (city_state_pin, tail) if p)
	return re.sub(r"\s*,\s*,+", ", ", joined)


def _resolve_logo_data_uri(logo_path: str) -> str:
	"""Convert local /files/ or /private/files/ logo path to a data URI so PDF renderers always load it."""
	if not logo_path:
		return ""
	if logo_path.startswith(("data:", "http://", "https://")):
		return logo_path
	if logo_path.startswith("/files/"):
		site_file = frappe.get_site_path("public", logo_path.lstrip("/"))
	else:
		site_file = frappe.get_site_path(logo_path.lstrip("/"))
	if not os.path.isfile(site_file):
		return logo_path
	ext = site_file.rsplit(".", 1)[-1].lower()
	mime = {
		"png": "image/png",
		"jpg": "image/jpeg",
		"jpeg": "image/jpeg",
		"webp": "image/webp",
		"svg": "image/svg+xml",
	}.get(ext, "image/png")
	with open(site_file, "rb") as f:
		b64 = base64.b64encode(f.read()).decode("ascii")
	return f"data:{mime};base64,{b64}"


def _get_company_info(doc) -> dict[str, str]:
	company_name = _clean_str(doc.get("company"))
	co_meta = frappe.get_meta("Company")
	fields = ["company_name", "gstin", "company_logo", "phone_no", "email", "registration_details"]
	for f in ("cin", "custom_cin", "custom_authorised_signature"):
		if co_meta.has_field(f):
			fields.append(f)
	co = frappe.db.get_value("Company", company_name, fields, as_dict=True) or {}

	addr_name = _clean_str(doc.get("company_address"))
	if not addr_name:
		addr_name = frappe.db.get_value(
			"Dynamic Link",
			{"link_doctype": "Company", "link_name": company_name, "parenttype": "Address"},
			"parent",
		) or ""

	addr = {}
	if addr_name:
		addr = frappe.db.get_value(
			"Address",
			addr_name,
			["address_line1", "address_line2", "city", "state", "gst_state", "pincode", "gstin", "phone", "email_id"],
			as_dict=True,
		) or {}

	logo = _clean_str(co.get("company_logo"))
	if not logo and doc.get("letter_head"):
		logo = _clean_str(frappe.db.get_value("Letter Head", doc.get("letter_head"), "image"))
	logo = _resolve_logo_data_uri(logo)
	auth_signature = _resolve_logo_data_uri(_clean_str(co.get("custom_authorised_signature")))

	city = _clean_str(addr.get("city")).upper() or "GURUGRAM"

	return {
		"company_name": _clean_str(co.get("company_name")) or company_name,
		"gstin": _clean_str(doc.get("company_gstin")) or _clean_str(co.get("gstin")) or _clean_str(addr.get("gstin")),
		"cin": _extract_cin(co),
		"logo": logo,
		"auth_signature": auth_signature,
		"regd_address": _format_company_address_single_line(addr),
		"email": _clean_str(co.get("email")) or _clean_str(addr.get("email_id")),
		"phone": _clean_str(co.get("phone_no")) or _clean_str(addr.get("phone")),
		"jurisdiction": city,
	}


def _get_party_block(doc, address_name: str, gstin_fallback: str = "") -> dict[str, str]:
	addr = {}
	if address_name:
		addr = frappe.db.get_value(
			"Address",
			address_name,
			[
				"address_title",
				"address_line1",
				"address_line2",
				"city",
				"state",
				"pincode",
				"phone",
				"email_id",
				"gstin",
				"gst_state",
				"gst_state_number",
			],
			as_dict=True,
		) or {}

	formatted_addr, city_state = _format_party_address(addr)
	gstin = _clean_str(gstin_fallback) or _clean_str(addr.get("gstin"))
	contact = _clean_str(doc.get("contact_display"))
	phone = _clean_str(addr.get("phone")) or _clean_str(doc.get("contact_mobile")) or _clean_str(doc.get("contact_phone"))

	if (not contact or not phone) and doc.get("customer"):
		contact_name = _clean_str(doc.get("contact_person"))
		if not contact_name:
			linked_contacts = frappe.get_all(
				"Dynamic Link",
				filters={"parenttype": "Contact", "link_doctype": "Customer", "link_name": doc.get("customer")},
				pluck="parent",
			)
			if linked_contacts:
				c_rows = frappe.get_all(
					"Contact",
					filters={"name": ["in", linked_contacts]},
					fields=["name", "full_name", "first_name", "last_name", "mobile_no", "phone", "is_primary_contact"],
					order_by="is_primary_contact desc, creation asc",
					limit=1,
				)
				if c_rows:
					c_doc = c_rows[0]
					contact = contact or _clean_str(c_doc.get("full_name")) or " ".join(
						p for p in (_clean_str(c_doc.get("first_name")), _clean_str(c_doc.get("last_name"))) if p
					)
					phone = phone or _clean_str(c_doc.get("mobile_no")) or _clean_str(c_doc.get("phone"))
		elif contact_name:
			c_doc = frappe.db.get_value(
				"Contact",
				contact_name,
				["full_name", "first_name", "last_name", "mobile_no", "phone"],
				as_dict=True,
			) or {}
			contact = contact or _clean_str(c_doc.get("full_name")) or " ".join(
				p for p in (_clean_str(c_doc.get("first_name")), _clean_str(c_doc.get("last_name"))) if p
			)
			phone = phone or _clean_str(c_doc.get("mobile_no")) or _clean_str(c_doc.get("phone"))

	cin = ""
	if doc.get("customer") and frappe.get_meta("Customer").has_field("custom_cin"):
		cin = _clean_str(frappe.db.get_value("Customer", doc.get("customer"), "custom_cin"))

	return {
		"name": (_clean_str(doc.get("customer_name")) or _clean_str(doc.get("customer"))).upper(),
		"address": formatted_addr,
		"city_state": city_state,
		"contact": contact.upper(),
		"phone": phone,
		"gstin": gstin,
		"cin": cin,
	}


def _get_einvoice_info(doc) -> dict[str, Any]:
	"""Auto-fetch e-Invoice fields when enabled/generated; gracefully return disabled when off."""
	irn = _clean_str(doc.get("irn"))
	log = None
	if frappe.db.exists("DocType", "e-Invoice Log"):
		filters = {"reference_doctype": "Sales Invoice", "reference_name": doc.get("name"), "is_cancelled": 0}
		if doc.get("name"):
			log = frappe.db.get_value(
				"e-Invoice Log",
				filters,
				["irn", "acknowledgement_number", "acknowledged_on", "signed_qr_code"],
				as_dict=True,
			)

	if not irn and log:
		irn = _clean_str(log.get("irn"))

	if not irn:
		return {"enabled": False, "irn": "", "ack_no": "", "ack_date": "", "qr_data_uri": ""}

	ack_no = _clean_str(log.get("acknowledgement_number")) if log else ""
	ack_date = format_datetime(log.get("acknowledged_on"), "dd/MM/yyyy HH:mm:ss") if (log and log.get("acknowledged_on")) else ""
	qr_raw = _clean_str(log.get("signed_qr_code")) if log else irn

	qr_data_uri = ""
	if qr_raw:
		try:
			import pyqrcode

			buf = io.BytesIO()
			pyqrcode.create(qr_raw).svg(buf, scale=2.2, quiet_zone=1)
			b64 = base64.b64encode(buf.getvalue()).decode("ascii")
			qr_data_uri = f"data:image/svg+xml;base64,{b64}"
		except Exception:
			qr_data_uri = ""

	return {
		"enabled": True,
		"irn": irn,
		"ack_no": ack_no,
		"ack_date": ack_date,
		"qr_data_uri": qr_data_uri,
	}


def _get_bank_branch_address(bank_account_name: str, bank_name: str) -> str:
	for dt, dn in (("Bank Account", bank_account_name), ("Bank", bank_name)):
		if not dn:
			continue
		addr_name = frappe.db.get_value(
			"Dynamic Link",
			{"link_doctype": dt, "link_name": dn, "parenttype": "Address"},
			"parent",
		)
		if addr_name:
			addr = frappe.db.get_value(
				"Address",
				addr_name,
				["address_line1", "address_line2", "city", "state", "gst_state", "pincode"],
				as_dict=True,
			) or {}
			formatted = _format_company_address_single_line(addr)
			if formatted:
				return formatted
	return ""


def _get_company_banks(company_name: str) -> list[dict[str, str]]:
	if not company_name or not frappe.db.exists("DocType", "Bank Account"):
		return []
	ba_meta = frappe.get_meta("Bank Account")
	fields = ["name", "bank", "account_name", "bank_account_no", "branch_code", "iban"]
	if ba_meta.has_field("custom_ifsc_code"):
		fields.append("custom_ifsc_code")
	rows = frappe.get_all(
		"Bank Account",
		filters={"company": company_name, "is_company_account": 1, "disabled": 0},
		fields=fields,
		order_by="is_default desc, creation asc",
		limit=4,
	)
	out = []
	for idx, r in enumerate(rows, start=1):
		bank_name = _clean_str(r.get("bank")) or _clean_str(r.get("account_name"))
		branch_code = _clean_str(r.get("branch_code"))
		ifsc = _clean_str(r.get("custom_ifsc_code")) or _clean_str(r.get("iban"))
		if not ifsc and len(branch_code) >= 8:
			ifsc = branch_code
		branch_addr = _get_bank_branch_address(_clean_str(r.get("name")), _clean_str(r.get("bank")))
		out.append({
			"s_no": idx,
			"bank_name": bank_name,
			"branch_code": branch_code,
			"branch_address": branch_addr,
			"ifsc": ifsc,
			"account_no": _clean_str(r.get("bank_account_no")),
		})
	return out


SIZE_ATTRIBUTES = ("Size", "PANT SIZE", "Shirt Size")


def _get_size_order_map() -> dict[str, int]:
	rows = frappe.get_all(
		"Item Attribute Value",
		filters={"parent": ["in", list(SIZE_ATTRIBUTES)]},
		fields=["attribute_value", "idx"],
		order_by="idx asc",
	)
	out: dict[str, int] = {}
	for r in rows:
		val = _clean_str(r.attribute_value)
		if val and val not in out:
			out[val] = int(r.idx)
	return out


def _get_all_sizes_for_item_group(item_group: str) -> set[str]:
	"""Discover ALL Size attribute values defined in ERPNext for items/variants in this Item Group."""
	if not item_group:
		return set()
	# Templates or standalone items in this item_group
	group_items = frappe.get_all("Item", filters={"item_group": item_group}, pluck="name")
	if not group_items:
		return set()
	# Also include all variants whose variant_of is in group_items
	variant_items = frappe.get_all("Item", filters={"variant_of": ["in", group_items]}, pluck="name")
	all_codes = list(set(group_items) | set(variant_items))
	if not all_codes:
		return set()
	sizes = frappe.get_all(
		"Item Variant Attribute",
		filters={"parent": ["in", all_codes], "attribute": ["in", list(SIZE_ATTRIBUTES)]},
		pluck="attribute_value",
	)
	return {_clean_str(s) for s in sizes if _clean_str(s)}


def _parse_item_wise_tax_fallback(doc) -> dict[str, dict[str, float]]:
	by_item: dict[str, dict[str, float]] = defaultdict(
		lambda: {
			"cgst_rate": 0.0, "cgst_amt": 0.0,
			"sgst_rate": 0.0, "sgst_amt": 0.0,
			"igst_rate": 0.0, "igst_amt": 0.0,
			"cess_rate": 0.0, "cess_amt": 0.0,
		}
	)
	for tax in doc.get("taxes") or []:
		raw_detail = tax.get("item_wise_tax_detail")
		if not raw_detail:
			continue
		try:
			detail = json.loads(raw_detail) if isinstance(raw_detail, str) else raw_detail
		except Exception:
			continue
		if not isinstance(detail, dict):
			continue
		gst_type = _clean_str(tax.get("gst_tax_type")).lower()
		acct = _clean_str(tax.get("account_head")).lower()
		kind = None
		if "cgst" in gst_type or "cgst" in acct:
			kind = "cgst"
		elif "sgst" in gst_type or "sgst" in acct or "utgst" in gst_type or "utgst" in acct:
			kind = "sgst"
		elif "igst" in gst_type or "igst" in acct:
			kind = "igst"
		elif "cess" in gst_type or "cess" in acct:
			kind = "cess"
		if not kind:
			continue
		for item_code, vals in detail.items():
			if isinstance(vals, (list, tuple)) and len(vals) >= 2:
				by_item[item_code][f"{kind}_rate"] += flt(vals[0])
				by_item[item_code][f"{kind}_amt"] += flt(vals[1])
	return by_item


def _classify_tax_totals(doc) -> tuple[float, float, float, float]:
	cgst = sgst = igst = cess = 0.0
	for tax in doc.get("taxes") or []:
		amt = flt(tax.get("tax_amount"))
		gst_type = _clean_str(tax.get("gst_tax_type")).lower()
		acct = _clean_str(tax.get("account_head")).lower()
		if "cgst" in gst_type or "cgst" in acct:
			cgst += amt
		elif "sgst" in gst_type or "sgst" in acct or "utgst" in gst_type or "utgst" in acct:
			sgst += amt
		elif "igst" in gst_type or "igst" in acct:
			igst += amt
		elif "cess" in gst_type or "cess" in acct:
			cess += amt
	return flt(cgst, 2), flt(sgst, 2), flt(igst, 2), flt(cess, 2)


def _estimate_row_height(row: dict) -> int:
	desc = row.get("description") or ""
	extra_lines = max(0, (len(desc) - 1) // 28)
	return 17 + extra_lines * 10


def _paginate_invoice(
	groups: list[dict],
	*,
	gst_rows: int,
	bank_rows: int,
	has_long_party: bool,
) -> list[dict]:
	"""Split item groups across A4 pages so every page repeats header, footer, and page number."""
	body_max = 710 if has_long_party else 750
	grand_total_h = 20
	summary_h = (
		112
		+ (68 + 17 * max(1, gst_rows))
		+ ((56 + 18 * bank_rows) if bank_rows else 0)
		+ 95
	)

	pages: list[dict] = []

	def _new_page() -> dict:
		p = {
			"groups": [],
			"show_grand_total": False,
			"show_summary": False,
			"used_px": 0,
		}
		pages.append(p)
		return p

	cur = _new_page()

	for grp in groups:
		rows = grp["rows"]
		idx = 0
		while idx < len(rows):
			header_h = 42  # group title bar + table thead
			first_row_h = _estimate_row_height(rows[idx])
			if cur["used_px"] > 0 and cur["used_px"] + header_h + first_row_h > body_max:
				cur = _new_page()

			cur["used_px"] += header_h
			slice_rows: list[dict] = []
			while idx < len(rows):
				rh = _estimate_row_height(rows[idx])
				if slice_rows and cur["used_px"] + rh > body_max:
					break
				slice_rows.append(rows[idx])
				cur["used_px"] += rh
				idx += 1

			is_grp_end = idx >= len(rows)
			if is_grp_end:
				if cur["used_px"] + 19 <= body_max or not slice_rows:
					cur["used_px"] += 19
				else:
					if len(slice_rows) > 1:
						last_r = slice_rows.pop()
						idx -= 1
						is_grp_end = False
						cur["used_px"] -= _estimate_row_height(last_r)

			cur["groups"].append(
				{
					"heading": grp["heading"],
					"sizes": grp["sizes"],
					"rows": slice_rows,
					"show_subtotal": is_grp_end,
					"size_totals": grp["size_totals"],
					"total_qty": grp["total_qty"],
					"net_amount": grp["net_amount"],
				}
			)
			if not is_grp_end:
				cur = _new_page()

	if cur["used_px"] + grand_total_h + summary_h <= body_max:
		cur["show_grand_total"] = True
		cur["show_summary"] = True
	elif cur["used_px"] + grand_total_h <= body_max:
		cur["show_grand_total"] = True
		cur = _new_page()
		cur["show_summary"] = True
	else:
		cur = _new_page()
		cur["show_grand_total"] = True
		cur["show_summary"] = True

	total_pages = len(pages)
	for pno, p in enumerate(pages, start=1):
		p["page_no"] = pno
		p["total_pages"] = total_pages
		p["is_first"] = pno == 1
		p["is_last"] = pno == total_pages
	return pages


def get_style_statement_invoice_data(doc) -> dict[str, Any]:
	"""Build structured context for the Clothing GST Tax Invoice Print Format."""
	company = _get_company_info(doc)
	bill_addr = _clean_str(doc.get("customer_address"))
	ship_addr = _clean_str(doc.get("shipping_address_name")) or bill_addr

	receiver = _get_party_block(doc, bill_addr, _clean_str(doc.get("billing_address_gstin")))
	consignee = _get_party_block(
		doc,
		ship_addr,
		_clean_str(doc.get("billing_address_gstin")) if ship_addr == bill_addr else "",
	)
	einvoice = _get_einvoice_info(doc)
	banks = _get_company_banks(_clean_str(doc.get("company")))

	items = list(doc.get("items") or [])
	item_codes = list({r.item_code for r in items if r.get("item_code")})

	item_meta = frappe.get_meta("Item")
	optional_item_fields = [
		f for f in (
			"custom_article_number",
			"custom_clothing_product_type",
			"custom_clothing_fabric",
			"gst_hsn_code",
		)
		if item_meta.has_field(f)
	]

	item_docs: dict[str, dict[str, Any]] = {}
	template_codes: set[str] = set()
	if item_codes:
		for row in frappe.get_all(
			"Item",
			filters={"name": ["in", item_codes]},
			fields=["name", "item_name", "item_group", "variant_of", "stock_uom"] + optional_item_fields,
		):
			item_docs[row.name] = row
			if row.variant_of:
				template_codes.add(row.variant_of)

	template_docs: dict[str, dict[str, Any]] = {}
	if template_codes:
		for row in frappe.get_all(
			"Item",
			filters={"name": ["in", list(template_codes)]},
			fields=["name", "item_name", "item_group", "stock_uom"] + optional_item_fields,
		):
			template_docs[row.name] = row

	variant_sizes: dict[str, str] = {}
	variant_colours: dict[str, str] = {}
	if item_codes:
		for av in frappe.get_all(
			"Item Variant Attribute",
			filters={"parent": ["in", item_codes], "attribute": ["in", list(SIZE_ATTRIBUTES) + ["Colour", "Color"]]},
			fields=["parent", "attribute", "attribute_value"],
		):
			attr_name = _clean_str(av.attribute).lower()
			if attr_name in ("colour", "color"):
				variant_colours[av.parent] = _clean_str(av.attribute_value)
			else:
				variant_sizes[av.parent] = _clean_str(av.attribute_value)

	size_order_map = _get_size_order_map()
	fallback_taxes = _parse_item_wise_tax_fallback(doc)

	# Group strictly by Item Group so all Denim come together, all Shirts come together, etc.
	grouped_rows: dict[str, dict[tuple, dict[str, Any]]] = {}
	group_raw_names: dict[str, str] = {}
	group_order: list[str] = []

	gst_summary_map: dict[float, dict[str, float]] = defaultdict(
		lambda: {
			"taxable": 0.0,
			"cgst_rate": 0.0, "cgst": 0.0,
			"sgst_rate": 0.0, "sgst": 0.0,
			"igst_rate": 0.0, "igst": 0.0,
			"cess_rate": 0.0, "cess": 0.0,
		}
	)
	hsn_summary_map: dict[tuple[str, float], dict[str, float]] = defaultdict(
		lambda: {"qty": 0.0, "taxable": 0.0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0}
	)

	total_gross_amount = 0.0
	discovered_sizes: set[str] = set()

	for row in items:
		code = _clean_str(row.get("item_code"))
		if not code:
			continue
		it = item_docs.get(code, {})
		tmpl_code = _clean_str(it.get("variant_of"))
		tmpl = template_docs.get(tmpl_code, {}) if tmpl_code else {}

		raw_group = (
			_clean_str(tmpl.get("item_group"))
			or _clean_str(it.get("item_group"))
			or _clean_str(row.get("item_group"))
			or "PRODUCTS"
		)
		heading = raw_group.upper()

		if heading not in grouped_rows:
			grouped_rows[heading] = {}
			group_raw_names[heading] = raw_group
			group_order.append(heading)

		size_val = variant_sizes.get(code, "")
		if size_val:
			discovered_sizes.add(size_val)

		qty = flt(row.get("qty"))
		line_disc_pct = flt(row.get("discount_percentage"))
		price_list_rate = flt(row.get("price_list_rate"))
		rate_val = flt(row.get("rate"))
		gross_rate = price_list_rate if (line_disc_pct > 0 and price_list_rate > 0) else (rate_val or price_list_rate)

		gross_amt = flt(qty * gross_rate, 2)
		net_amt = flt(row.get("net_amount") if row.get("net_amount") is not None else row.get("amount"), 2)
		total_gross_amount += gross_amt

		td_pct = flt((gross_amt - net_amt) / gross_amt * 100.0, 2) if gross_amt > 0 else flt(line_disc_pct, 2)

		cgst_rate = flt(row.get("cgst_rate"))
		sgst_rate = flt(row.get("sgst_rate"))
		igst_rate = flt(row.get("igst_rate"))
		cess_rate = flt(row.get("cess_rate"))
		cgst_amt = flt(row.get("cgst_amount"))
		sgst_amt = flt(row.get("sgst_amount"))
		igst_amt = flt(row.get("igst_amount"))
		cess_amt = flt(row.get("cess_amount")) + flt(row.get("cess_non_advol_amount"))

		if (cgst_amt + sgst_amt + igst_amt + cess_amt) == 0 and code in fallback_taxes:
			fb = fallback_taxes[code]
			cgst_rate = fb["cgst_rate"]
			sgst_rate = fb["sgst_rate"]
			igst_rate = fb["igst_rate"]
			cess_rate = fb["cess_rate"]
			cgst_amt = fb["cgst_amt"]
			sgst_amt = fb["sgst_amt"]
			igst_amt = fb["igst_amt"]
			cess_amt = fb["cess_amt"]

		gst_pct = flt(igst_rate if igst_rate > 0 else (cgst_rate + sgst_rate), 2)
		hsn = _clean_str(row.get("gst_hsn_code")) or _clean_str(it.get("gst_hsn_code")) or _clean_str(tmpl.get("gst_hsn_code"))
		uom = _clean_str(row.get("uom")) or _clean_str(it.get("stock_uom")) or "PCS"

		style_key = tmpl_code or code
		article_code = (
			_clean_str(tmpl.get("custom_article_number"))
			or tmpl_code
			or _clean_str(it.get("custom_article_number"))
			or code
		)
		colour = variant_colours.get(code, "")
		desc = f"{article_code} {colour}".strip() if colour else article_code

		row_key = (style_key, colour, hsn, uom, flt(gross_rate, 2), flt(td_pct, 2), flt(gst_pct, 2))
		if row_key not in grouped_rows[heading]:
			grouped_rows[heading][row_key] = {
				"description": desc,
				"hsn_code": hsn,
				"uom": uom.upper(),
				"sizes": defaultdict(float),
				"total_qty": 0.0,
				"rate": gross_rate,
				"gross_amount": 0.0,
				"td_pct": td_pct,
				"gst_pct": gst_pct,
				"net_amount": 0.0,
			}

		entry = grouped_rows[heading][row_key]
		if size_val:
			entry["sizes"][size_val] += qty
		entry["total_qty"] += qty
		entry["gross_amount"] = flt(entry["gross_amount"] + gross_amt, 2)
		entry["net_amount"] = flt(entry["net_amount"] + net_amt, 2)

		gst_summary_map[gst_pct]["taxable"] += net_amt
		if cgst_rate:
			gst_summary_map[gst_pct]["cgst_rate"] = cgst_rate
		if sgst_rate:
			gst_summary_map[gst_pct]["sgst_rate"] = sgst_rate
		if igst_rate:
			gst_summary_map[gst_pct]["igst_rate"] = igst_rate
		if cess_rate:
			gst_summary_map[gst_pct]["cess_rate"] = cess_rate
		gst_summary_map[gst_pct]["cgst"] += cgst_amt
		gst_summary_map[gst_pct]["sgst"] += sgst_amt
		gst_summary_map[gst_pct]["igst"] += igst_amt
		gst_summary_map[gst_pct]["cess"] += cess_amt

		hsn_key = (hsn or "-", gst_pct)
		hsn_summary_map[hsn_key]["qty"] += qty
		hsn_summary_map[hsn_key]["taxable"] += net_amt
		hsn_summary_map[hsn_key]["cgst"] += cgst_amt
		hsn_summary_map[hsn_key]["sgst"] += sgst_amt
		hsn_summary_map[hsn_key]["igst"] += igst_amt

	def _size_sort_key(s: str) -> tuple[int, int, str]:
		if s in size_order_map:
			return (0, size_order_map[s], s)
		if s.isdigit():
			return (1, int(s), s)
		return (2, 0, s)

	sizes = sorted(discovered_sizes, key=_size_sort_key)

	groups: list[dict[str, Any]] = []
	grand_size_totals: dict[str, float] = defaultdict(float)
	grand_qty = 0.0
	grand_net_amt = 0.0
	seq_no = 1

	for heading in group_order:
		# Include ALL sizes defined in ERPNext for this Item Group (even if not ordered on this invoice)
		grp_sizes_set = _get_all_sizes_for_item_group(group_raw_names[heading])
		for entry in grouped_rows[heading].values():
			for s, q in entry["sizes"].items():
				if q:
					grp_sizes_set.add(s)
		grp_sizes = sorted(grp_sizes_set, key=_size_sort_key)

		rows_out = []
		grp_size_totals: dict[str, float] = {s: 0.0 for s in grp_sizes}
		grp_qty = 0.0
		grp_gross = 0.0
		grp_net = 0.0

		for entry in grouped_rows[heading].values():
			entry["s_no"] = seq_no
			seq_no += 1
			for s in grp_sizes:
				q = flt(entry["sizes"].get(s, 0.0))
				grp_size_totals[s] += q
				grand_size_totals[s] += q
			grp_qty += entry["total_qty"]
			grp_gross = flt(grp_gross + entry["gross_amount"], 2)
			grp_net = flt(grp_net + entry["net_amount"], 2)
			rows_out.append(entry)

		grand_qty += grp_qty
		grand_net_amt = flt(grand_net_amt + grp_net, 2)
		groups.append({
			"heading": heading,
			"sizes": grp_sizes,
			"rows": rows_out,
			"size_totals": grp_size_totals,
			"total_qty": grp_qty,
			"gross_amount": grp_gross,
			"net_amount": grp_net,
		})

	total_taxable = flt(doc.get("net_total"), 2)
	total_gross_amount = flt(total_gross_amount, 2)
	total_discount = flt(total_gross_amount - total_taxable, 2)
	total_cgst, total_sgst, total_igst, total_cess = _classify_tax_totals(doc)
	total_tax = flt(total_cgst + total_sgst + total_igst + total_cess, 2)
	round_off = flt(doc.get("rounding_adjustment"), 2)
	use_rounded = bool(doc.get("rounded_total") and not doc.get("disable_rounded_total"))
	total_net_amount = flt(doc.get("rounded_total") if use_rounded else doc.get("grand_total"), 2)

	currency = _clean_str(doc.get("currency")) or "INR"
	words_raw = _format_money_in_words(total_net_amount, currency)
	tax_words_raw = _format_money_in_words(total_tax, currency) if total_tax else "Rupees Zero Only."

	gst_summary = []
	for rate_pct in sorted(gst_summary_map.keys()):
		v = gst_summary_map[rate_pct]
		row_total_tax = flt(v["cgst"] + v["sgst"] + v["igst"] + v["cess"], 2)
		gst_summary.append({
			"gst_pct": rate_pct,
			"taxable": flt(v["taxable"], 2),
			"cgst_rate": flt(v["cgst_rate"], 2),
			"cgst": flt(v["cgst"], 2),
			"sgst_rate": flt(v["sgst_rate"], 2),
			"sgst": flt(v["sgst"], 2),
			"igst_rate": flt(v["igst_rate"], 2),
			"igst": flt(v["igst"], 2),
			"cess_rate": flt(v["cess_rate"], 2),
			"cess": flt(v["cess"], 2),
			"total_tax": row_total_tax,
		})

	hsn_summary = []
	for (hsn_code, rate_pct) in sorted(hsn_summary_map.keys()):
		v = hsn_summary_map[(hsn_code, rate_pct)]
		hsn_summary.append({
			"hsn_code": hsn_code,
			"qty": flt(v["qty"]),
			"gst_pct": rate_pct,
			"taxable": flt(v["taxable"], 2),
			"cgst": flt(v["cgst"], 2),
			"sgst": flt(v["sgst"], 2),
			"igst": flt(v["igst"], 2),
		})

	place_of_supply = _clean_str(doc.get("place_of_supply")) or receiver["city_state"]
	place_of_delivery = consignee["city_state"] or place_of_supply

	has_long_party = (
		len(receiver.get("address") or "") > 150
		or len(consignee.get("address") or "") > 150
		or len(receiver.get("name") or "") > 55
	)
	pages = _paginate_invoice(
		groups,
		gst_rows=len(gst_summary),
		bank_rows=len(banks),
		has_long_party=has_long_party,
	)

	return {
		"company": company,
		"invoice_no": _clean_str(doc.get("name")),
		"invoice_date": formatdate(doc.get("posting_date"), "dd/MM/yyyy") if doc.get("posting_date") else "",
		"po_no": _clean_str(doc.get("po_no")),
		"po_date": formatdate(doc.get("po_date"), "dd/MM/yyyy") if doc.get("po_date") else "",
		"reverse_charge": "Yes" if doc.get("is_reverse_charge") else "No",
		"dispatch": {
			"ewb_no": _clean_str(doc.get("ewaybill")),
			"transport_mode": _clean_str(doc.get("mode_of_transport")),
			"transporter": _clean_str(doc.get("transporter_name")) or _clean_str(doc.get("transporter")),
			"transporter_id": _clean_str(doc.get("gst_transporter_id")),
			"vehicle_no": _clean_str(doc.get("vehicle_no")),
			"distance": _clean_str(doc.get("distance")),
		},
		"einvoice": einvoice,
		"receiver": receiver,
		"consignee": consignee,
		"place_of_supply": place_of_supply.upper(),
		"place_of_delivery": place_of_delivery.upper(),
		"sizes": sizes,
		"same_sizes": len({tuple(g["sizes"]) for g in groups}) <= 1,
		"groups": groups,
		"pages": pages,
		"grand_totals": {
			"size_totals": dict(grand_size_totals),
			"total_qty": grand_qty,
			"gross_amount": total_gross_amount,
			"net_amount": total_taxable,
		},
		"summary": {
			"gross_amount": total_gross_amount,
			"total_discount": total_discount,
			"taxable_amount": total_taxable,
			"cgst": total_cgst,
			"sgst": total_sgst,
			"igst": total_igst,
			"cess": total_cess,
			"total_tax": total_tax,
			"round_off": round_off,
			"net_amount": total_net_amount,
			"amount_in_words": words_raw,
			"tax_amount_in_words": tax_words_raw,
		},
		"gst_summary": gst_summary,
		"hsn_summary": hsn_summary,
		"banks": banks,
	}
