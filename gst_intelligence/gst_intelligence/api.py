"""Whitelisted API endpoints and ERPNext Supplier/Customer integration for GST Intelligence."""

import frappe
from frappe import _
from frappe.utils import cint, flt

from gst_intelligence.importer import import_return_history
from gst_intelligence.providers import lookup_gstin, submit_manual_challenge
from gst_intelligence.scoring import calculate_compliance_score, sync_score_to_linked_parties
from gst_intelligence.validator import normalize_gstin, validate_gstin


def _require_party_access(doctype: str, name: str | None = None, ptype: str = "read"):
	if doctype not in ("Supplier", "Customer"):
		frappe.throw(_("Unsupported party type."), frappe.PermissionError)
	if name:
		doc = frappe.get_doc(doctype, name)
		doc.check_permission(ptype)
		return doc
	if not frappe.has_permission(doctype, ptype):
		frappe.throw(_("You do not have permission to access {0}.").format(doctype), frappe.PermissionError)
	return None


def _safe_profile_projection(prof: dict) -> dict:
	"""Return browser-safe GST Business Profile fields (strips raw provider payload)."""
	safe_keys = (
		"gstin",
		"pan",
		"state_code",
		"state_name",
		"entity_type_code",
		"legal_name",
		"trade_name",
		"registration_status",
		"registration_date",
		"cancellation_date",
		"constitution",
		"taxpayer_type",
		"einvoice_status",
		"centre_jurisdiction",
		"state_jurisdiction",
		"principal_address",
		"additional_addresses",
		"nature_of_business",
		"filing_frequency",
		"verification_status",
		"data_source",
		"last_verified_on",
		"latest_compliance_score",
		"latest_compliance_grade",
		"latest_gstr1_score",
		"latest_gstr3b_score",
		"on_time_filing_pct",
		"periods_evaluated",
		"insufficient_history",
	)
	return {k: prof.get(k) for k in safe_keys}


@frappe.whitelist()
def fetch_gst_details(gstin: str, force_refresh: int | bool = 0) -> dict:
	"""Validate GSTIN, retrieve/cache profile, and compute latest compliance score."""
	if not (frappe.has_permission("Supplier", "read") or frappe.has_permission("Customer", "read")):
		frappe.throw(_("Permission denied."), frappe.PermissionError)

	prof = lookup_gstin(gstin, force_refresh=bool(cint(force_refresh)))
	if prof.get("challenge_required"):
		return prof

	return _build_party_lookup_response(prof["gstin"])


@frappe.whitelist(methods=["POST"])
def submit_manual_verification(gstin: str, session_id: str, captcha_answer: str) -> dict:
	"""Submit a human operator's manual verification answer and return normalized profile + score."""
	if not (frappe.has_permission("Supplier", "read") or frappe.has_permission("Customer", "read")):
		frappe.throw(_("Permission denied."), frappe.PermissionError)

	res = submit_manual_challenge(gstin=gstin, session_id=session_id, captcha_answer=captcha_answer)
	if not res.get("verified"):
		return res

	return {"verified": True, **_build_party_lookup_response(res["profile"]["gstin"])}


def _build_party_lookup_response(clean_gstin: str) -> dict:
	settings = frappe.get_single("GST Intelligence Settings")
	window_months = cint(getattr(settings, "scoring_window_months", 12)) or 12
	score = calculate_compliance_score(clean_gstin, window_months=window_months)

	existing_supplier = frappe.db.get_value("Supplier", {"gstin": clean_gstin}, "name")
	existing_customer = frappe.db.get_value("Customer", {"gstin": clean_gstin}, "name")
	filings = frappe.get_all(
		"GST Return Filing Record",
		filters={"gstin": clean_gstin},
		fields=["return_type", "return_period", "filing_frequency", "applicable_due_date", "actual_filing_date", "status", "days_delayed"],
		order_by="return_period desc, return_type asc",
		limit=24,
	)

	return {
		"profile": _safe_profile_projection(frappe.get_doc("GST Business Profile", clean_gstin).as_dict()),
		"score": score,
		"filings": filings,
		"existing_supplier": existing_supplier,
		"existing_customer": existing_customer,
	}


