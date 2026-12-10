"""Statutory GST return due-date calculation for Monthly and QRMP filers."""

import datetime

# Category A states (due 22nd of month following quarter for GSTR-3B QRMP)
QRMP_22_STATE_CODES = {
	"22", "23", "24", "26", "27", "29", "30", "31", "32", "33", "34", "35", "36", "37",
}


def parse_period_end(return_period: str) -> tuple[int, int]:
	"""Return (year, last_month_of_period) for 'YYYY-MM' or 'YYYY-Q1..Q4'."""
	period = (return_period or "").strip().upper()
	if "-Q" in period:
		year_str, q_str = period.split("-Q", 1)
		year = int(year_str)
		quarter = int(q_str)
		if quarter not in (1, 2, 3, 4):
			raise ValueError(f"Invalid quarter in period: {return_period}")
		# Financial-year or calendar-year Q1..Q4 mapped cleanly as calendar quarters 03, 06, 09, 12
		return year, quarter * 3
	year_str, month_str = period.split("-", 1)
	year, month = int(year_str), int(month_str)
	if not (1 <= month <= 12):
		raise ValueError(f"Invalid month in period: {return_period}")
	return year, month


def next_month_date(year: int, month: int, day: int) -> datetime.date:
	if month == 12:
		return datetime.date(year + 1, 1, day)
	return datetime.date(year, month + 1, day)


def get_statutory_due_date(
	return_type: str,
	return_period: str,
	filing_frequency: str = "Monthly",
	state_code: str | None = None,
) -> datetime.date:
	"""Return statutory due date for GSTR-1 or GSTR-3B (Monthly or QRMP)."""
	year, end_month = parse_period_end(return_period)
	freq = (filing_frequency or "Monthly").strip().upper()
	rtype = (return_type or "").strip().upper()

	if rtype == "GSTR-1":
		day = 13 if freq == "QRMP" else 11
		return next_month_date(year, end_month, day)

	if rtype == "GSTR-3B":
		if freq == "QRMP":
			day = 22 if (state_code or "") in QRMP_22_STATE_CODES else 24
		else:
			day = 20
		return next_month_date(year, end_month, day)

	raise ValueError(f"Unsupported return type: {return_type}")


def evaluate_filing_punctuality(
	actual_filing_date: datetime.date | str | None,
	statutory_due_date: datetime.date | str,
	extended_due_date: datetime.date | str | None = None,
	as_of_date: datetime.date | str | None = None,
) -> dict:
	"""Compute applicable due date, status, delay in days, and on-time flag."""
	stat_dt = _to_date(statutory_due_date)
	ext_dt = _to_date(extended_due_date) if extended_due_date else None
	applicable = ext_dt if ext_dt and ext_dt > stat_dt else stat_dt
	today = _to_date(as_of_date) if as_of_date else datetime.date.today()

	if actual_filing_date:
		filed_dt = _to_date(actual_filing_date)
		delay = max(0, (filed_dt - applicable).days)
		return {
			"applicable_due_date": applicable,
			"status": "Filed",
			"days_delayed": delay,
			"is_on_time": 1 if delay == 0 else 0,
		}

	if today <= applicable:
		return {
			"applicable_due_date": applicable,
			"status": "Not Yet Due",
			"days_delayed": 0,
			"is_on_time": 0,
		}

	return {
		"applicable_due_date": applicable,
		"status": "Overdue",
		"days_delayed": (today - applicable).days,
		"is_on_time": 0,
	}


def _to_date(val) -> datetime.date:
	if isinstance(val, datetime.datetime):
		return val.date()
	if isinstance(val, datetime.date):
		return val
	return datetime.date.fromisoformat(str(val)[:10])
