"""Transparent, auditable GST Compliance Ranking Engine (0-100 scale, Grades A-F)."""

import datetime
import json

import frappe
from frappe.utils import cint, flt, now_datetime

from gst_intelligence.due_dates import _to_date

GRADE_THRESHOLDS = (
	(90.0, "A - Excellent"),
	(80.0, "B - Very Good"),
	(70.0, "C - Good"),
	(60.0, "D - Average"),
	(40.0, "E - Poor"),
	(0.0, "F - Very Poor"),
)


def assign_grade(score: float, insufficient_history: bool = False) -> str:
	if insufficient_history:
		return "Insufficient Data"
	for threshold, label in GRADE_THRESHOLDS:
		if score >= threshold:
			return label
	return "F - Very Poor"


def _recent_month_periods(window_months: int, as_of: datetime.date, reg_date: datetime.date | None) -> list[str]:
	"""Generate YYYY-MM periods in the trailing window, ignoring periods before registration."""
	periods = []
	y, m = as_of.year, as_of.month
	for _ in range(window_months):
		# Move back 1 month (current month isn't due yet, evaluate completed months)
		m -= 1
		if m == 0:
			m = 12
			y -= 1
		period_end = datetime.date(y, m, 28)
		if reg_date and period_end < reg_date:
			continue
		periods.append(f"{y:04d}-{m:02d}")
	return sorted(periods)


