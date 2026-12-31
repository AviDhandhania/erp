"""Helpers for rendering the STYLE STATEMENT-style GST Sales Invoice Print Format."""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

import frappe
from frappe.utils import flt, formatdate, money_in_words


def _clean_str(val: Any) -> str:
	return str(val or "").strip()


def _format_address_lines(addr: dict[str, Any] | None) -> tuple[str, str]:
	"""Return (street_address, city_state_pin) from an Address dict."""
	if not addr:
		return "", ""
	street_parts = [_clean_str(addr.get("address_line1")), _clean_str(addr.get("address_line2"))]
	street = ", ".join(p for p in street_parts if p)
	city = _clean_str(addr.get("city"))
	state = _clean_str(addr.get("state"))
	pincode = _clean_str(addr.get("pincode"))
	loc_parts = [p for p in (city, state, pincode) if p]
	return street, ", ".join(loc_parts)


def _get_company_info(doc) -> dict[str, Any]:
	"""Fetch dynamic company header and jurisdiction details."""
	company_name = _clean_str(doc.get("company"))
	comp = frappe.db.get_value(
		"Company",
		company_name,
		["company_name", "gstin", "phone_no", "email"],
		as_dict=True,
	) or {}

	addr_name = _clean_str(doc.get("company_address"))
	if not addr_name and company_name:
		linked = frappe.get_all(
			"Dynamic Link",
			filters={"link_doctype": "Company", "link_name": company_name, "parenttype": "Address"},
			pluck="parent",
			limit=5,
		)
		if linked:
			primary = frappe.get_all(
				"Address",
				filters={"name": ["in", linked], "is_primary_address": 1},
				pluck="name",
				limit=1,
			)
			addr_name = primary[0] if primary else linked[0]

	addr = frappe.db.get_value(
		"Address",
		addr_name,
		["address_line1", "address_line2", "city", "state", "pincode", "gstin"],
		as_dict=True,
	) if addr_name else {}

	street, city_state_pin = _format_address_lines(addr)
	city = _clean_str((addr or {}).get("city"))
	state = _clean_str((addr or {}).get("state"))
	if city and state:
		jurisdiction = f"{city.upper()} ({state.upper()})"
	else:
		jurisdiction = (city or state or "GURUGRAM (HARYANA)").upper()

	gstin = _clean_str(doc.get("company_gstin")) or _clean_str(comp.get("gstin")) or _clean_str((addr or {}).get("gstin"))
	return {
		"company_name": _clean_str(comp.get("company_name")) or company_name,
		"street": street,
		"city_state_pin": city_state_pin,
		"gstin": gstin,
		"jurisdiction": jurisdiction,
	}


