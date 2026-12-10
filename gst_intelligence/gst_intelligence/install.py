"""Installation and migration hooks for GST Intelligence (Custom Fields & Default Provider)."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def after_install():
	after_migrate()


def after_migrate():
	ensure_party_custom_fields()
	ensure_default_provider_and_settings()


def ensure_party_custom_fields():
	"""Add GST Intelligence tab and summary fields to Supplier and Customer via Custom Fields."""
	def _build_fields(tab_insert_after: str) -> list[dict]:
		return [
			{
				"fieldname": "gst_intelligence_tab",
				"label": "GST Intelligence",
				"fieldtype": "Tab Break",
				"insert_after": tab_insert_after,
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
				"fieldname": "gst_intel_col_break",
				"fieldtype": "Column Break",
				"insert_after": "gst_registration_status",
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
				"fieldname": "gst_last_verified",
				"label": "Last Verified On",
				"fieldtype": "Datetime",
				"insert_after": "gst_on_time_pct",
				"read_only": 1,
			},
		]

	sup_anchor = "is_reverse_charge_applicable" if frappe.db.exists("Custom Field", {"dt": "Supplier", "fieldname": "is_reverse_charge_applicable"}) else "pan"
	cust_anchor = "gst_category" if frappe.db.exists("Custom Field", {"dt": "Customer", "fieldname": "gst_category"}) else "pan"
	create_custom_fields(
		{"Supplier": _build_fields(sup_anchor), "Customer": _build_fields(cust_anchor)},
		update=True,
	)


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
