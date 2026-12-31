"""Custom naming series helpers for Indian Fiscal Year (YY/YY) invoice numbering."""

from __future__ import annotations

import frappe
from frappe.utils import getdate, today


def parse_fiscal_year(doc=None, variable: str = "FY") -> str:
	"""Return Indian Fiscal Year short code 'YY/YY' (April 1 - March 31), e.g. '26/27'."""
	raw_date = None
	if doc is not None:
		raw_date = doc.get("posting_date") or doc.get("transaction_date")
	dt = getdate(raw_date or today())
	if dt.month >= 4:
		start_yy = dt.year % 100
		end_yy = (dt.year + 1) % 100
	else:
		start_yy = (dt.year - 1) % 100
		end_yy = dt.year % 100
	return f"{start_yy:02d}/{end_yy:02d}"
