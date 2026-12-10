"""Pluggable GSTIN lookup providers, SSRF-safe HTTP client, caching, and verification logging."""

import base64
import ipaddress
import json
import socket
import time
import uuid
from urllib.parse import urlparse

import frappe
import requests
from frappe.utils import add_to_date, cint, get_datetime, now_datetime

from gst_intelligence.validator import validate_gstin

GST_PORTAL_SEARCH_PAGE = "https://services.gst.gov.in/services/searchtp"
GST_PORTAL_CAPTCHA_URL = "https://services.gst.gov.in/services/captcha"
GST_PORTAL_TAXPAYER_API = "https://services.gst.gov.in/services/api/search/taxpayerDetails"
GST_PORTAL_RETURN_API = "https://services.gst.gov.in/services/api/search/taxpayerReturnDetails"
PORTAL_HEADERS = {
	"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
	"Accept": "application/json, text/plain, */*",
	"Referer": "https://services.gst.gov.in/services/searchtp",
	"Origin": "https://services.gst.gov.in",
}


def _validate_safe_url(url: str) -> str:
	"""Validate provider URL to prevent arbitrary external/metadata SSRF requests."""
	parsed = urlparse((url or "").strip())
	if parsed.scheme not in ("http", "https") or not parsed.netloc:
		frappe.throw(frappe._("Invalid provider URL. Only http/https URLs are permitted."))
	host = parsed.hostname or ""
	# Block cloud metadata endpoints explicitly
	if host in ("169.254.169.254", "metadata.google.internal"):
		frappe.throw(frappe._("Blocked unsafe metadata endpoint URL."))
	try:
		resolved = socket.gethostbyname(host)
		ip_obj = ipaddress.ip_address(resolved)
		if ip_obj.is_link_local or ip_obj.is_multicast:
			frappe.throw(frappe._("Blocked unsafe network address in provider URL."))
	except socket.gaierror:
		# Allow configured hostnames that may only resolve in private LXC DNS when actually called
		pass
	return url.strip().rstrip("/")


def _normalize_date(val: str | None) -> str | None:
	if not val or val in ("NA", "Not Applicable", "-"):
		return None
	s = str(val).strip()
	# Handle DD/MM/YYYY from GST portal / GSTPilot
	if "/" in s and len(s) == 10:
		parts = s.split("/")
		if len(parts) == 3 and len(parts[2]) == 4:
			return f"{parts[2]}-{parts[1]}-{parts[0]}"
	return s[:10]


def _normalize_status(val: str | None) -> str:
	s = (val or "").strip().lower()
	if s == "active":
		return "Active"
	if s == "suspended":
		return "Suspended"
	if s == "cancelled":
		return "Cancelled"
	if s == "inactive":
		return "Inactive"
	return "Unverified"


def _normalize_provider_payload(gstin: str, raw: dict, source_name: str, parsed: dict) -> dict:
	"""Normalize GSTPilot-style or standard GST JSON payloads without inventing missing data."""
	pradr = raw.get("pradr") or {}
	principal_addr = pradr.get("adr") if isinstance(pradr, dict) else (raw.get("principal_address") or "")
	adadr = raw.get("adadr") or raw.get("additional_addresses") or []
	if isinstance(adadr, list):
		addr_list = [a.get("adr") if isinstance(a, dict) else str(a) for a in adadr if a]
		additional_str = "\n".join(addr_list)
	else:
		additional_str = str(adadr or "")

	nba = raw.get("nba") or raw.get("nature_of_business") or []
	if isinstance(nba, list):
		nba_str = ", ".join(str(x) for x in nba if x)
	else:
		nba_str = str(nba or "")

	return {
		"gstin": gstin,
		"pan": parsed["pan"],
		"state_code": parsed["state_code"],
		"state_name": parsed["state_name"],
		"entity_type_code": parsed["entity_type_code"],
		"legal_name": raw.get("lgnm") or raw.get("legal_name") or "",
		"trade_name": raw.get("tradeNam") or raw.get("trade_name") or "",
		"registration_status": _normalize_status(raw.get("sts") or raw.get("registration_status")),
		"registration_date": _normalize_date(raw.get("rgdt") or raw.get("registration_date")),
		"cancellation_date": _normalize_date(raw.get("cxdt") or raw.get("cancellation_date")),
		"constitution": raw.get("ctb") or raw.get("constitution") or parsed.get("constitution_hint") or "",
		"taxpayer_type": raw.get("dty") or raw.get("taxpayer_type") or "",
		"einvoice_status": raw.get("einvoiceStatus") or raw.get("einvoice_status") or "",
		"centre_jurisdiction": raw.get("ctj") or raw.get("centre_jurisdiction") or "",
		"state_jurisdiction": raw.get("stj") or raw.get("state_jurisdiction") or "",
		"principal_address": principal_addr or "",
		"additional_addresses": additional_str,
		"nature_of_business": nba_str,
		"verification_status": "Verified" if (raw.get("lgnm") or raw.get("legal_name")) else "Locally Derived",
		"data_source": source_name,
		"raw_response_json": json.dumps(raw, indent=2, default=str),
	}