def _get_party_address_block(doc, addr_name: str, gstin_fallback: str = "") -> dict[str, str]:
	"""Build receiver/consignee details from a linked Address and invoice contact fields."""
	addr = {}
	if addr_name:
		addr = frappe.db.get_value(
			"Address",
			addr_name,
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

	street, city_state_pin = _format_address_lines(addr)
	full_address = ", ".join(p for p in (street, city_state_pin) if p)
	gstin = _clean_str(gstin_fallback) or _clean_str(addr.get("gstin"))
	state = _clean_str(addr.get("gst_state")) or _clean_str(addr.get("state"))
	state_code = _clean_str(addr.get("gst_state_number"))
	if not state_code and len(gstin) >= 2 and gstin[:2].isdigit():
		state_code = gstin[:2]

	phone = _clean_str(addr.get("phone")) or _clean_str(doc.get("contact_mobile")) or _clean_str(doc.get("contact_phone"))
	email = _clean_str(addr.get("email_id")) or _clean_str(doc.get("contact_email"))

	return {
		"name": _clean_str(doc.get("customer_name")) or _clean_str(doc.get("customer")),
		"address": full_address,
		"phone": phone,
		"email": email,
		"gstin": gstin,
		"state": state,
		"state_code": state_code,
	}


def _get_size_order_map() -> dict[str, int]:
	"""Return {size_value: idx} from Item Attribute 'Size' for deterministic size sorting."""
	if not frappe.db.exists("Item Attribute", "Size"):
		return {}
	rows = frappe.get_all(
		"Item Attribute Value",
		filters={"parent": "Size"},
		fields=["attribute_value", "idx"],
		order_by="idx asc",
	)
	return {r.attribute_value: int(r.idx) for r in rows}


def _parse_item_wise_tax_fallback(doc) -> dict[str, dict[str, float]]:
	"""Fallback tax lookup from doc.taxes.item_wise_tax_detail when row tax fields are zero."""
	by_item: dict[str, dict[str, float]] = defaultdict(lambda: {"cgst_rate": 0.0, "cgst_amt": 0.0, "sgst_rate": 0.0, "sgst_amt": 0.0, "igst_rate": 0.0, "igst_amt": 0.0})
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
		if not kind:
			continue
		for item_code, vals in detail.items():
			if isinstance(vals, (list, tuple)) and len(vals) >= 2:
				by_item[item_code][f"{kind}_rate"] += flt(vals[0])
				by_item[item_code][f"{kind}_amt"] += flt(vals[1])
	return by_item


def _classify_tax_totals(doc) -> tuple[float, float, float]:
	"""Return (total_cgst, total_sgst, total_igst) directly from doc.taxes."""
	cgst = sgst = igst = 0.0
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
	return flt(cgst, 2), flt(sgst, 2), flt(igst, 2)


def get_style_statement_invoice_data(doc) -> dict[str, Any]:
	"""Build complete structured context for the STYLE STATEMENT GST Invoice Print Format."""
	company = _get_company_info(doc)
	bill_addr = _clean_str(doc.get("customer_address"))
	ship_addr = _clean_str(doc.get("shipping_address_name")) or bill_addr

	receiver = _get_party_address_block(doc, bill_addr, _clean_str(doc.get("billing_address_gstin")))
	consignee = _get_party_address_block(doc, ship_addr, _clean_str(doc.get("billing_address_gstin")) if ship_addr == bill_addr else "")

	items = list(doc.get("items") or [])
	item_codes = list({r.item_code for r in items if r.get("item_code")})

	item_meta = frappe.get_meta("Item")
	optional_item_fields = [
		f for f in (
			"custom_article_number",
			"custom_clothing_product_type",
			"custom_clothing_fabric_weave_dnm",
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
			fields=["name", "item_name", "item_group", "variant_of"] + optional_item_fields,
		):
			item_docs[row.name] = row
			if row.variant_of:
				template_codes.add(row.variant_of)

	template_docs: dict[str, dict[str, Any]] = {}
	if template_codes:
		for row in frappe.get_all(
			"Item",
			filters={"name": ["in", list(template_codes)]},
			fields=["name", "item_name", "item_group"] + optional_item_fields,
		):
			template_docs[row.name] = row

	variant_sizes: dict[str, str] = {}
	if item_codes:
		for av in frappe.get_all(
			"Item Variant Attribute",
			filters={"parent": ["in", item_codes], "attribute": "Size"},
			fields=["parent", "attribute_value"],
		):
			variant_sizes[av.parent] = _clean_str(av.attribute_value)

	size_order_map = _get_size_order_map()
	fallback_taxes = _parse_item_wise_tax_fallback(doc)

	discovered_sizes: set[str] = set()
	grouped_rows: dict[str, dict[tuple, dict[str, Any]]] = {}
	group_order: list[str] = []

	gst_summary_map: dict[float, dict[str, float]] = defaultdict(lambda: {"taxable": 0.0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0})
	hsn_summary_map: dict[tuple[str, float], dict[str, float]] = defaultdict(lambda: {"qty": 0.0, "taxable": 0.0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0})

	total_gross_amount = 0.0

	for row in items:
		code = _clean_str(row.get("item_code"))
		if not code:
			continue
		it = item_docs.get(code, {})
		tmpl_code = _clean_str(it.get("variant_of"))
		tmpl = template_docs.get(tmpl_code, {}) if tmpl_code else {}

		# Group heading from item classification (never hardcoded)
		heading = (
			_clean_str(tmpl.get("item_group"))
			or _clean_str(it.get("item_group"))
			or _clean_str(row.get("item_group"))
			or "PRODUCTS"
		).upper()

		if heading not in grouped_rows:
			grouped_rows[heading] = {}
			group_order.append(heading)

		size_val = variant_sizes.get(code, "")
		if size_val:
			discovered_sizes.add(size_val)

		qty = flt(row.get("qty"))
		# Support both line-level trade discount (price_list_rate -> rate) and header-level SIS/additional discount (amount -> net_amount)
		line_disc_pct = flt(row.get("discount_percentage"))
		price_list_rate = flt(row.get("price_list_rate"))
		rate_val = flt(row.get("rate"))
		if line_disc_pct > 0 and price_list_rate > 0:
			gross_rate = price_list_rate
		else:
			gross_rate = rate_val or price_list_rate

		gross_amt = flt(qty * gross_rate, 2)
		net_amt = flt(row.get("net_amount") if row.get("net_amount") is not None else row.get("amount"), 2)
		total_gross_amount += gross_amt

		if gross_amt > 0:
			td_pct = flt((gross_amt - net_amt) / gross_amt * 100.0, 2)
		else:
			td_pct = flt(line_disc_pct, 2)

		cgst_rate = flt(row.get("cgst_rate"))
		sgst_rate = flt(row.get("sgst_rate"))
		igst_rate = flt(row.get("igst_rate"))
		cgst_amt = flt(row.get("cgst_amount"))
		sgst_amt = flt(row.get("sgst_amount"))
		igst_amt = flt(row.get("igst_amount"))

		if (cgst_amt + sgst_amt + igst_amt) == 0 and code in fallback_taxes:
			fb = fallback_taxes[code]
			cgst_rate = fb["cgst_rate"]
			sgst_rate = fb["sgst_rate"]
			igst_rate = fb["igst_rate"]
			cgst_amt = fb["cgst_amt"]
			sgst_amt = fb["sgst_amt"]
			igst_amt = fb["igst_amt"]

		gst_pct = flt(igst_rate if igst_rate > 0 else (cgst_rate + sgst_rate), 2)
		hsn = _clean_str(row.get("gst_hsn_code")) or _clean_str(it.get("gst_hsn_code")) or _clean_str(tmpl.get("gst_hsn_code"))

		style_key = tmpl_code or code
		desc = (
			_clean_str(tmpl.get("item_name"))
			or _clean_str(tmpl.get("custom_article_number"))
			or _clean_str(it.get("custom_article_number"))
			or _clean_str(row.get("item_name"))
			or style_key
		)

		row_key = (style_key, hsn, flt(gross_rate, 2), flt(td_pct, 2), flt(gst_pct, 2))
		if row_key not in grouped_rows[heading]:
			grouped_rows[heading][row_key] = {
				"description": desc,
				"hsn_code": hsn,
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

		# GST & HSN summaries
		gst_summary_map[gst_pct]["taxable"] += net_amt
		gst_summary_map[gst_pct]["cgst"] += cgst_amt
		gst_summary_map[gst_pct]["sgst"] += sgst_amt
		gst_summary_map[gst_pct]["igst"] += igst_amt

		hsn_key = (hsn or "-", gst_pct)
		hsn_summary_map[hsn_key]["qty"] += qty
		hsn_summary_map[hsn_key]["taxable"] += net_amt
		hsn_summary_map[hsn_key]["cgst"] += cgst_amt
		hsn_summary_map[hsn_key]["sgst"] += sgst_amt
		hsn_summary_map[hsn_key]["igst"] += igst_amt

	# Sort sizes using Item Attribute order, then numeric/alpha fallback
	def _size_sort_key(s: str) -> tuple[int, int, str]:
		if s in size_order_map:
			return (0, size_order_map[s], s)
		if s.isdigit():
			return (1, int(s), s)
		return (2, 0, s)

	sizes = sorted(discovered_sizes, key=_size_sort_key)

	# Build final group structures with continuous S. No. across the entire invoice
	groups: list[dict[str, Any]] = []
	grand_size_totals: dict[str, float] = {s: 0.0 for s in sizes}
	grand_qty = 0.0
	grand_net_amt = 0.0
	seq_no = 1

	for heading in group_order:
		grp_discovered_sizes: set[str] = set()
		for entry in grouped_rows[heading].values():
			for s, q in entry["sizes"].items():
				if q:
					grp_discovered_sizes.add(s)
		grp_sizes = sorted(grp_discovered_sizes, key=_size_sort_key)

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

	# Financial summary reconciled to ERPNext Sales Invoice totals
	total_taxable = flt(doc.get("net_total"), 2)
	total_gross_amount = flt(total_gross_amount, 2)
	total_discount = flt(total_gross_amount - total_taxable, 2)
	total_cgst, total_sgst, total_igst = _classify_tax_totals(doc)
	round_off = flt(doc.get("rounding_adjustment"), 2)
	use_rounded = bool(doc.get("rounded_total") and not doc.get("disable_rounded_total"))
	total_net_amount = flt(doc.get("rounded_total") if use_rounded else doc.get("grand_total"), 2)

	currency = _clean_str(doc.get("currency")) or "INR"
	words_raw = _clean_str(money_in_words(total_net_amount, currency))
	words_upper = words_raw.upper()

	gst_summary = []
	for rate_pct in sorted(gst_summary_map.keys()):
		v = gst_summary_map[rate_pct]
		gst_summary.append({
			"gst_pct": rate_pct,
			"taxable": flt(v["taxable"], 2),
			"cgst": flt(v["cgst"], 2),
			"sgst": flt(v["sgst"], 2),
			"igst": flt(v["igst"], 2),
		})

	hsn_summary = []
	for (hsn_code, rate_pct) in sorted(hsn_summary_map.keys()):
		v = hsn_summary_map[(hsn_code, rate_pct)]
		hsn_summary.append({
			"hsn_code": hsn_code,
			"qty": v["qty"],
			"gst_pct": rate_pct,
			"taxable": flt(v["taxable"], 2),
			"cgst": flt(v["cgst"], 2),
			"sgst": flt(v["sgst"], 2),
			"igst": flt(v["igst"], 2),
		})

	return {
		"company": company,
		"invoice_no": _clean_str(doc.get("name")),
		"invoice_date": formatdate(doc.get("posting_date"), "dd/MM/yy") if doc.get("posting_date") else "",
		"receiver": receiver,
		"consignee": consignee,
		"sizes": sizes,
		"same_sizes": len({tuple(g["sizes"]) for g in groups}) <= 1,
		"groups": groups,
		"grand_totals": {
			"size_totals": grand_size_totals,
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
			"round_off": round_off,
			"net_amount": total_net_amount,
			"amount_in_words": words_upper,
		},
		"gst_summary": gst_summary,
		"hsn_summary": hsn_summary,
	}
