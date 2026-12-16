import unittest
from unittest.mock import MagicMock, patch

import frappe
import requests

from gst_intelligence.due_dates import evaluate_filing_punctuality, get_statutory_due_date
from gst_intelligence.importer import import_return_history
from gst_intelligence.providers import _validate_safe_url, lookup_gstin
from gst_intelligence.scoring import assign_grade, calculate_compliance_score
from gst_intelligence.validator import compute_gstin_checksum, validate_gstin


def _make_gstin(prefix14: str) -> str:
	return prefix14 + compute_gstin_checksum(prefix14)


class TestGSTIntelligence(unittest.TestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.valid_gstin = _make_gstin("27AAACR5055K1Z")
		self.qrmp_gstin = _make_gstin("07AABCU9603R1Z")
		settings = frappe.get_single("GST Intelligence Settings")
		settings.default_provider = "Local GSTIN Parser"
		settings.save(ignore_permissions=True)

	def tearDown(self):
		frappe.db.rollback()

	def test_valid_and_invalid_gstin_and_checksum(self):
		res = validate_gstin(self.valid_gstin)
		self.assertTrue(res["valid"])
		self.assertEqual(res["pan"], "AAACR5055K")
		self.assertEqual(res["state_code"], "27")
		self.assertEqual(res["state_name"], "Maharashtra")
		self.assertEqual(res["entity_type_code"], "C")

		# Bad checksum
		bad_check = self.valid_gstin[:14] + ("0" if self.valid_gstin[14] != "0" else "1")
		self.assertFalse(validate_gstin(bad_check)["valid"])
		# Bad length / format
		self.assertFalse(validate_gstin("12345")["valid"])
		self.assertFalse(validate_gstin("98AAACR5055K1Z1")["valid"])

	def test_due_dates_monthly_and_qrmp_and_extensions(self):
		self.assertEqual(str(get_statutory_due_date("GSTR-1", "2026-03", "Monthly", "27")), "2026-04-11")
		self.assertEqual(str(get_statutory_due_date("GSTR-3B", "2026-03", "Monthly", "27")), "2026-04-20")
		self.assertEqual(str(get_statutory_due_date("GSTR-1", "2026-Q1", "QRMP", "27")), "2026-04-13")
		self.assertEqual(str(get_statutory_due_date("GSTR-3B", "2026-Q1", "QRMP", "27")), "2026-04-22")
		self.assertEqual(str(get_statutory_due_date("GSTR-3B", "2026-Q1", "QRMP", "07")), "2026-04-24")

		# Extended due date prevents false late penalty
		ev = evaluate_filing_punctuality("2026-04-23", "2026-04-20", extended_due_date="2026-04-25")
		self.assertEqual(ev["status"], "Filed")
		self.assertEqual(ev["days_delayed"], 0)
		self.assertEqual(ev["is_on_time"], 1)

		# Late filing
		late = evaluate_filing_punctuality("2026-04-26", "2026-04-20")
		self.assertEqual(late["days_delayed"], 6)
		self.assertEqual(late["is_on_time"], 0)

		# Not yet due vs Overdue
		not_due = evaluate_filing_punctuality(None, "2026-04-20", as_of_date="2026-04-15")
		self.assertEqual(not_due["status"], "Not Yet Due")
		overdue = evaluate_filing_punctuality(None, "2026-04-20", as_of_date="2026-04-25")
		self.assertEqual(overdue["status"], "Overdue")
		self.assertEqual(overdue["days_delayed"], 5)

	def test_ssrf_url_validation(self):
		with self.assertRaises(frappe.ValidationError):
			_validate_safe_url("http://169.254.169.254/latest/meta-data/")
		with self.assertRaises(frappe.ValidationError):
			_validate_safe_url("ftp://example.invalid/gst")

	def test_provider_lookup_cache_timeout_and_captcha_failure(self):
		# Ensure provider doc
		if not frappe.db.exists("GST Data Provider", "Test HTTP Provider"):
			frappe.get_doc(
				{
					"doctype": "GST Data Provider",
					"provider_name": "Test HTTP Provider",
					"provider_type": "Private HTTP Provider",
					"enabled": 1,
					"is_default": 0,
					"base_url": "http://127.0.0.1:9999",
					"timeout_seconds": 2,
					"max_retries": 0,
				}
			).insert(ignore_permissions=True)
		settings = frappe.get_single("GST Intelligence Settings")
		settings.default_provider = "Test HTTP Provider"
		settings.save(ignore_permissions=True)

		mock_ok = MagicMock(status_code=200)
		mock_ok.json.return_value = {
			"gstin": self.valid_gstin,
			"lgnm": "TEST APPAREL PVT LTD",
			"tradeNam": "TEST APPAREL",
			"sts": "Active",
			"ctb": "Private Limited Company",
			"rgdt": "01/07/2017",
			"pradr": {"adr": "123 Textile Market, Mumbai, Maharashtra"},
			"nba": ["Wholesale Business"],
		}
		with patch("gst_intelligence.providers.requests.get", return_value=mock_ok) as mocked_get:
			prof = lookup_gstin(self.valid_gstin, force_refresh=True)
			self.assertEqual(prof["legal_name"], "TEST APPAREL PVT LTD")
			self.assertEqual(prof["verification_status"], "Verified")
			self.assertEqual(mocked_get.call_count, 1)

			# Cached hit should NOT call requests.get again
			cached = lookup_gstin(self.valid_gstin, force_refresh=False)
			self.assertEqual(cached["legal_name"], "TEST APPAREL PVT LTD")
			self.assertEqual(mocked_get.call_count, 1)

		# Timeout handling: must degrade gracefully to Locally Derived and log Timeout
		with patch("gst_intelligence.providers.requests.get", side_effect=requests.Timeout("timed out")):
			prof_t = lookup_gstin(self.qrmp_gstin, force_refresh=True)
			self.assertEqual(prof_t["verification_status"], "Locally Derived")
			last_log = frappe.get_all(
				"GST Verification Log",
				filters={"gstin": self.qrmp_gstin},
				fields=["status"],
				order_by="creation desc",
				limit=1,
			)
			self.assertEqual(last_log[0]["status"], "Timeout")

		# CAPTCHA failure handling
		mock_captcha = MagicMock(status_code=200)
		mock_captcha.json.return_value = {"error": "CAPTCHA verification failed"}
		with patch("gst_intelligence.providers.requests.get", return_value=mock_captcha):
			lookup_gstin(self.qrmp_gstin, force_refresh=True)
			last_log = frappe.get_all(
				"GST Verification Log",
				filters={"gstin": self.qrmp_gstin},
				fields=["status"],
				order_by="creation desc",
				limit=1,
			)
			self.assertEqual(last_log[0]["status"], "CAPTCHA Failed")

	def test_supplier_and_customer_share_profile_and_preserve_manual_data(self):
		from gst_intelligence.api import apply_gst_profile_to_party

		lookup_gstin(self.valid_gstin, force_refresh=True)
		frappe.db.set_value(
			"GST Business Profile",
			self.valid_gstin,
			{
				"legal_name": "SHARED TEXTILES LLP",
				"trade_name": "SHARED TEXTILES",
				"principal_address": "Plot 42, MIDC, Pune",
				"registration_status": "Active",
				"verification_status": "Verified",
			},
		)

		sup_group = frappe.db.get_value("Supplier Group", {"is_group": 0}, "name") or "Raw Material"
		cust_group = frappe.db.get_value("Customer Group", {"is_group": 0}, "name") or "Commercial"
		territory = frappe.db.get_value("Territory", {"is_group": 0}, "name") or "All Territories"
		sup = frappe.get_doc({"doctype": "Supplier", "supplier_name": "Manual Supplier Name", "supplier_group": sup_group}).insert()
		cust = frappe.get_doc({"doctype": "Customer", "customer_name": "Manual Customer Name", "customer_group": cust_group, "territory": territory}).insert()

		# Apply without overwrite -> manual names preserved, shared GST Business Profile linked
		apply_gst_profile_to_party("Supplier", sup.name, self.valid_gstin, overwrite_existing=0)
		apply_gst_profile_to_party("Customer", cust.name, self.valid_gstin, overwrite_existing=0)

		sup.reload()
		cust.reload()
		self.assertEqual(sup.supplier_name, "Manual Supplier Name")
		self.assertEqual(cust.customer_name, "Manual Customer Name")
		self.assertEqual(sup.gst_intelligence_profile, self.valid_gstin)
		self.assertEqual(cust.gst_intelligence_profile, self.valid_gstin)
		self.assertEqual(frappe.db.count("GST Business Profile", {"gstin": self.valid_gstin}), 1)

		# Re-applying does not duplicate Address
		res1 = apply_gst_profile_to_party("Supplier", sup.name, self.valid_gstin, overwrite_existing=0)
		res2 = apply_gst_profile_to_party("Supplier", sup.name, self.valid_gstin, overwrite_existing=0)
		self.assertEqual(res1["address"], res2["address"])

	def test_import_and_compliance_scoring_engine(self):
		lookup_gstin(self.valid_gstin, force_refresh=True)
		frappe.db.set_value(
			"GST Business Profile",
			self.valid_gstin,
			{"registration_status": "Active", "verification_status": "Verified", "registration_date": "2024-01-01"},
		)

		# Insufficient history (< 3 periods)
		score_init = calculate_compliance_score(self.valid_gstin, window_months=12)
		self.assertEqual(score_init["insufficient_history"], 1)
		self.assertEqual(score_init["compliance_grade"], "Insufficient Data")

		# Import 6 on-time returns + 1 Unavailable period (must not penalize Unavailable!)
		csv_data = "\n".join([
			"return_type,return_period,filing_frequency,actual_filing_date,status",
			"GSTR-1,2026-09,Monthly,2026-10-10,Filed",
			"GSTR-3B,2026-09,Monthly,2026-10-19,Filed",
			"GSTR-1,2026-10,Monthly,2026-11-11,Filed",
			"GSTR-3B,2026-10,Monthly,2026-11-20,Filed",
			"GSTR-1,2026-11,Monthly,2026-12-05,Filed",
			"GSTR-3B,2026-11,Monthly,2026-12-08,Filed",
			"GSTR-1,2026-08,Monthly,,Unavailable",
		])
		res = import_return_history(self.valid_gstin, csv_data, file_format="csv")
		self.assertEqual(res["imported"], 7)
		s = res["score"]
		self.assertEqual(s["insufficient_history"], 0)
		self.assertEqual(s["unavailable_periods"], 1)
		self.assertEqual(s["total_score"], 100.0)
		self.assertEqual(s["compliance_grade"], "A - Excellent")
		self.assertEqual(assign_grade(85.0), "B - Very Good")
		self.assertEqual(assign_grade(35.0), "F - Very Poor")

	def test_manual_verification_challenge_flow_and_malformed_json(self):
		from gst_intelligence.api import fetch_gst_details, submit_manual_verification

		if not frappe.db.exists("GST Data Provider", "Test Challenge Provider"):
			frappe.get_doc(
				{
					"doctype": "GST Data Provider",
					"provider_name": "Test Challenge Provider",
					"provider_type": "Private HTTP Provider",
					"enabled": 1,
					"is_default": 0,
					"base_url": "http://127.0.0.1:9998",
					"timeout_seconds": 2,
					"max_retries": 0,
				}
			).insert(ignore_permissions=True)
		settings = frappe.get_single("GST Intelligence Settings")
		settings.default_provider = "Test Challenge Provider"
		settings.save(ignore_permissions=True)

		# 1. Challenge returned -> no profile persisted yet
		mock_challenge = MagicMock(status_code=200)
		mock_challenge.json.return_value = {
			"challenge_required": True,
			"session_id": "sess-123",
			"captcha_image": "data:image/png;base64,iVBORw0KGgo=",
		}
		with patch("gst_intelligence.providers.requests.get", return_value=mock_challenge):
			res = fetch_gst_details(self.valid_gstin, force_refresh=1)
			self.assertTrue(res.get("challenge_required"))
			self.assertEqual(res.get("session_id"), "sess-123")
			self.assertFalse(frappe.db.exists("GST Business Profile", self.valid_gstin))

		# 2. Expired session
		mock_expired = MagicMock(status_code=410)
		mock_expired.json.return_value = {"session_expired": True, "error": "Session expired"}
		with patch("gst_intelligence.providers.requests.post", return_value=mock_expired):
			exp_res = submit_manual_verification(self.valid_gstin, "sess-123", "123456")
			self.assertFalse(exp_res["verified"])
			self.assertTrue(exp_res["session_expired"])

		# 3. Valid manual answer -> profile persisted and scored
		mock_ok = MagicMock(status_code=200)
		mock_ok.json.return_value = {
			"gstin": self.valid_gstin,
			"lgnm": "VERIFIED MANUAL PVT LTD",
			"sts": "Active",
			"rgdt": "01/07/2017",
		}
		with patch("gst_intelligence.providers.requests.post", return_value=mock_ok):
			ok_res = submit_manual_verification(self.valid_gstin, "sess-123", "654321")
			self.assertTrue(ok_res["verified"])
			self.assertEqual(ok_res["profile"]["legal_name"], "VERIFIED MANUAL PVT LTD")
			self.assertEqual(ok_res["profile"]["verification_status"], "Verified")

		# 4. Malformed JSON from provider degrades gracefully
		mock_bad_json = MagicMock(status_code=200)
		mock_bad_json.json.side_effect = ValueError("No JSON")
		with patch("gst_intelligence.providers.requests.get", return_value=mock_bad_json):
			fallback = lookup_gstin(self.qrmp_gstin, force_refresh=True)
			self.assertEqual(fallback["verification_status"], "Locally Derived")

	def test_cancelled_registration_late_missing_and_windows(self):
		lookup_gstin(self.valid_gstin, force_refresh=True)
		frappe.db.set_value(
			"GST Business Profile",
			self.valid_gstin,
			{"registration_status": "Cancelled", "verification_status": "Verified", "registration_date": "2024-01-01"},
		)
		csv_data = "\n".join([
			"return_type,return_period,filing_frequency,actual_filing_date,status",
			"GSTR-1,2026-09,Monthly,2026-10-25,Filed",
			"GSTR-3B,2026-09,Monthly,2026-11-05,Filed",
			"GSTR-1,2026-10,Monthly,,Missing",
			"GSTR-3B,2026-10,Monthly,,Missing",
		])
		import_return_history(self.valid_gstin, csv_data, file_format="csv")
		for w in (6, 12, 24, 36):
			sc = calculate_compliance_score(self.valid_gstin, window_months=w, persist=False)
			self.assertEqual(sc["assessment_window_months"], w)
			self.assertEqual(sc["missing_returns"], 2)
			self.assertEqual(sc["returns_late"], 2)
			self.assertLess(sc["total_score"], 40.0)
			self.assertEqual(sc["compliance_grade"], "F - Very Poor")

	def test_gst_portal_manual_captcha_provider_and_efiled_list(self):
		from gst_intelligence.api import fetch_gst_details, submit_manual_verification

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
				}
			).insert(ignore_permissions=True)
		settings = frappe.get_single("GST Intelligence Settings")
		settings.default_provider = "GST Portal (Manual CAPTCHA)"
		settings.save(ignore_permissions=True)

		mock_session = MagicMock()
		mock_session.cookies.get_dict.return_value = {"JSESSIONID": "abc"}
		mock_cap = MagicMock(status_code=200, content=b"\x89PNG\r\n", headers={"Content-Type": "image/png"})
		mock_tp = MagicMock(status_code=200)
		mock_tp.json.return_value = {
			"gstin": self.valid_gstin,
			"lgnm": "PORTAL TEXTILES PVT LTD",
			"tradeNam": "PORTAL TEXTILES",
			"sts": "Active",
			"ctb": "Private Limited Company",
			"rgdt": "01/07/2017",
			"pradr": {"adr": "88 Ring Road, Gurugram, Haryana"},
		}
		mock_ret = MagicMock(status_code=200)
		mock_ret.json.return_value = {
			"EFiledlist": [
				{"rtntype": "GSTR1", "ret_prd": "092026", "dof": "10/10/2026"},
				{"rtntype": "GSTR3B", "ret_prd": "092026", "dof": "19/10/2026"},
				{"rtntype": "GSTR1", "ret_prd": "102026", "dof": "11/11/2026"},
			]
		}
		mock_session.get.side_effect = [MagicMock(status_code=200), mock_cap]
		mock_session.post.side_effect = [mock_tp, mock_ret]

		with patch("gst_intelligence.providers.requests.Session", return_value=mock_session):
			ch = fetch_gst_details(self.valid_gstin, force_refresh=1)
			self.assertTrue(ch.get("challenge_required"))
			self.assertTrue(ch.get("captcha_image", "").startswith("data:image/png;base64,"))

			res = submit_manual_verification(self.valid_gstin, ch["session_id"], "123456")
			self.assertTrue(res["verified"])
			self.assertEqual(res["profile"]["legal_name"], "PORTAL TEXTILES PVT LTD")
			self.assertEqual(res["score"]["returns_filed"], 3)
			self.assertEqual(res["score"]["compliance_grade"], "A - Excellent")

	def test_legal_and_trade_name_saved_to_party_and_propagated_to_transactions(self):
		from gst_intelligence.api import (
			apply_gst_profile_to_party,
			on_party_validate,
			sync_transaction_party_gst_names,
		)

		gstin_sup = _make_gstin("27AABCT9001A1Z")
		gstin_cust = _make_gstin("29AABCT9002B1Z")

		for gstin, legal, trade in [
			(gstin_sup, "SYNTHETIC MILLS LEGAL PVT LTD", "SYNTHETIC MILLS TRADE"),
			(gstin_cust, "SYNTHETIC RETAIL LEGAL LLP", "SYNTHETIC RETAIL TRADE"),
		]:
			if frappe.db.exists("GST Business Profile", gstin):
				prof = frappe.get_doc("GST Business Profile", gstin)
			else:
				prof = frappe.get_doc({"doctype": "GST Business Profile", "gstin": gstin})
			prof.legal_name = legal
			prof.trade_name = trade
			prof.constitution = "Private Limited Company"
			prof.taxpayer_type = "Regular"
			prof.state_name = "Maharashtra" if gstin == gstin_sup else "Karnataka"
			prof.principal_address = "100 Synthetic Industrial Area"
			prof.registration_status = "Active"
			prof.verification_status = "Verified"
			prof.save(ignore_permissions=True)

		supplier_group = frappe.db.get_value("Supplier Group", {"is_group": 0}, "name") or "Raw Material"
		customer_group = frappe.db.get_value("Customer Group", {"is_group": 0}, "name") or "Commercial"
		territory = frappe.db.get_value("Territory", {"is_group": 0}, "name") or "India"

		sup = frappe.get_doc(
			{
				"doctype": "Supplier",
				"supplier_name": "Test Synthetic Supplier Name",
				"supplier_group": supplier_group,
				"gstin": gstin_sup,
			}
		).insert(ignore_permissions=True)

		apply_gst_profile_to_party("Supplier", sup.name, gstin_sup, overwrite_existing=0)
		sup.reload()
		self.assertEqual(sup.custom_gst_legal_name, "SYNTHETIC MILLS LEGAL PVT LTD")
		self.assertEqual(sup.custom_gst_trade_name, "SYNTHETIC MILLS TRADE")
		self.assertEqual(sup.custom_gst_constitution, "Private Limited Company")
		self.assertEqual(sup.custom_gst_taxpayer_type, "Regular")
		self.assertEqual(sup.custom_gst_state_name, "Maharashtra")
		self.assertEqual(sup.custom_gst_principal_address, "100 Synthetic Industrial Area")

		cust = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": "Test Synthetic Customer Name",
				"customer_group": customer_group,
				"territory": territory,
				"gstin": gstin_cust,
			}
		).insert(ignore_permissions=True)

		apply_gst_profile_to_party("Customer", cust.name, gstin_cust, overwrite_existing=1)
		cust.reload()
		self.assertEqual(cust.customer_name, "SYNTHETIC RETAIL TRADE")
		self.assertEqual(cust.custom_gst_legal_name, "SYNTHETIC RETAIL LEGAL LLP")
		self.assertEqual(cust.custom_gst_trade_name, "SYNTHETIC RETAIL TRADE")

		# Verify propagation to Sales Invoice, Sales Order, Delivery Note
		for dt in ("Sales Invoice", "Sales Order", "Delivery Note"):
			tx = frappe.get_doc({"doctype": dt, "customer": cust.name})
			sync_transaction_party_gst_names(tx)
			self.assertEqual(tx.custom_gst_legal_name, "SYNTHETIC RETAIL LEGAL LLP")
			self.assertEqual(tx.custom_gst_trade_name, "SYNTHETIC RETAIL TRADE")

		# Verify propagation to Purchase Invoice, Purchase Order, Purchase Receipt
		for dt in ("Purchase Invoice", "Purchase Order", "Purchase Receipt"):
			tx = frappe.get_doc({"doctype": dt, "supplier": sup.name})
			sync_transaction_party_gst_names(tx)
			self.assertEqual(tx.custom_gst_legal_name, "SYNTHETIC MILLS LEGAL PVT LTD")
			self.assertEqual(tx.custom_gst_trade_name, "SYNTHETIC MILLS TRADE")

		# Verify clearing GSTIN clears custom_gst_legal_name & custom_gst_trade_name
		sup.gstin = ""
		on_party_validate(sup)
		self.assertIsNone(sup.custom_gst_legal_name)
		self.assertIsNone(sup.custom_gst_trade_name)