def _log_verification(gstin: str, provider: str, status: str, http_status: int = 0, duration_ms: int = 0, error: str = ""):
	frappe.get_doc(
		{
			"doctype": "GST Verification Log",
			"gstin": gstin,
			"provider": provider,
			"status": status,
			"http_status": cint(http_status),
			"duration_ms": cint(duration_ms),
			"requested_by": frappe.session.user,
			"requested_on": now_datetime(),
			"error_message": (error or "")[:500],
		}
	).insert(ignore_permissions=True)


def _get_active_provider():
	settings = frappe.get_single("GST Intelligence Settings")
	provider_name = getattr(settings, "default_provider", None)
	if provider_name and frappe.db.exists("GST Data Provider", provider_name):
		p = frappe.get_doc("GST Data Provider", provider_name)
		if p.enabled:
			return p, settings
	default_name = frappe.db.get_value("GST Data Provider", {"enabled": 1, "is_default": 1}, "name")
	if default_name:
		return frappe.get_doc("GST Data Provider", default_name), settings
	return None, settings


def _call_external_provider(provider_doc, gstin: str, timeout_s: int, max_retries: int) -> tuple[dict | None, str, int, str]:
	"""Call a configured private HTTP provider (e.g. self-hosted GSTPilot or GSP proxy) with retries."""
	base_url = _validate_safe_url(provider_doc.base_url)
	url = f"{base_url}/gst/{gstin}"
	headers = {"Accept": "application/json"}
	api_key = provider_doc.get_password("api_key", raise_exception=False) if provider_doc.api_key else None
	if api_key:
		headers["Authorization"] = f"Bearer {api_key}"

	last_err = ""
	last_code = 0
	for attempt in range(max(1, cint(max_retries) + 1)):
		try:
			resp = requests.get(url, headers=headers, timeout=max(2, cint(timeout_s)))
			last_code = resp.status_code
			if resp.status_code == 200:
				try:
					data = resp.json()
				except ValueError:
					return None, "Failed", resp.status_code, "Malformed JSON response from provider"
				if not isinstance(data, dict):
					return None, "Failed", resp.status_code, "Unexpected non-object JSON payload from provider"
				if data.get("challenge_required"):
					return data, "Challenge", resp.status_code, ""
				if data.get("error"):
					msg = str(data.get("error"))
					status = "CAPTCHA Failed" if "captcha" in msg.lower() else "Failed"
					return None, status, resp.status_code, msg
				return data, "Success", resp.status_code, ""
			last_err = f"HTTP {resp.status_code}: {resp.text[:200]}"
		except requests.Timeout:
			last_err = f"Timeout after {timeout_s}s (attempt {attempt + 1})"
		except requests.RequestException as exc:
			last_err = str(exc)
		time.sleep(min(2 ** attempt, 4))

	status = "Timeout" if "timeout" in last_err.lower() else ("CAPTCHA Failed" if "captcha" in last_err.lower() else "Failed")
	return None, status, last_code, last_err


