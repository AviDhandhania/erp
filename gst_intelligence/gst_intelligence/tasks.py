"""Scheduled background tasks for GST Intelligence."""

import frappe
from frappe.utils import add_to_date, cint, now_datetime

from gst_intelligence.providers import lookup_gstin
from gst_intelligence.scoring import calculate_compliance_score


def refresh_stale_profiles_and_scores(batch_limit: int = 20):
	"""Daily job to refresh stale GST Business Profiles and recalculate compliance scores."""
	settings = frappe.get_single("GST Intelligence Settings")
	if not cint(getattr(settings, "auto_refresh_enabled", 1)):
		return

	ttl_hours = cint(getattr(settings, "cache_ttl_hours", 168)) or 168
	window_months = cint(getattr(settings, "scoring_window_months", 12)) or 12
	cutoff = add_to_date(now_datetime(), hours=-ttl_hours)

	stale_gstins = frappe.get_all(
		"GST Business Profile",
		filters={"last_verified_on": ["<", cutoff]},
		pluck="name",
		limit=cint(batch_limit) or 20,
	)

	for gstin in stale_gstins:
		try:
			lookup_gstin(gstin, force_refresh=True)
			calculate_compliance_score(gstin, window_months=window_months)
		except Exception:
			frappe.log_error(frappe.get_traceback(), f"GST Intelligence Refresh Failed: {gstin}")