@frappe.whitelist()
def get_party_gst_summary(gstin: str) -> dict:
	"""Return browser-safe profile, latest compliance score, and recent filing history for a GSTIN."""
	if not (frappe.has_permission("Supplier", "read") or frappe.has_permission("Customer", "read")):
		frappe.throw(_("Permission denied."), frappe.PermissionError)
	clean_gstin = normalize_gstin(gstin)
	if not clean_gstin or not frappe.db.exists("GST Business Profile", clean_gstin):
		return {}
	prof = frappe.get_doc("GST Business Profile", clean_gstin).as_dict()
	latest_score = frappe.get_all(
		"GST Compliance Score",
		filters={"gstin": clean_gstin},
		fields=[
			"total_score",
			"compliance_grade",
			"gstr1_score",
			"gstr3b_score",
			"expected_returns",
			"returns_filed",
			"returns_on_time",
			"returns_late",
			"missing_returns",
			"avg_delay_days",
			"max_delay_days",
			"on_time_filing_pct",
			"explanation",
			"breakdown_json",
		],
		order_by="calculated_on desc",
		limit=1,
	)
	filings = frappe.get_all(
		"GST Return Filing Record",
		filters={"gstin": clean_gstin},
		fields=[
			"return_type",
			"return_period",
			"filing_frequency",
			"applicable_due_date",
			"actual_filing_date",
			"status",
			"days_delayed",
		],
		order_by="return_period desc, return_type asc",
		limit=24,
	)
	return {
		"profile": _safe_profile_projection(prof),
		"score": latest_score[0] if latest_score else None,
		"filings": filings,
	}


@frappe.whitelist(methods=["POST"])
def apply_gst_profile_to_party(
	doctype: str,
	name: str,
	gstin: str,
	overwrite_existing: int | bool = 0,
) -> dict:
	"""Safely populate Supplier or Customer fields and deduplicated Address from GST Business Profile."""
	doc = _require_party_access(doctype, name, "write")
	clean_gstin = normalize_gstin(gstin)
	parsed = validate_gstin(clean_gstin)
	if not parsed["valid"]:
		frappe.throw(_(parsed["error"]), frappe.ValidationError)

	# Prevent duplicate party with same GSTIN
	duplicate = frappe.db.get_value(doctype, {"gstin": clean_gstin, "name": ["!=", name]}, "name")
	if duplicate:
		frappe.throw(
			_("{0} {1} already exists with GSTIN {2}.").format(doctype, duplicate, clean_gstin),
			frappe.DuplicateEntryError,
		)

	if not frappe.db.exists("GST Business Profile", clean_gstin):
		lookup_gstin(clean_gstin)

	prof = frappe.get_doc("GST Business Profile", clean_gstin)
	overwrite = bool(cint(overwrite_existing))

	name_field = "supplier_name" if doctype == "Supplier" else "customer_name"
	chosen_name = prof.trade_name or prof.legal_name
	if chosen_name and (overwrite or not doc.get(name_field)):
		doc.set(name_field, chosen_name)

	if overwrite or not doc.get("gstin"):
		doc.set("gstin", clean_gstin)
	if prof.pan and hasattr(doc, "pan") and (overwrite or not doc.get("pan")):
		doc.set("pan", prof.pan)
	if hasattr(doc, "tax_id") and (overwrite or not doc.get("tax_id")):
		doc.set("tax_id", clean_gstin)

	gst_cat = _map_gst_category(prof.taxpayer_type, prof.registration_status)
	if gst_cat and hasattr(doc, "gst_category") and (overwrite or not doc.get("gst_category") or doc.get("gst_category") == "Unregistered"):
		doc.set("gst_category", gst_cat)
	if hasattr(doc, "country") and (overwrite or not doc.get("country")):
		doc.set("country", "India")
	if hasattr(doc, "default_currency") and (overwrite or not doc.get("default_currency")):
		doc.set("default_currency", "INR")

	if doctype == "Supplier" and prof.constitution and (overwrite or not doc.get("supplier_type")):
		doc.supplier_type = "Individual" if "Proprietor" in prof.constitution else "Company"
	if doctype == "Customer" and prof.constitution and (overwrite or not doc.get("customer_type")):
		doc.customer_type = "Individual" if "Proprietor" in prof.constitution else "Company"

	_sync_party_gst_fields(doc, prof)
	doc.save()

	address_name = None
	if prof.principal_address:
		address_name = _ensure_party_address(
			doctype=doctype,
			party_name=doc.name,
			title=chosen_name or doc.name,
			address_text=prof.principal_address,
			state_name=prof.state_name,
			gstin=clean_gstin,
			gst_category=gst_cat,
			is_primary=True,
			raw_json=prof.raw_response_json,
		)
		primary_field = "supplier_primary_address" if doctype == "Supplier" else "customer_primary_address"
		if address_name and hasattr(doc, primary_field) and (overwrite or not doc.get(primary_field)):
			frappe.db.set_value(doctype, doc.name, primary_field, address_name, update_modified=False)

	if prof.additional_addresses:
		for idx, extra_addr in enumerate([a.strip() for a in prof.additional_addresses.splitlines() if a.strip()], start=1):
			_ensure_party_address(
				doctype=doctype,
				party_name=doc.name,
				title=f"{(chosen_name or doc.name)[:120]} - Branch {idx}",
				address_text=extra_addr,
				state_name=prof.state_name,
				gstin=clean_gstin,
				gst_category=gst_cat,
				is_primary=False,
			)

	return {
		"party": doc.name,
		"address": address_name,
		"profile": _safe_profile_projection(prof.as_dict()),
	}