def lookup_gstin(gstin: str, force_refresh: bool = False) -> dict:
	"""Validate GSTIN, check cache, query configured provider if needed, and return normalized profile."""
	parsed = validate_gstin(gstin)
	if not parsed["valid"]:
		frappe.throw(frappe._(parsed["error"]), frappe.ValidationError)

	clean_gstin = parsed["gstin"]
	provider_doc, settings = _get_active_provider()
	ttl_hours = cint(getattr(settings, "cache_ttl_hours", 168)) or 168

	existing_name = frappe.db.exists("GST Business Profile", clean_gstin)
	if existing_name and not force_refresh:
		prof = frappe.get_doc("GST Business Profile", existing_name)
		if prof.verification_status == "Verified" and prof.last_verified_on:
			expiry = add_to_date(get_datetime(prof.last_verified_on), hours=ttl_hours)
			if get_datetime(now_datetime()) < get_datetime(expiry):
				_log_verification(clean_gstin, prof.data_source or "Cache", "Cached")
				return prof.as_dict()

	t0 = time.monotonic()
	normalized = {
		"gstin": clean_gstin,
		"pan": parsed["pan"],
		"state_code": parsed["state_code"],
		"state_name": parsed["state_name"],
		"entity_type_code": parsed["entity_type_code"],
		"constitution": parsed["constitution_hint"],
		"verification_status": "Locally Derived",
		"data_source": "Local GSTIN Parser",
	}
	log_status = "Locally Derived"
	http_status = 0
	err_msg = ""
	provider_label = provider_doc.provider_name if provider_doc else "Local GSTIN Parser"

	if provider_doc and provider_doc.provider_type == "GST Portal (Manual CAPTCHA)":
		return _start_gst_portal_challenge(clean_gstin, provider_label, cint(provider_doc.timeout_seconds or 15))

	if provider_doc and provider_doc.provider_type == "Private HTTP Provider" and provider_doc.base_url:
		timeout_s = cint(provider_doc.timeout_seconds or getattr(settings, "request_timeout_seconds", 15))
		retries = cint(provider_doc.max_retries or getattr(settings, "max_retries", 2))
		raw, status, http_status, err_msg = _call_external_provider(provider_doc, clean_gstin, timeout_s, retries)
		if status == "Challenge" and raw:
			duration_ms = int((time.monotonic() - t0) * 1000)
			_log_verification(clean_gstin, provider_label, "Locally Derived", http_status=http_status, duration_ms=duration_ms, error="Manual verification challenge returned")
			return {
				"challenge_required": True,
				"gstin": clean_gstin,
				"session_id": raw.get("session_id"),
				"captcha_image": raw.get("captcha_image"),
				"provider": provider_label,
			}
		log_status = status
		if raw and status == "Success":
			normalized = _normalize_provider_payload(clean_gstin, raw, provider_label, parsed)

	duration_ms = int((time.monotonic() - t0) * 1000)
	_log_verification(clean_gstin, provider_label, log_status, http_status=http_status, duration_ms=duration_ms, error=err_msg)

	return _upsert_business_profile(clean_gstin, existing_name, normalized)


def _upsert_business_profile(clean_gstin: str, existing_name: str | None, normalized: dict) -> dict:
	if existing_name:
		prof = frappe.get_doc("GST Business Profile", existing_name)
		for k, v in normalized.items():
			if v not in (None, "") or k in ("verification_status", "data_source"):
				prof.set(k, v)
		prof.last_verified_on = now_datetime()
		prof.save(ignore_permissions=True)
	else:
		normalized["doctype"] = "GST Business Profile"
		normalized["last_verified_on"] = now_datetime()
		prof = frappe.get_doc(normalized).insert(ignore_permissions=True)
	return prof.as_dict()


