import re

# Multilingual manufacturer/packer/importer cues
MANUFACTURER_KEYWORDS = (
    "mfd by",
    "mfd. by",
    "mfgby",
    "manufactured by",
    "manufacturer",
    "packed by",
    "pkd by",
    "pkd. by",
    "pkdby",
    "packer",
    "marketed by",
    "mkt by",
    "mkt. by",
    "mktby",
    "mkd by",
    "mkd. by",
    "mktd by",
    "mktd. by",
    "imported by",
    "importer",
    "निर्माता",
    "पैकर",
    "आयातक",
    "صنع في",
    "المستورد",
    "المصنع",
    "fabriqué par",
    "hersteller",
    "fabricado por",
)

PIN_CODE_RE = re.compile(r"\b[1-9][0-9]{5}\b|\b[0-9]{5,6}\b")
ADDRESS_HINT_RE = re.compile(
    r"(?:plot|road|rd|street|st|nagar|colony|sector|phase|ind\.?\s*area|industrial|dist|district|india|mumbai|delhi|jaipur|bengaluru|chennai|kolkata|pune|hyderabad|ahmedabad|gujarat|rajasthan|maharashtra|karnataka|tamil\s*nadu|दिल्ली|जयपुर|मुंबई)",
    re.IGNORECASE,
)

# Net Quantity patterns (no trailing \b so Devanagari/Arabic vowel signs match cleanly)
NET_QTY_RE = re.compile(
    r"(?:net\s*(?:wt\.?|weight|qty\.?|quantity|vol\.?|volume|content)?\s*[:\-]?\s*)?"
    r"(\d+(?:\.\d+)?)\s*(kilograms?|grams?|kg|g|gm|gms|millilitres?|milliliters?|ml|litres?|liters?|ltr|l|cm|m|nos|units|pcs|n|u|ग्राम|किग्रा|मिली|लीटर|مل|جم|كجم)(?=$|\s|[,.;:)\]/])",
    re.IGNORECASE,
)
NON_STANDARD_UNIT_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(oz|fl\s*oz|lb|lbs|pound|gallon)(?=$|\s|[,.;:)\]/])", re.IGNORECASE)

# MRP & price patterns (supports Indian comma grouping 1,299.00)
MRP_KEYWORD_RE = re.compile(
    r"(?:m\.?\s*r\.?\s*p\.?|max\.?\s*retail\s*price|अधिकतम\s*खुदरा\s*मूल्य|أقصى\s*سعر\s*التجزئة)",
    re.IGNORECASE,
)
PRICE_AMOUNT_RE = re.compile(
    r"(?:₹|rs\.?|inr|aed|usd|\$|€|ر\.س)\s*([0-9]{1,3}(?:,[0-9]{2,3})*(?:\.[0-9]{1,2})?|[0-9]+(?:[.,][0-9]{1,2})?)|"
    r"(?:m\.?\s*r\.?\s*p\.?)\s*[:\-]?\s*([0-9]{1,3}(?:,[0-9]{2,3})*(?:\.[0-9]{1,2})?|[0-9]+(?:[.,][0-9]{1,2})?)",
    re.IGNORECASE,
)
TAX_INCLUSIVE_RE = re.compile(
    r"(?:incl\.?\s*of\s*all\s*tax(?:es)?|inclusive\s*of\s*all\s*tax(?:es)?|सभी\s*करों\s*सहित|شامل\s*جميع\s*الضرائب)",
    re.IGNORECASE,
)

# Mfg / Pkd / Import date vs Expiry / Best Before
MFG_DATE_KW_RE = re.compile(
    r"(?:mfg\.?|mfd\.?|pkd\.?|packed|manufactured|imported|date\s*of\s*(?:mfg|packing|packaging|import)|निर्माण|पैकिंग|تاريخ\s*الإنتاج)",
    re.IGNORECASE,
)
EXPIRY_ONLY_KW_RE = re.compile(
    r"(?:best\s*before|use\s*by|exp\.?|expiry|समाप्ति|تاريخ\s*الانتهاء)",
    re.IGNORECASE,
)
DATE_VALUE_RE = re.compile(
    r"(?:\b(?:0?[1-9]|1[0-2])[/\-](?:20[0-9]{2}|[2-9][0-9])\b)|"
    r"(?:\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*[\s,\-/]+(?:20[0-9]{2}|[2-9][0-9])\b)|"
    r"(?:\b(?:0?[1-9]|[12][0-9]|3[01])[/\-](?:0?[1-9]|1[0-2])[/\-](?:20[0-9]{2})\b)",
    re.IGNORECASE,
)

# Consumer care
CONSUMER_CARE_KW_RE = re.compile(
    r"(?:consumer\s*care|customer\s*care|helpline|feedback|toll\s*free|ग्राहक\s*सेवा|خدمة\s*العملاء)",
    re.IGNORECASE,
)
PHONE_OR_EMAIL_RE = re.compile(
    r"(?:[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})|"
    r"(?:\b1800[\-\s]?\d{2,4}[\-\s]?\d{3,5}\b)|"
    r"(?:\b0\d{2,4}[\-\s]?\d{6,8}\b)|"
    r"(?:\b(?:\+91[\-\s]?)?[6-9]\d{9}\b)"
)


def _fix_numeric_token(match: re.Match[str]) -> str:
    tok = match.group(0)
    if any(ch.isdigit() for ch in tok):
        return tok.replace("O", "0").replace("o", "0")
    return tok


def normalize_ocr_text(text: str) -> str:
    """Normalize common OCR artifacts while preserving multilingual scripts."""
    cleaned = text.replace("\u20b9", "₹").replace("Rs:", "Rs. ")
    cleaned = re.sub(r"(?i)\bofall\b", "of all", cleaned)
    # Convert '?' misread for rupee symbol right before a price figure (e.g. 'MRP ? 50.00')
    cleaned = re.sub(r"(?i)(m\.?\s*r\.?\s*p\.?|price)\s*\?\s*(?=\d)", r"\1 ₹ ", cleaned)
    # Fix O/o -> 0 inside any numeric/date/PIN/currency token that contains at least one digit
    cleaned = re.sub(r"\b[0-9Oo][0-9Oo.,/\-]*\b", _fix_numeric_token, cleaned)
    return " ".join(cleaned.split())


def parse_price_float(raw: str) -> float | None:
    """Parse Indian comma-grouped or decimal price strings safely."""
    clean = raw.strip().replace(",", "")
    try:
        return float(clean)
    except ValueError:
        return None


def schedule_ii_min_font_mm(pdp_area_cm2: float) -> float:
    """Return Rule 7 / Schedule II minimum numeral height in mm for PDP area."""
    if pdp_area_cm2 <= 50.0:
        return 1.0
    if pdp_area_cm2 <= 100.0:
        return 2.0
    if pdp_area_cm2 <= 500.0:
        return 4.0
    return 6.0
