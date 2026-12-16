"""Installation and migration hooks for GST Intelligence (Custom Fields & Default Provider)."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def after_install():
	after_migrate()


def after_migrate():
	ensure_party_custom_fields()
	ensure_transaction_custom_fields()
	ensure_default_provider_and_settings()
	backfill_existing_party_gst_fields()
	frappe.clear_cache()


def ensure_party_custom_fields():
	"""Add GST Intelligence fields across native ERPNext tabs (Details, Address & Contact, Tax, GST Intelligence)."""
	def _build_fields(party_type: str, tax_anchor: str) -> list[dict]:
		name_anchor = "supplier_name" if party_type == "Supplier" else "customer_name"
		type_anchor = "supplier_type" if party_type == "Supplier" else "customer_type"
		return [
			# --- Details Tab ---
			{
				"fieldname": "custom_gst_legal_name",
				"label": "GST Legal Name",
				"fieldtype": "Data",
				"insert_after": name_anchor,
				"read_only": 1,
				"in_standard_filter": 1,
			},
			{
				"fieldname": "custom_gst_trade_name",
				"label": "GST Trade Name",
				"fieldtype": "Data",
				"insert_after": "custom_gst_legal_name",
				"read_only": 1,
				"in_standard_filter": 1,
			},
			{
				"fieldname": "custom_gst_constitution",
				"label": "Constitution of Business",
				"fieldtype": "Data",
				"insert_after": type_anchor,
				"read_only": 1,
			},
			{
				"fieldname": "custom_gst_nature_of_business",
				"label": "Nature of Business Activities",
				"fieldtype": "Small Text",
				"insert_after": "custom_gst_constitution",
				"read_only": 1,
			},
			# --- Address & Contact Tab ---
			{
				"fieldname": "custom_gst_addresses_sec",
				"label": "GST Registered Places of Business",
				"fieldtype": "Section Break",
				"collapsible": 1,
				"insert_after": "contact_html",
			},
			{
				"fieldname": "custom_gst_principal_address",
				"label": "GST Principal Place of Business",
				"fieldtype": "Small Text",
				"insert_after": "custom_gst_addresses_sec",
				"read_only": 1,
			},
			{
				"fieldname": "custom_gst_additional_addresses",
				"label": "GST Additional Places of Business",
				"fieldtype": "Small Text",
				"insert_after": "custom_gst_principal_address",
				"read_only": 1,
			},
			# --- Tax Tab ---
			{
				"fieldname": "custom_gst_tax_details_sec",
				"label": "GST Registration & Jurisdiction",
				"fieldtype": "Section Break",
				"insert_after": tax_anchor,
			},
			{
				"fieldname": "custom_gst_taxpayer_type",
				"label": "Taxpayer Type",
				"fieldtype": "Data",
				"insert_after": "custom_gst_tax_details_sec",
				"read_only": 1,
			},
			{
				"fieldname": "custom_gst_filing_frequency",
				"label": "Filing Frequency",
				"fieldtype": "Data",
				"insert_after": "custom_gst_taxpayer_type",
				"read_only": 1,
			},
			{
				"fieldname": "custom_gst_einvoice_status",
				"label": "e-Invoice Status",
				"fieldtype": "Data",
				"insert_after": "custom_gst_filing_frequency",
				"read_only": 1,
			},
			{
				"fieldname": "custom_gst_registration_date",
				"label": "Registration Date",
				"fieldtype": "Date",
				"insert_after": "custom_gst_einvoice_status",
				"read_only": 1,
			},
			{
				"fieldname": "custom_gst_cancellation_date",
				"label": "Cancellation Date",
				"fieldtype": "Date",
				"insert_after": "custom_gst_registration_date",
				"read_only": 1,
			},
			{
				"fieldname": "custom_gst_tax_col_break",
				"fieldtype": "Column Break",
				"insert_after": "custom_gst_cancellation_date",
			},
			{
				"fieldname": "custom_gst_state_name",
				"label": "GST State",
				"fieldtype": "Data",
				"insert_after": "custom_gst_tax_col_break",
				"read_only": 1,
			},
			{
				"fieldname": "custom_gst_state_code",
				"label": "GST State Code",
				"fieldtype": "Data",
				"insert_after": "custom_gst_state_name",
				"read_only": 1,
			},
			{
				"fieldname": "custom_gst_centre_jurisdiction",
				"label": "Centre Jurisdiction",
				"fieldtype": "Data",
				"insert_after": "custom_gst_state_code",
				"read_only": 1,
			},
			{
				"fieldname": "custom_gst_state_jurisdiction",
				"label": "State Jurisdiction",
				"fieldtype": "Data",
				"insert_after": "custom_gst_centre_jurisdiction",
				"read_only": 1,
			},
			# --- GST Intelligence Tab ---
			{
				"fieldname": "gst_intelligence_tab",
				"label": "GST Intelligence",
				"fieldtype": "Tab Break",
				"insert_after": "custom_gst_state_jurisdiction",
			},
			{
				"fieldname": "gst_intelligence_summary_html",
				"label": "GST Details Summary",
				"fieldtype": "HTML",
				"insert_after": "gst_intelligence_tab",
			},
			{
				"fieldname": "gst_intelligence_meta_sec",
				"label": "Linked Profile & Sync Metadata",
				"fieldtype": "Section Break",
				"collapsible": 1,
				"insert_after": "gst_intelligence_summary_html",
			},
			{
				"fieldname": "gst_intelligence_profile",
				"label": "GST Business Profile",
				"fieldtype": "Link",
				"options": "GST Business Profile",
				"insert_after": "gst_intelligence_meta_sec",
				"read_only": 1,
			},
			{
				"fieldname": "gst_verification_status",
				"label": "Verification Status",
				"fieldtype": "Data",
				"insert_after": "gst_intelligence_profile",
				"read_only": 1,
			},
			{
				"fieldname": "gst_registration_status",
				"label": "GST Registration Status",
				"fieldtype": "Data",
				"insert_after": "gst_verification_status",
				"read_only": 1,
			},
			{
				"fieldname": "custom_gst_data_source",
				"label": "Data Source",
				"fieldtype": "Data",
				"insert_after": "gst_registration_status",
				"read_only": 1,
			},
			{
				"fieldname": "gst_intel_col_break",
				"fieldtype": "Column Break",
				"insert_after": "custom_gst_data_source",
			},
			{
				"fieldname": "gst_compliance_score",
				"label": "GST Compliance Score",
				"fieldtype": "Float",
				"precision": "2",
				"insert_after": "gst_intel_col_break",
				"read_only": 1,
			},
			{
				"fieldname": "gst_compliance_grade",
				"label": "GST Compliance Grade",
				"fieldtype": "Data",
				"insert_after": "gst_compliance_score",
				"read_only": 1,
			},
			{
				"fieldname": "gst_on_time_pct",
				"label": "On-Time Filing %",
				"fieldtype": "Percent",
				"insert_after": "gst_compliance_grade",
				"read_only": 1,
			},
			{
				"fieldname": "custom_gst_gstr1_score",
				"label": "GSTR-1 Score",
				"fieldtype": "Float",
				"precision": "2",
				"insert_after": "gst_on_time_pct",
				"read_only": 1,
			},
			{
				"fieldname": "custom_gst_gstr3b_score",
				"label": "GSTR-3B Score",
				"fieldtype": "Float",
				"precision": "2",
				"insert_after": "custom_gst_gstr1_score",
				"read_only": 1,
			},
			{
				"fieldname": "custom_gst_periods_evaluated",
				"label": "Periods Evaluated",
				"fieldtype": "Int",
				"insert_after": "custom_gst_gstr3b_score",
				"read_only": 1,
			},
			{
				"fieldname": "gst_last_verified",
				"label": "Last Verified On",
				"fieldtype": "Datetime",
				"insert_after": "custom_gst_periods_evaluated",
				"read_only": 1,
			},
		]

	sup_anchor = "is_reverse_charge_applicable" if frappe.db.exists("Custom Field", {"dt": "Supplier", "fieldname": "is_reverse_charge_applicable"}) else "tax_id"
	cust_anchor = "gst_category" if frappe.db.exists("Custom Field", {"dt": "Customer", "fieldname": "gst_category"}) else "tax_id"
	create_custom_fields(
		{"Supplier": _build_fields("Supplier", sup_anchor), "Customer": _build_fields("Customer", cust_anchor)},
		update=True,
	)


def ensure_transaction_custom_fields():
	"""Propagate GST Legal Name and Trade Name onto Sales and Purchase commercial documents."""
	def _build_tx_fields(party_field: str, insert_after: str) -> list[dict]:
		return [
			{
				"fieldname": "custom_gst_legal_name",
				"label": "GST Legal Name",
				"fieldtype": "Data",
				"insert_after": insert_after,
				"fetch_from": f"{party_field}.custom_gst_legal_name",
				"fetch_if_empty": 1,
				"read_only": 1,
			},
			{
				"fieldname": "custom_gst_trade_name",
				"label": "GST Trade Name",
				"fieldtype": "Data",
				"insert_after": "custom_gst_legal_name",
				"fetch_from": f"{party_field}.custom_gst_trade_name",
				"fetch_if_empty": 1,
				"read_only": 1,
			},
		]

	custom_fields = {
		"Sales Order": _build_tx_fields("customer", "customer_name"),
		"Delivery Note": _build_tx_fields("customer", "customer_name"),
		"Sales Invoice": _build_tx_fields("customer", "customer_name"),
		"Purchase Order": _build_tx_fields("supplier", "supplier_name"),
		"Purchase Receipt": _build_tx_fields("supplier", "supplier_name"),
		"Purchase Invoice": _build_tx_fields("supplier", "supplier_name"),
	}
	create_custom_fields(custom_fields, update=True)


def ensure_default_provider_and_settings():
	if not frappe.db.exists("GST Data Provider", "Local GSTIN Parser"):
		frappe.get_doc(
			{
				"doctype": "GST Data Provider",
				"provider_name": "Local GSTIN Parser",
				"provider_type": "Local Parser",
				"enabled": 1,
				"is_default": 1,
				"supports_profile": 1,
				"supports_filing_history": 0,
				"notes": "Offline zero-cost GSTIN Mod-36 validator, PAN & State extractor.",
			}
		).insert(ignore_permissions=True)

	if not frappe.db.exists("GST Data Provider", "GST Portal (Manual CAPTCHA)"):
		frappe.get_doc(
			{
				"doctype": "GST Data Provider",
				"provider_name": "GST Portal (Manual CAPTCHA)",
				"provider_type": "GST Portal (Manual CAPTCHA)",
				"enabled": 1,
				"is_default": 1,
				"supports_profile": 1,
				"supports_filing_history": 1,
				"notes": "Fetches CAPTCHA from services.gst.gov.in for the human operator to solve in Desk.",
			}
		).insert(ignore_permissions=True)

	settings = frappe.get_single("GST Intelligence Settings")
	if not settings.default_provider or settings.default_provider == "Local GSTIN Parser":
		settings.default_provider = "GST Portal (Manual CAPTCHA)"
		settings.save(ignore_permissions=True)


def backfill_existing_party_gst_fields():
	"""Populate new custom_gst_* fields on existing Suppliers/Customers linked to a GST Business Profile."""
	from gst_intelligence.api import _PARTY_PROFILE_DATE_FIELDS, _PARTY_PROFILE_TEXT_FIELDS
	from gst_intelligence.validator import normalize_gstin

	for dt in ("Supplier", "Customer"):
		rows = frappe.get_all(
			dt,
			filters={"gst_intelligence_profile": ["is", "set"]},
			fields=["name", "gstin", "gst_intelligence_profile"],
		)
		for row in rows:
			prof_name = row.get("gst_intelligence_profile") or normalize_gstin(row.get("gstin"))
			if not prof_name or not frappe.db.exists("GST Business Profile", prof_name):
				continue
			prof = frappe.get_doc("GST Business Profile", prof_name)
			updates = {}
			for doc_field, prof_field in _PARTY_PROFILE_TEXT_FIELDS:
				updates[doc_field] = prof.get(prof_field) or ""
			for doc_field, prof_field in _PARTY_PROFILE_DATE_FIELDS:
				updates[doc_field] = prof.get(prof_field) or None
			updates["custom_gst_gstr1_score"] = frappe.utils.flt(prof.latest_gstr1_score)
			updates["custom_gst_gstr3b_score"] = frappe.utils.flt(prof.latest_gstr3b_score)
			updates["custom_gst_periods_evaluated"] = frappe.utils.cint(prof.periods_evaluated)
			frappe.db.set_value(dt, row["name"], updates, update_modified=False)