def _start_gst_portal_challenge(clean_gstin: str, provider_label: str, timeout_s: int = 15) -> dict:
	"""Fetch an official GST portal CAPTCHA image & session cookies for a human operator to solve."""
	session = requests.Session()
	session.headers.update(PORTAL_HEADERS)
	t0 = time.monotonic()
	try:
		session.get(GST_PORTAL_SEARCH_PAGE, timeout=max(2, timeout_s))
		cap_resp = session.get(GST_PORTAL_CAPTCHA_URL, timeout=max(2, timeout_s))
	except requests.RequestException as exc:
		_log_verification(clean_gstin, provider_label, "Failed", duration_ms=int((time.monotonic() - t0) * 1000), error=str(exc))
		frappe.throw(frappe._("Could not reach GST Portal for CAPTCHA: {0}").format(str(exc)))

	if cap_resp.status_code != 200 or not cap_resp.content:
		_log_verification(clean_gstin, provider_label, "Failed", http_status=cap_resp.status_code, error="Empty CAPTCHA response")
		frappe.throw(frappe._("GST Portal did not return a CAPTCHA image (HTTP {0}).").format(cap_resp.status_code))

	session_id = uuid.uuid4().hex
	frappe.cache().set_value(
		f"gst_portal_challenge:{session_id}",
		{"cookies": session.cookies.get_dict(), "gstin": clean_gstin},
		expires_in_sec=300,
	)
	b64_img = base64.b64encode(cap_resp.content).decode("ascii")
	content_type = cap_resp.headers.get("Content-Type") or "image/png"
	return {
		"challenge_required": True,
		"gstin": clean_gstin,
		"session_id": session_id,
		"captcha_image": f"data:{content_type};base64,{b64_img}",
		"provider": provider_label,
	}


def _submit_gst_portal_challenge(clean_gstin: str, parsed: dict, provider_doc, session_id: str, captcha_answer: str, timeout_s: int) -> dict:
	"""Submit human-solved CAPTCHA to services.gst.gov.in and fetch taxpayer profile + filing list."""
	cache_key = f"gst_portal_challenge:{session_id}"
	cached = frappe.cache().get_value(cache_key)
	if not cached or not isinstance(cached, dict) or cached.get("gstin") != clean_gstin:
		_log_verification(clean_gstin, provider_doc.provider_name, "CAPTCHA Failed", error="Verification session expired")
		return {"verified": False, "session_expired": True, "error": "CAPTCHA session expired. Please request a new CAPTCHA."}

	session = requests.Session()
	session.headers.update({**PORTAL_HEADERS, "Content-Type": "application/json;charset=UTF-8"})
	session.cookies.update(cached.get("cookies") or {})
	t0 = time.monotonic()

	try:
		resp = session.post(
			GST_PORTAL_TAXPAYER_API,
			json={"gstin": clean_gstin, "captcha": str(captcha_answer).strip()},
			timeout=max(2, timeout_s),
		)
	except requests.Timeout:
		_log_verification(clean_gstin, provider_doc.provider_name, "Timeout", duration_ms=int((time.monotonic() - t0) * 1000), error="GST Portal timed out")
		return {"verified": False, "session_expired": False, "error": "GST Portal timed out. Please retry."}
	except requests.RequestException as exc:
		_log_verification(clean_gstin, provider_doc.provider_name, "Failed", duration_ms=int((time.monotonic() - t0) * 1000), error=str(exc))
		return {"verified": False, "session_expired": False, "error": str(exc)}

	duration_ms = int((time.monotonic() - t0) * 1000)
	try:
		data = resp.json()
	except ValueError:
		_log_verification(clean_gstin, provider_doc.provider_name, "Failed", http_status=resp.status_code, duration_ms=duration_ms, error="Malformed JSON from GST Portal")
		return {"verified": False, "session_expired": False, "error": "Unexpected response from GST Portal."}

	if resp.status_code != 200 or not isinstance(data, dict) or data.get("errorCode") or data.get("message") or not data.get("lgnm"):
		err = (data.get("message") or data.get("error") or f"CAPTCHA incorrect or lookup failed (HTTP {resp.status_code})") if isinstance(data, dict) else f"HTTP {resp.status_code}"
		_log_verification(clean_gstin, provider_doc.provider_name, "CAPTCHA Failed", http_status=resp.status_code, duration_ms=duration_ms, error=err)
		return {"verified": False, "session_expired": False, "error": err}

	frappe.cache().delete_value(cache_key)
	normalized = _normalize_provider_payload(clean_gstin, data, provider_doc.provider_name, parsed)
	existing_name = frappe.db.exists("GST Business Profile", clean_gstin)
	prof = _upsert_business_profile(clean_gstin, existing_name, normalized)
	_log_verification(clean_gstin, provider_doc.provider_name, "Success", http_status=resp.status_code, duration_ms=duration_ms)

	# Best-effort fetch of last 3 financial years' return filing table using the same verified portal session
	import datetime
	today = datetime.date.today()
	curr_fy_start = today.year if today.month >= 4 else today.year - 1
	all_efiled = []
	for offset in range(3):
		fy_start = curr_fy_start - offset
		fy_str = f"{fy_start}-{fy_start + 1}"
		try:
			ret_resp = session.post(
				GST_PORTAL_RETURN_API,
				json={"gstin": clean_gstin, "fy": fy_str},
				timeout=max(2, timeout_s),
			)
			if ret_resp.status_code == 200:
				ret_data = ret_resp.json()
				efiled = (ret_data.get("EFiledlist") or ret_data.get("filingStatus")) if isinstance(ret_data, dict) else None
				if isinstance(efiled, list) and efiled:
					all_efiled.extend(efiled)
				elif offset == 0:
					_log_verification(clean_gstin, f"{provider_doc.provider_name} (Returns {fy_str})", "Success", http_status=200, error=f"Empty EFiledlist; keys={list(ret_data.keys()) if isinstance(ret_data, dict) else type(ret_data).__name__}: {ret_resp.text[:250]}")
			else:
				_log_verification(clean_gstin, f"{provider_doc.provider_name} (Returns {fy_str})", "Failed", http_status=ret_resp.status_code, error=ret_resp.text[:200])
		except Exception as exc:
			_log_verification(clean_gstin, f"{provider_doc.provider_name} (Returns {fy_str})", "Failed", error=str(exc))
	if all_efiled:
		_import_portal_efiled_list(clean_gstin, all_efiled)

	return {"verified": True, "profile": prof}