def _map_gst_category(taxpayer_type: str | None, reg_status: str | None) -> str:
	t = (taxpayer_type or "").strip().lower()
	if "composition" in t:
		return "Registered Composition"
	if "sez" in t:
		return "SEZ"
	if "isd" in t or "input service" in t:
		return "Input Service Distributor"
	if "deductor" in t or "tds" in t:
		return "Tax Deductor"
	if "collector" in t or "tcs" in t:
		return "Tax Collector"
	if "regular" in t or "casual" in t or (reg_status == "Active"):
		return "Registered Regular"
	return "Unregistered"


def _parse_address_parts(address_text: str, state_name: str | None, raw_json: str | None = None) -> dict:
	"""Parse structured Address fields from raw pradr.addr or comma-separated GST portal address string."""
	import json
	import re

	if raw_json:
		try:
			raw = json.loads(raw_json)
			pradr = raw.get("pradr") or {}
			addr = pradr.get("addr") if isinstance(pradr, dict) else None
			if isinstance(addr, dict) and (addr.get("dst") or addr.get("st") or addr.get("pncd")):
				l1_parts = [addr.get("flno"), addr.get("bno"), addr.get("bnm"), addr.get("st")]
				line1 = ", ".join(str(p).strip() for p in l1_parts if p and str(p).strip())[:140]
				line2 = ", ".join(str(p).strip() for p in (addr.get("loc"), addr.get("landMark")) if p and str(p).strip())[:140]
				return {
					"address_line1": line1 or (address_text or "")[:140],
					"address_line2": line2,
					"city": (addr.get("dst") or addr.get("loc") or state_name or "India")[:140],
					"state": (addr.get("stcd") or state_name or "")[:140],
					"pincode": str(addr.get("pncd") or "").strip()[:10],
				}
		except Exception:
			pass

	text = (address_text or "").strip()
	pincode = ""
	pin_match = re.search(r"\b(\d{6})\b\s*$", text)
	if pin_match:
		pincode = pin_match.group(1)
		text = text[:pin_match.start()].rstrip(" ,")

	parts = [p.strip() for p in text.split(",") if p.strip()]
	resolved_state = state_name or ""
	if parts and resolved_state and parts[-1].lower() == resolved_state.lower():
		parts.pop()
	city = parts.pop() if len(parts) > 1 else (resolved_state or "India")
	remaining = ", ".join(parts) if parts else (address_text or city)
	return {
		"address_line1": remaining[:140],
		"address_line2": remaining[140:280] if len(remaining) > 140 else "",
		"city": city[:140],
		"state": resolved_state[:140],
		"pincode": pincode,
	}