def calculate_compliance_score(
	gstin: str,
	window_months: int = 12,
	as_of_date: datetime.date | str | None = None,
	persist: bool = True,
) -> dict:
	"""Calculate and optionally persist an auditable GST Compliance Score for a GSTIN."""
	clean_gstin = (gstin or "").strip().upper()
	profile = frappe.get_doc("GST Business Profile", clean_gstin)
	as_of = _to_date(as_of_date) if as_of_date else datetime.date.today()
	reg_date = _to_date(profile.registration_date) if profile.registration_date else None
	window_months = cint(window_months) or 12

	records = frappe.get_all(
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
			"is_on_time",
		],
	)

	valid_periods = set(_recent_month_periods(window_months, as_of, reg_date))
	if records:
		# Include QRMP quarters whose year-end falls in the window
		min_year = min((int(p[:4]) for p in valid_periods), default=as_of.year)
		scoped = [
			r for r in records
			if (r.return_period in valid_periods)
			or ("-Q" in (r.return_period or "") and int(r.return_period[:4]) >= min_year)
		]
	else:
		scoped = []

	# Exclude Unavailable and Not Yet Due from penalization
	unavailable_count = sum(1 for r in scoped if r.status == "Unavailable")
	evaluable = [r for r in scoped if r.status in ("Filed", "Missing", "Overdue")]

	g1_eval = [r for r in evaluable if r.return_type == "GSTR-1"]
	g3_eval = [r for r in evaluable if r.return_type == "GSTR-3B"]

	def _on_time_ratio(rows: list) -> float | None:
		if not rows:
			return None
		return sum(1 for r in rows if cint(r.is_on_time) == 1 and r.status == "Filed") / len(rows)

	g1_ratio = _on_time_ratio(g1_eval)
	g3_ratio = _on_time_ratio(g3_eval)

	filed_rows = [r for r in evaluable if r.status == "Filed"]
	missing_rows = [r for r in evaluable if r.status in ("Missing", "Overdue")]
	late_rows = [r for r in filed_rows if cint(r.days_delayed) > 0]
	on_time_rows = [r for r in filed_rows if cint(r.is_on_time) == 1]

	expected_count = len(evaluable)
	filed_count = len(filed_rows)
	missing_count = len(missing_rows)
	on_time_count = len(on_time_rows)
	late_count = len(late_rows)

	avg_delay = round(sum(cint(r.days_delayed) for r in filed_rows) / filed_count, 2) if filed_count else 0.0
	max_delay = max((cint(r.days_delayed) for r in filed_rows), default=0)

	# 1. GSTR-1 on-time filing (25)
	g1_pts = round((g1_ratio if g1_ratio is not None else 0.0) * 25.0, 2)
	# 2. GSTR-3B on-time filing (25)
	g3_pts = round((g3_ratio if g3_ratio is not None else 0.0) * 25.0, 2)
	# 3. Filing consistency (15): ratio of filed returns out of evaluable expected returns
	consistency_ratio = (filed_count / expected_count) if expected_count else 0.0
	consistency_pts = round(consistency_ratio * 15.0, 2)
	# 4. GST registration status (10)
	status_map = {"Active": 10.0, "Suspended": 3.0, "Cancelled": 0.0, "Inactive": 2.0, "Unverified": 5.0}
	reg_status_pts = status_map.get(profile.registration_status or "Unverified", 5.0)
	# 5. Historical missing returns (10)
	missing_ratio = (missing_count / expected_count) if expected_count else 0.0
	missing_pts = round((1.0 - missing_ratio) * 10.0, 2) if expected_count else 0.0
	# 6. Historical filing delays (10): 10 pts at 0 avg delay, tapering linearly to 0 at 30+ days avg delay
	delay_pts = round(max(0.0, 1.0 - (avg_delay / 30.0)) * 10.0, 2) if filed_count else 0.0
	# 7. Profile verification (5)
	prof_pts = 5.0 if profile.verification_status == "Verified" else (2.5 if profile.verification_status == "User Entered" else 1.0)

	insufficient_history = expected_count < 3
	if insufficient_history:
		total_score = round(reg_status_pts + prof_pts, 2)
	else:
		total_score = round(g1_pts + g3_pts + consistency_pts + reg_status_pts + missing_pts + delay_pts + prof_pts, 2)

	grade = assign_grade(total_score, insufficient_history=insufficient_history)
	gstr1_pct_score = round((g1_ratio or 0.0) * 100.0, 2)
	gstr3b_pct_score = round((g3_ratio or 0.0) * 100.0, 2)
	on_time_pct = round((on_time_count / expected_count) * 100.0, 2) if expected_count else 0.0
	consistency_pct = round(consistency_ratio * 100.0, 2)

	deductions = []
	if g1_pts < 25.0:
		deductions.append(f"GSTR-1 Punctuality: {g1_pts}/25.0 (-{round(25.0 - g1_pts, 2)} pts)")
	if g3_pts < 25.0:
		deductions.append(f"GSTR-3B Punctuality: {g3_pts}/25.0 (-{round(25.0 - g3_pts, 2)} pts)")
	if consistency_pts < 15.0:
		deductions.append(f"Filing Consistency: {consistency_pts}/15.0 (-{round(15.0 - consistency_pts, 2)} pts)")
	if reg_status_pts < 10.0:
		deductions.append(f"Registration Status ({profile.registration_status}): {reg_status_pts}/10.0 (-{round(10.0 - reg_status_pts, 2)} pts)")
	if missing_pts < 10.0 and expected_count:
		deductions.append(f"Missing/Overdue Returns: {missing_pts}/10.0 (-{round(10.0 - missing_pts, 2)} pts)")
	if delay_pts < 10.0 and filed_count:
		deductions.append(f"Filing Delays (avg {avg_delay}d): {delay_pts}/10.0 (-{round(10.0 - delay_pts, 2)} pts)")
	if prof_pts < 5.0:
		deductions.append(f"Profile Verification ({profile.verification_status}): {prof_pts}/5.0 (-{round(5.0 - prof_pts, 2)} pts)")

	affected_returns = []
	for r in sorted(late_rows + missing_rows, key=lambda x: (x.return_period or "", x.return_type or ""), reverse=True):
		if r.status == "Filed":
			affected_returns.append(
				f"{r.return_type} {r.return_period}: filed {r.actual_filing_date} vs due {r.applicable_due_date} ({cint(r.days_delayed)}d late)"
			)
		else:
			affected_returns.append(
				f"{r.return_type} {r.return_period}: {r.status} (due {r.applicable_due_date})"
			)

	breakdown = {
		"gstr1_on_time_points": g1_pts,
		"gstr3b_on_time_points": g3_pts,
		"filing_consistency_points": consistency_pts,
		"registration_status_points": reg_status_pts,
		"missing_returns_points": missing_pts,
		"filing_delay_points": delay_pts,
		"profile_verification_points": prof_pts,
		"total_score": total_score,
		"window_months": window_months,
		"periods_evaluated": expected_count,
		"unavailable_periods": unavailable_count,
		"insufficient_history": insufficient_history,
		"deductions": deductions,
		"affected_returns": affected_returns,
	}

	if insufficient_history:
		explanation = (
			f"Insufficient historical filing data ({expected_count} evaluable periods; minimum 3 required). "
			f"Registration status: {profile.registration_status}; unavailable periods: {unavailable_count}."
		)
	else:
		explanation = (
			f"Evaluated {expected_count} return periods over {window_months}M: "
			f"{on_time_count} on-time ({on_time_pct}%), {late_count} late (avg delay {avg_delay}d, max {max_delay}d), "
			f"{missing_count} missing/overdue, {unavailable_count} unavailable (not penalized). "
			f"Registration: {profile.registration_status}. Score: {total_score}/100 ({grade})."
		)

	result = {
		"gstin": clean_gstin,
		"assessment_window_months": window_months,
		"gstr1_score": gstr1_pct_score,
		"gstr3b_score": gstr3b_pct_score,
		"total_score": total_score,
		"compliance_grade": grade,
		"expected_returns": expected_count,
		"returns_filed": filed_count,
		"returns_on_time": on_time_count,
		"returns_late": late_count,
		"missing_returns": missing_count,
		"unavailable_periods": unavailable_count,
		"avg_delay_days": avg_delay,
		"max_delay_days": max_delay,
		"on_time_filing_pct": on_time_pct,
		"filing_consistency_pct": consistency_pct,
		"insufficient_history": 1 if insufficient_history else 0,
		"periods_evaluated": expected_count,
		"breakdown_json": json.dumps(breakdown, indent=2),
		"explanation": explanation,
		"calculated_on": now_datetime(),
	}

	if persist:
		score_doc = frappe.get_doc({"doctype": "GST Compliance Score", **result}).insert(ignore_permissions=True)
		result["name"] = score_doc.name
		frappe.db.set_value(
			"GST Business Profile",
			clean_gstin,
			{
				"latest_compliance_score": total_score,
				"latest_compliance_grade": grade,
				"latest_gstr1_score": gstr1_pct_score,
				"latest_gstr3b_score": gstr3b_pct_score,
				"on_time_filing_pct": on_time_pct,
				"periods_evaluated": expected_count,
				"insufficient_history": 1 if insufficient_history else 0,
			},
			update_modified=False,
		)
		sync_score_to_linked_parties(clean_gstin)

	return result


def sync_score_to_linked_parties(gstin: str):
	"""Update GST Intelligence summary fields on linked Supplier and Customer records."""
	if not frappe.db.exists("GST Business Profile", gstin):
		return
	prof = frappe.get_doc("GST Business Profile", gstin)
	update_vals = {
		"gst_intelligence_profile": prof.name,
		"gst_verification_status": prof.verification_status,
		"gst_registration_status": prof.registration_status,
		"gst_compliance_score": flt(prof.latest_compliance_score),
		"gst_compliance_grade": prof.latest_compliance_grade or "Insufficient Data",
		"gst_on_time_pct": flt(prof.on_time_filing_pct),
		"gst_last_verified": prof.last_verified_on,
	}
	for dt in ("Supplier", "Customer"):
		if not frappe.db.has_column(dt, "gst_intelligence_profile"):
			continue
		for party_name in frappe.get_all(dt, filters={"gstin": gstin}, pluck="name"):
			frappe.db.set_value(dt, party_name, update_vals, update_modified=False)