def _import_portal_efiled_list(clean_gstin: str, efiled: list[dict]):
	"""Import EFiledlist rows returned by GST Portal into GST Return Filing Record."""
	from gst_intelligence.importer import import_return_history

	month_map = {
		"JANUARY": (1, 1),
		"FEBRUARY": (2, 1),
		"MARCH": (3, 1),
		"APRIL": (4, 0),
		"MAY": (5, 0),
		"JUNE": (6, 0),
		"JULY": (7, 0),
		"AUGUST": (8, 0),
		"SEPTEMBER": (9, 0),
		"OCTOBER": (10, 0),
		"NOVEMBER": (11, 0),
		"DECEMBER": (12, 0),
	}
	quarter_map = {
		"APR-JUN": ("Q2", 0),
		"JUL-SEP": ("Q3", 0),
		"OCT-DEC": ("Q4", 0),
		"JAN-MAR": ("Q1", 1),
	}

	flat = []
	for entry in efiled:
		if isinstance(entry, list):
			flat.extend(entry)
		elif isinstance(entry, dict):
			flat.append(entry)

	rows = []
	for item in flat:
		if not isinstance(item, dict):
			continue
		rt = (item.get("rtntype") or "").strip().upper()
		if rt == "GSTR1":
			rt = "GSTR-1"
		elif rt == "GSTR3B":
			rt = "GSTR-3B"
		if rt not in ("GSTR-1", "GSTR-3B"):
			continue

		freq = "Monthly"
		period = ""
		fy_str = str(item.get("fy") or "").strip()
		taxp = str(item.get("taxp") or "").strip().upper()
		if fy_str and "-" in fy_str and taxp:
			try:
				fy_start = int(fy_str.split("-", 1)[0])
			except ValueError:
				fy_start = None
			if fy_start:
				if taxp in month_map:
					m_num, yr_off = month_map[taxp]
					period = f"{fy_start + yr_off:04d}-{m_num:02d}"
				elif taxp in quarter_map:
					q_str, yr_off = quarter_map[taxp]
					period = f"{fy_start + yr_off:04d}-{q_str}"
					freq = "QRMP"

		if not period:
			ret_prd = str(item.get("ret_prd") or "").strip()
			if len(ret_prd) == 6 and ret_prd.isdigit():
				period = f"{ret_prd[2:]}-{ret_prd[:2]}"
			else:
				period = ret_prd

		dof = _normalize_date(item.get("dof"))
		if period and dof:
			rows.append({
				"return_type": rt,
				"return_period": period,
				"filing_frequency": freq,
				"actual_filing_date": dof,
				"status": "Filed",
			})
	if rows:
		import_return_history(clean_gstin, json.dumps(rows), file_format="json", data_source="GST Portal (Manual CAPTCHA)")


