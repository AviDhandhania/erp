"""Local deterministic GSTIN validation, Mod-36 checksum, PAN, and state extraction."""

import re

GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
GSTIN_REGEX = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")

STATE_CODES = {
	"01": "Jammu and Kashmir",
	"02": "Himachal Pradesh",
	"03": "Punjab",
	"04": "Chandigarh",
	"05": "Uttarakhand",
	"06": "Haryana",
	"07": "Delhi",
	"08": "Rajasthan",
	"09": "Uttar Pradesh",
	"10": "Bihar",
	"11": "Sikkim",
	"12": "Arunachal Pradesh",
	"13": "Nagaland",
	"14": "Manipur",
	"15": "Mizoram",
	"16": "Tripura",
	"17": "Meghalaya",
	"18": "Assam",
	"19": "West Bengal",
	"20": "Jharkhand",
	"21": "Odisha",
	"22": "Chhattisgarh",
	"23": "Madhya Pradesh",
	"24": "Gujarat",
	"25": "Daman and Diu",
	"26": "Dadra and Nagar Haveli and Daman and Diu",
	"27": "Maharashtra",
	"28": "Andhra Pradesh (Old)",
	"29": "Karnataka",
	"30": "Goa",
	"31": "Lakshadweep",
	"32": "Kerala",
	"33": "Tamil Nadu",
	"34": "Puducherry",
	"35": "Andaman and Nicobar Islands",
	"36": "Telangana",
	"37": "Andhra Pradesh",
	"38": "Ladakh",
	"97": "Other Territory",
	"99": "Centre Jurisdiction",
}

PAN_ENTITY_TYPES = {
	"P": "Proprietorship / Individual",
	"C": "Company",
	"H": "Hindu Undivided Family (HUF)",
	"F": "Partnership / LLP",
	"A": "Association of Persons (AOP)",
	"T": "Trust",
	"B": "Body of Individuals (BOI)",
	"L": "Local Authority",
	"J": "Artificial Juridical Person",
	"G": "Government",
}


def normalize_gstin(gstin: str | None) -> str:
	return (gstin or "").strip().upper()


def compute_gstin_checksum(gstin_prefix: str) -> str:
	"""Compute the 15th Mod-36 check character for the first 14 GSTIN characters."""
	total = 0
	for idx, ch in enumerate(gstin_prefix[:14]):
		val = GSTIN_CHARS.index(ch)
		product = val * (2 if idx % 2 else 1)
		total += (product // 36) + (product % 36)
	return GSTIN_CHARS[(36 - (total % 36)) % 36]


def validate_gstin(gstin: str | None) -> dict:
	"""Validate GSTIN format, state code, and Mod-36 checksum locally."""
	cleaned = normalize_gstin(gstin)
	if not cleaned or len(cleaned) != 15:
		return {"valid": False, "gstin": cleaned, "error": "GSTIN must be 15 characters."}
	if not GSTIN_REGEX.match(cleaned):
		return {"valid": False, "gstin": cleaned, "error": "GSTIN format is invalid."}
	state_code = cleaned[:2]
	if state_code not in STATE_CODES:
		return {"valid": False, "gstin": cleaned, "error": f"Unknown GST state code: {state_code}."}
	expected = compute_gstin_checksum(cleaned[:14])
	if cleaned[14] != expected:
		return {"valid": False, "gstin": cleaned, "error": "GSTIN checksum digit is invalid."}

	pan = cleaned[2:12]
	entity_code = pan[3]
	return {
		"valid": True,
		"gstin": cleaned,
		"pan": pan,
		"state_code": state_code,
		"state_name": STATE_CODES[state_code],
		"entity_type_code": entity_code,
		"constitution_hint": PAN_ENTITY_TYPES.get(entity_code, "Other"),
		"registration_sequence": cleaned[12],
	}