def _ensure_party_address(
	doctype: str,
	party_name: str,
	title: str,
	address_text: str,
	state_name: str,
	gstin: str,
	gst_category: str = "Registered Regular",
	is_primary: bool = True,
	raw_json: str | None = None,
) -> str:
	"""Create or reuse an Address linked to the Supplier/Customer without creating duplicates."""
	parsed_addr = _parse_address_parts(address_text, state_name, raw_json=raw_json if is_primary else None)
	line1 = parsed_addr["address_line1"]
	existing = frappe.db.sql(
		"""
		SELECT a.name
		FROM `tabAddress` a
		JOIN `tabDynamic Link` dl ON dl.parent = a.name
		WHERE dl.link_doctype = %s
		  AND dl.link_name = %s
		  AND a.address_line1 = %s
		LIMIT 1
		""",
		(doctype, party_name, line1),
		as_dict=True,
	)
	if existing:
		return existing[0].name

	addr_doc = {
		"doctype": "Address",
		"address_title": title[:140],
		"address_type": "Billing" if is_primary else "Warehouse",
		"address_line1": line1,
		"address_line2": parsed_addr["address_line2"],
		"city": parsed_addr["city"] or state_name or "India",
		"state": parsed_addr["state"] or state_name,
		"pincode": parsed_addr["pincode"],
		"country": "India",
		"gstin": gstin,
		"gst_category": gst_category,
		"is_primary_address": 1 if is_primary else 0,
		"is_shipping_address": 1 if is_primary else 0,
		"links": [{"link_doctype": doctype, "link_name": party_name}],
	}
	addr = frappe.get_doc(addr_doc).insert(ignore_permissions=True)
	return addr.name


@frappe.whitelist(methods=["POST"])
def import_filing_history(gstin: str, content: str, file_format: str = "csv") -> dict:
	if not (frappe.has_permission("GST Return Filing Record", "create")):
		frappe.throw(_("You do not have permission to import GST filing history."), frappe.PermissionError)
	return import_return_history(gstin=gstin, content=content, file_format=file_format)


@frappe.whitelist(methods=["POST"])
def recalculate_gst_score(gstin: str, window_months: int = 12) -> dict:
	if not (frappe.has_permission("GST Business Profile", "read")):
		frappe.throw(_("Permission denied."), frappe.PermissionError)
	return calculate_compliance_score(gstin=gstin, window_months=cint(window_months) or 12)


@frappe.whitelist()
def get_hsn_codes_with_taxes() -> list[str]:
	"""Return GST HSN Code names that have at least one Item Tax row configured."""
	frappe.has_permission("GST HSN Code", "read", throw=True)
	return frappe.get_all(
		"Item Tax",
		filters={"parenttype": "GST HSN Code"},
		distinct=True,
		pluck="parent",
	)


@frappe.whitelist()
def get_compliance_dashboard_data(
	party_type: str = "All",
	state: str | None = None,
	grade: str | None = None,
	reg_status: str | None = None,
	verif_status: str | None = None,
	sort_by: str = "score_desc",
) -> dict:
	"""Return filtered Supplier & Customer compliance rankings for the GST Compliance Dashboard."""
	if not (frappe.has_permission("GST Business Profile", "read")):
		frappe.throw(_("Permission denied."), frappe.PermissionError)

	rows = []
	for dt in ("Supplier", "Customer"):
		if party_type != "All" and party_type != dt:
			continue
		if not frappe.db.has_column(dt, "gst_intelligence_profile"):
			continue
		name_col = "supplier_name" if dt == "Supplier" else "customer_name"
		parties = frappe.get_list(
			dt,
			filters={"gstin": ["is", "set"]},
			fields=[
				"name",
				f"{name_col} as party_name",
				"gstin",
				"gst_intelligence_profile",
				"gst_verification_status",
				"gst_registration_status",
				"gst_compliance_score",
				"gst_compliance_grade",
				"gst_on_time_pct",
				"gst_last_verified",
			],
		)
		for p in parties:
			prof = (
				frappe.db.get_value(
					"GST Business Profile",
					p.gst_intelligence_profile,
					["state_name", "insufficient_history", "periods_evaluated"],
					as_dict=True,
				)
				if p.gst_intelligence_profile
				else {}
			) or {}

			row_state = prof.get("state_name") or ""
			row_grade = p.gst_compliance_grade or "Insufficient Data"
			row_reg = p.gst_registration_status or "Unverified"
			row_ver = p.gst_verification_status or "Locally Derived"

			if state and row_state != state:
				continue
			if grade and row_grade != grade:
				continue
			if reg_status and row_reg != reg_status:
				continue
			if verif_status and row_ver != verif_status:
				continue

			rows.append(
				{
					"party_type": dt,
					"name": p.name,
					"party_name": p.party_name,
					"gstin": p.gstin,
					"state_name": row_state,
					"verification_status": row_ver,
					"registration_status": row_reg,
					"compliance_score": flt(p.gst_compliance_score),
					"compliance_grade": row_grade,
					"on_time_pct": flt(p.gst_on_time_pct),
					"periods_evaluated": cint(prof.get("periods_evaluated")),
					"insufficient_history": cint(prof.get("insufficient_history")),
					"last_verified": str(p.gst_last_verified or ""),
				}
			)

	reverse = sort_by != "score_asc"
	if sort_by in ("ontime_desc", "ontime_asc"):
		rows.sort(key=lambda r: r["on_time_pct"], reverse=(sort_by == "ontime_desc"))
	else:
		rows.sort(key=lambda r: r["compliance_score"], reverse=reverse)

	return {
		"rows": rows,
		"summary": {
			"total": len(rows),
			"active": sum(1 for r in rows if r["registration_status"] == "Active"),
			"cancelled_or_suspended": sum(
				1 for r in rows if r["registration_status"] in ("Cancelled", "Suspended")
			),
			"insufficient_data": sum(1 for r in rows if r["insufficient_history"]),
		},
	}