def submit_manual_challenge(gstin: str, session_id: str, captcha_answer: str) -> dict:
	"""Submit a human operator's manual verification answer to the active provider."""
	parsed = validate_gstin(gstin)
	if not parsed["valid"]:
		frappe.throw(frappe._(parsed["error"]), frappe.ValidationError)
	if not session_id or not str(session_id).strip():
		frappe.throw(frappe._("Verification session ID is required."), frappe.ValidationError)
	if not captcha_answer or not str(captcha_answer).strip():
		frappe.throw(frappe._("Please enter the verification characters shown in the image."), frappe.ValidationError)

	clean_gstin = parsed["gstin"]
	provider_doc, settings = _get_active_provider()
	if not provider_doc:
		frappe.throw(frappe._("No active GST Data Provider is configured."), frappe.ValidationError)

	timeout_s = cint(provider_doc.timeout_seconds or getattr(settings, "request_timeout_seconds", 15))
	if provider_doc.provider_type == "GST Portal (Manual CAPTCHA)":
		return _submit_gst_portal_challenge(clean_gstin, parsed, provider_doc, str(session_id).strip(), str(captcha_answer).strip(), timeout_s)

	if provider_doc.provider_type != "Private HTTP Provider" or not provider_doc.base_url:
		frappe.throw(frappe._("Active provider does not support manual verification."), frappe.ValidationError)

	base_url = _validate_safe_url(provider_doc.base_url)
	url = f"{base_url}/gst/{clean_gstin}/verify"
	headers = {"Accept": "application/json", "Content-Type": "application/json"}
	api_key = provider_doc.get_password("api_key", raise_exception=False) if provider_doc.api_key else None
	if api_key:
		headers["Authorization"] = f"Bearer {api_key}"

	timeout_s = cint(provider_doc.timeout_seconds or getattr(settings, "request_timeout_seconds", 15))
	t0 = time.monotonic()
	try:
		resp = requests.post(
			url,
			headers=headers,
			json={"session_id": str(session_id).strip(), "captcha_answer": str(captcha_answer).strip()},
			timeout=max(2, timeout_s),
		)
	except requests.Timeout:
		_log_verification(clean_gstin, provider_doc.provider_name, "Timeout", duration_ms=int((time.monotonic() - t0) * 1000), error="Verification submission timed out")
		return {"verified": False, "session_expired": False, "error": "Verification request timed out."}
	except requests.RequestException as exc:
		_log_verification(clean_gstin, provider_doc.provider_name, "Failed", duration_ms=int((time.monotonic() - t0) * 1000), error=str(exc))
		return {"verified": False, "session_expired": False, "error": str(exc)}

	duration_ms = int((time.monotonic() - t0) * 1000)
	try:
		data = resp.json()
	except ValueError:
		_log_verification(clean_gstin, provider_doc.provider_name, "Failed", http_status=resp.status_code, duration_ms=duration_ms, error="Malformed JSON on verification")
		return {"verified": False, "session_expired": False, "error": "Malformed JSON response from provider."}

	if resp.status_code == 410 or (isinstance(data, dict) and data.get("session_expired")):
		_log_verification(clean_gstin, provider_doc.provider_name, "CAPTCHA Failed", http_status=resp.status_code, duration_ms=duration_ms, error="Verification session expired")
		return {"verified": False, "session_expired": True, "error": data.get("error") or "Verification session expired. Please request a new challenge."}

	if resp.status_code != 200 or (isinstance(data, dict) and data.get("error")):
		err = (data.get("error") if isinstance(data, dict) else None) or f"HTTP {resp.status_code}"
		_log_verification(clean_gstin, provider_doc.provider_name, "CAPTCHA Failed", http_status=resp.status_code, duration_ms=duration_ms, error=err)
		return {"verified": False, "session_expired": False, "error": err}

	normalized = _normalize_provider_payload(clean_gstin, data, provider_doc.provider_name, parsed)
	existing_name = frappe.db.exists("GST Business Profile", clean_gstin)
	prof = _upsert_business_profile(clean_gstin, existing_name, normalized)
	_log_verification(clean_gstin, provider_doc.provider_name, "Success", http_status=resp.status_code, duration_ms=duration_ms)
	return {"verified": True, "profile": prof}
