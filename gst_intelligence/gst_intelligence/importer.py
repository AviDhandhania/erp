"""Authorized CSV / JSON importer for GSTR-1 and GSTR-3B return filing history."""

import csv
import io
import json

import frappe
from frappe.utils import now_datetime

from gst_intelligence.due_dates import evaluate_filing_punctuality, get_statutory_due_date
from gst_intelligence.providers import lookup_gstin
from gst_intelligence.scoring import calculate_compliance_score
from gst_intelligence.validator import validate_gstin


def _parse_rows(content: str, file_format: str) -> list[dict]:
	fmt = (file_format or "csv").strip().lower()
	if fmt == "json":
		data = json.loads(content)
		if isinstance(data, dict):
			data = data.get("records") or data.get("data") or [data]
		if not isinstance(data, list):
			frappe.throw(frappe._("JSON import must be a list of filing records."))
		return data

	reader = csv.DictReader(io.StringIO(content.strip()))
	return [dict(row) for row in reader]


def import_return_history(gstin: str, content: str, file_format: str = "csv", data_source: str = "Authorized Portal Export") -> dict:
	"""Import GSTR-1 / GSTR-3B filing records from CSV or JSON and recalculate compliance scores."""
	parsed = validate_gstin(gstin)
	if not parsed["valid"]:
		frappe.throw(frappe._(parsed["error"]), frappe.ValidationError)

	clean_gstin = parsed["gstin"]
	if not frappe.db.exists("GST Business Profile", clean_gstin):
		lookup_gstin(clean_gstin)

	rows = _parse_rows(content, file_format)
	imported = 0
	skipped = 0

	for row in rows:
		rtype = (row.get("return_type") or row.get("rt") or "").strip().upper()
		period = (row.get("return_period") or row.get("period") or row.get("ret_prd") or "").strip().upper()
		if rtype not in ("GSTR-1", "GSTR-3B") or not period:
			skipped += 1
			continue

		freq = (row.get("filing_frequency") or row.get("frequency") or "Monthly").strip()
		if freq.upper() not in ("MONTHLY", "QRMP"):
			freq = "Monthly"
		else:
			freq = "QRMP" if freq.upper() == "QRMP" else "Monthly"

		actual_date = (row.get("actual_filing_date") or row.get("dof") or row.get("filing_date") or "").strip() or None
		ext_date = (row.get("extended_due_date") or "").strip() or None
		stat_date = (row.get("statutory_due_date") or "").strip() or get_statutory_due_date(
			rtype, period, freq, parsed["state_code"]
		)

		explicit_status = (row.get("status") or "").strip()
		if explicit_status in ("Unavailable", "Missing", "Not Yet Due"):
			eval_res = {
				"applicable_due_date": ext_date or stat_date,
				"status": explicit_status,
				"days_delayed": 0,
				"is_on_time": 0,
			}
		else:
			eval_res = evaluate_filing_punctuality(actual_date, stat_date, ext_date)

		existing = frappe.db.exists(
			"GST Return Filing Record",
			{"gstin": clean_gstin, "return_type": rtype, "return_period": period},
		)
		payload = {
			"gstin": clean_gstin,
			"return_type": rtype,
			"return_period": period,
			"filing_frequency": freq,
			"statutory_due_date": stat_date,
			"extended_due_date": ext_date,
			"applicable_due_date": eval_res["applicable_due_date"],
			"actual_filing_date": actual_date,
			"status": eval_res["status"],
			"days_delayed": eval_res["days_delayed"],
			"is_on_time": eval_res["is_on_time"],
			"data_source": data_source,
			"imported_on": now_datetime(),
			"raw_record_json": json.dumps(row, default=str),
		}
		if existing:
			doc = frappe.get_doc("GST Return Filing Record", existing)
			doc.update(payload)
			doc.save(ignore_permissions=True)
		else:
			frappe.get_doc({"doctype": "GST Return Filing Record", **payload}).insert(ignore_permissions=True)
		imported += 1

	frappe.get_doc(
		{
			"doctype": "GST Data Import Log",
			"gstin": clean_gstin,
			"import_format": "JSON" if (file_format or "").lower() == "json" else "CSV",
			"status": "Success" if imported and not skipped else ("Partial" if imported else "Failed"),
			"records_imported": imported,
			"records_skipped": skipped,
			"imported_by": frappe.session.user,
			"imported_on": now_datetime(),
			"notes": f"Source: {data_source}",
		}
	).insert(ignore_permissions=True)

	score = calculate_compliance_score(clean_gstin)
	return {"gstin": clean_gstin, "imported": imported, "skipped": skipped, "score": score}
