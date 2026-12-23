"""Shared, unit-tested helper functions: text cleaning, Arabic normalisation, Egyptian phone numbers, dates -> UTC.

Used by the cleaning stage, the integration stage and tests/test_wrangling_utils.py. Pure functions only (no file access).
"""
import re
import unicodedata
from datetime import datetime, timezone

import pandas as pd

try:  # Python 3.9+; on Windows the `tzdata` package (see requirements.txt) provides the time-zone database
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

# ---------------------------------------------------------------- text
# Arabic-Indic (٠-٩) and Eastern Arabic-Indic / Persian (۰-۹) digits -> ASCII digits
AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_ZW = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")          # zero-width and bidi control characters
_DIAC = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")         # Arabic diacritics (tashkeel)


def clean_text(x):
    """NFKC + strip hidden characters + Arabic digits -> ASCII + collapse whitespace + strip quotes around the text."""
    if x is None or pd.isna(x):
        return None
    s = unicodedata.normalize("NFKC", str(x))
    s = _ZW.sub("", s).translate(AR_DIGITS)
    s = re.sub(r"\s+", " ", s).strip(" \t\r\n\"'“”")
    return s or None


def normalize_arabic(value):
    """Matching form of an Arabic string: NFKC, no diacritics/tatweel, alef/yaa/waw variants unified, one space."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ""
    t = unicodedata.normalize("NFKC", str(value)).strip()
    t = _DIAC.sub("", t).replace("\u0640", "")
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ؤ", "و"), ("ئ", "ي")):
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t)


# ---------------------------------------------------------------- phones
LANDLINE_AREA = ("2", "3", "13", "15", "40", "45", "46", "47", "48", "50", "55", "57", "62", "64", "65",
                 "66", "68", "69", "82", "84", "86", "88", "92", "93", "95", "96", "97")


def parse_phone_part(raw):
    """One phone number -> (status, e164 or None, hotline or None)."""
    s = str(raw).translate(AR_DIGITS)
    d = re.sub(r"\D", "", s)
    if not d:
        return "empty", None, None
    intl = s.strip().startswith("+") or d.startswith("00")
    if d.startswith("00"):
        d = d[2:]
    if intl:
        if not d.startswith("20"):
            return "invalid_non_egypt", None, None
        nn = d[2:]
    elif d.startswith("0"):
        nn = d[1:]
    elif d.startswith("20") and len(d) in (11, 12):
        nn = d[2:]
    else:
        nn = d
    if re.fullmatch(r"1\d{4}", nn):
        return "hotline", None, nn
    if re.fullmatch(r"1[0125]\d{8}", nn):
        return "valid_mobile", "+20" + nn, None
    if re.fullmatch(r"2\d{8}", nn):
        return "valid_landline", "+20" + nn, None
    for ac in LANDLINE_AREA[1:]:
        if nn.startswith(ac) and len(nn) == len(ac) + 7:
            return "valid_landline", "+20" + nn, None
    if not intl and not d.startswith("0") and re.fullmatch(r"[2-9]\d{7}", nn):
        return "incomplete_missing_area_code", None, None
    return "invalid_format", None, None


def parse_phones(cell):
    """A cell with one or many numbers (separated by ; , / | ،) -> phone_primary, phones_all, hotlines, phone_status."""
    if cell is None or pd.isna(cell) or not str(cell).strip():
        return dict(phone_primary=None, phones_all=None, hotlines=None, phone_status="missing")
    parts = [p for p in re.split(r"[;,/|،]", str(cell)) if p.strip()]
    res = [parse_phone_part(p) for p in parts]
    e164 = list(dict.fromkeys(r[1] for r in res if r[1]))
    hot = list(dict.fromkeys(r[2] for r in res if r[2]))
    if e164:
        status = "valid"
    elif hot:
        status = "hotline_only"
    else:
        status = next((r[0] for r in res if r[0] != "empty"), "invalid_format")
    return dict(phone_primary=e164[0] if e164 else None, phones_all=" | ".join(e164) or None,
                hotlines=" | ".join(hot) or None, phone_status=status)


# ---------------------------------------------------------------- dates
DATE_FORMAT = "%Y-%m-%d"          # the explicit format of OSM `check_date` and of the GeoNames `modification_date` column
DEFAULT_TZ = "Africa/Cairo"       # the GeoNames `timezone` column says Africa/Cairo for every row; OSM tags have no zone


def parse_source_date(value, tz_name=DEFAULT_TZ, fmt=DATE_FORMAT, now=None):
    """Explicit-format date (local calendar day) -> (UTC timestamp 'YYYY-MM-DDTHH:MM:SSZ' or None, status).

    A date without a clock time is read as local midnight in `tz_name` and converted to UTC (so 2026-08-01 in Cairo,
    UTC+3 in summer, becomes 2026-07-31T21:00:00Z). status is one of:
    ok | missing | wrong_format (does not look like fmt) | impossible_date (e.g. 2026-02-30) | in_future.
    Invalid values return (None, status) so the caller can log them; nothing is guessed.
    """
    if value is None or (not isinstance(value, str) and pd.isna(value)) or not str(value).strip():
        return None, "missing"
    s = str(value).strip().translate(AR_DIGITS)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return None, "wrong_format"
    try:
        local = datetime.strptime(s, fmt)
    except ValueError:
        return None, "impossible_date"
    zone = ZoneInfo(tz_name if isinstance(tz_name, str) and tz_name else DEFAULT_TZ)
    utc = local.replace(tzinfo=zone).astimezone(timezone.utc)
    if utc > (now or datetime.now(timezone.utc)):
        return None, "in_future"
    return utc.strftime("%Y-%m-%dT%H:%M:%SZ"), "ok"