_PARTY_PROFILE_TEXT_FIELDS = (
	("custom_gst_legal_name", "legal_name"),
	("custom_gst_trade_name", "trade_name"),
	("custom_gst_constitution", "constitution"),
	("custom_gst_nature_of_business", "nature_of_business"),
	("custom_gst_principal_address", "principal_address"),
	("custom_gst_additional_addresses", "additional_addresses"),
	("custom_gst_taxpayer_type", "taxpayer_type"),
	("custom_gst_filing_frequency", "filing_frequency"),
	("custom_gst_einvoice_status", "einvoice_status"),
	("custom_gst_state_name", "state_name"),
	("custom_gst_state_code", "state_code"),
	("custom_gst_centre_jurisdiction", "centre_jurisdiction"),
	("custom_gst_state_jurisdiction", "state_jurisdiction"),
	("custom_gst_data_source", "data_source"),
)

_PARTY_PROFILE_DATE_FIELDS = (
	("custom_gst_registration_date", "registration_date"),
	("custom_gst_cancellation_date", "cancellation_date"),
)


def _sync_party_gst_fields(doc, prof) -> None:
	"""Copy linked GST Business Profile attributes across native ERPNext tabs onto party doc."""
	doc.set("gst_intelligence_profile", prof.name)
	doc.set("gst_verification_status", prof.verification_status)
	doc.set("gst_registration_status", prof.registration_status)
	doc.set("gst_compliance_score", flt(prof.latest_compliance_score))
	doc.set("gst_compliance_grade", prof.latest_compliance_grade or "Insufficient Data")
	doc.set("gst_on_time_pct", flt(prof.on_time_filing_pct))
	doc.set("gst_last_verified", prof.last_verified_on)

	for doc_field, prof_field in _PARTY_PROFILE_TEXT_FIELDS:
		if hasattr(doc, doc_field):
			doc.set(doc_field, prof.get(prof_field) or "")
	for doc_field, prof_field in _PARTY_PROFILE_DATE_FIELDS:
		if hasattr(doc, doc_field):
			doc.set(doc_field, prof.get(prof_field) or None)
	if hasattr(doc, "custom_gst_gstr1_score"):
		doc.set("custom_gst_gstr1_score", flt(prof.latest_gstr1_score))
	if hasattr(doc, "custom_gst_gstr3b_score"):
		doc.set("custom_gst_gstr3b_score", flt(prof.latest_gstr3b_score))
	if hasattr(doc, "custom_gst_periods_evaluated"):
		doc.set("custom_gst_periods_evaluated", cint(prof.periods_evaluated))


def on_party_validate(doc, method=None):
	"""Validate GSTIN format/checksum and sync GST Business Profile fields directly onto doc."""
	gstin = normalize_gstin(doc.get("gstin"))
	if not gstin:
		clear_fields = [
			"gst_intelligence_profile",
			"gst_verification_status",
			"gst_registration_status",
			"gst_compliance_grade",
			"gst_last_verified",
			*(df for df, _ in _PARTY_PROFILE_TEXT_FIELDS),
			*(df for df, _ in _PARTY_PROFILE_DATE_FIELDS),
		]
		for f in clear_fields:
			if hasattr(doc, f):
				doc.set(f, None)
		for f in ("gst_compliance_score", "gst_on_time_pct", "custom_gst_gstr1_score", "custom_gst_gstr3b_score"):
			if hasattr(doc, f):
				doc.set(f, 0.0)
		if hasattr(doc, "custom_gst_periods_evaluated"):
			doc.set("custom_gst_periods_evaluated", 0)
		return

	doc.gstin = gstin
	parsed = validate_gstin(gstin)
	if not parsed["valid"]:
		frappe.throw(_(parsed["error"]), frappe.ValidationError)

	try:
		if not frappe.db.exists("GST Business Profile", gstin):
			frappe.get_doc(
				{
					"doctype": "GST Business Profile",
					"gstin": gstin,
					"pan": parsed["pan"],
					"state_code": parsed["state_code"],
					"state_name": parsed["state_name"],
					"entity_type_code": parsed["entity_type_code"],
					"constitution": parsed["constitution_hint"],
					"verification_status": "Locally Derived",
					"data_source": "Local GSTIN Parser",
					"last_verified_on": frappe.utils.now_datetime(),
				}
			).insert(ignore_permissions=True)

		prof = frappe.get_doc("GST Business Profile", gstin)
		_sync_party_gst_fields(doc, prof)
	except Exception:
		# Never break Supplier or Customer creation if an external lookup fails
		frappe.log_error(frappe.get_traceback(), f"GST Intelligence on_party_validate warning: {gstin}")


_TRANSACTION_PARTY_MAP = {
	"Sales Order": ("Customer", "customer"),
	"Delivery Note": ("Customer", "customer"),
	"Sales Invoice": ("Customer", "customer"),
	"Purchase Order": ("Supplier", "supplier"),
	"Purchase Receipt": ("Supplier", "supplier"),
	"Purchase Invoice": ("Supplier", "supplier"),
}


def sync_transaction_party_gst_names(doc, method=None):
	"""Populate custom_gst_legal_name and custom_gst_trade_name on commercial documents from Party / Profile."""
	mapping = _TRANSACTION_PARTY_MAP.get(doc.doctype)
	if not mapping:
		return
	if not hasattr(doc, "custom_gst_legal_name") and not hasattr(doc, "custom_gst_trade_name"):
		return

	party_doctype, party_field = mapping
	party_name = doc.get(party_field)
	if not party_name:
		if hasattr(doc, "custom_gst_legal_name"):
			doc.set("custom_gst_legal_name", None)
		if hasattr(doc, "custom_gst_trade_name"):
			doc.set("custom_gst_trade_name", None)
		return

	party_row = frappe.db.get_value(
		party_doctype,
		party_name,
		["custom_gst_legal_name", "custom_gst_trade_name", "gst_intelligence_profile", "gstin"],
		as_dict=True,
	) or {}

	legal_name = party_row.get("custom_gst_legal_name") or ""
	trade_name = party_row.get("custom_gst_trade_name") or ""

	if (not legal_name or not trade_name) and (party_row.get("gst_intelligence_profile") or party_row.get("gstin")):
		profile_name = party_row.get("gst_intelligence_profile") or normalize_gstin(party_row.get("gstin"))
		if profile_name and frappe.db.exists("GST Business Profile", profile_name):
			prof_names = frappe.db.get_value(
				"GST Business Profile",
				profile_name,
				["legal_name", "trade_name"],
				as_dict=True,
			) or {}
			legal_name = legal_name or prof_names.get("legal_name") or ""
			trade_name = trade_name or prof_names.get("trade_name") or ""

	if hasattr(doc, "custom_gst_legal_name"):
		doc.set("custom_gst_legal_name", legal_name or None)
	if hasattr(doc, "custom_gst_trade_name"):
		doc.set("custom_gst_trade_name", trade_name or None)
