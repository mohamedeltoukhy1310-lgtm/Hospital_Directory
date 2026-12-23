"""Tests of the text, phone and date rules (the code the defense questions are about)."""
from datetime import datetime, timezone

import pandas as pd

from src.wikipedia_scraper import scrape_hospitals
from src.wikipedia_stage import robots_allows
from src.text_processing import normalize_specialty
from src.wrangling_utils import clean_text, normalize_arabic, parse_phones, parse_phone_part, parse_source_date


# ---------------------------------------------------------------- phones
def test_phone_in_arabic_digits_becomes_international_format():
    assert parse_phones("٠١٠٠٦٧٧٦٥٥٥")["phone_primary"] == "+201006776555"          # Arabic-Indic digits
    assert parse_phones("۰۱۰۰۶۷۷۶۵۵۵")["phone_primary"] == "+201006776555"          # Persian digits
    assert parse_phones("+٢٠ ١٠٠ ٦٧٧ ٦٥٥٥")["phone_primary"] == "+20100677655"[:0] + "+20" + "1006776555"


def test_phone_formats_mobile_landline_and_separators():
    assert parse_phones("0127 849 6233")["phone_primary"] == "+201278496233"
    assert parse_phones("002 01000751172")["phone_primary"] == "+201000751172"
    assert parse_phones("+202 23801142")["phone_primary"] == "+20223801142"
    assert parse_phones("0222040416")["phone_primary"] == "+20222040416"
    res = parse_phones("+202 23801142; 16332; 01000020211")
    assert res["phones_all"] == "+20223801142 | +201000020211" and res["hotlines"] == "16332"


def test_phone_never_guesses():
    assert parse_phone_part("24180293")[0] == "incomplete_missing_area_code"      # 8 digits, no area code: not completed
    assert parse_phone_part("+224825471")[0] == "invalid_non_egypt"
    assert parse_phones(None)["phone_status"] == "missing"
    assert parse_phones("abc")["phone_primary"] is None


# ---------------------------------------------------------------- Arabic text
def test_normalize_arabic_unifies_letter_variants():
    assert normalize_arabic("مستشفى") == normalize_arabic("مستشفي")
    assert normalize_arabic("أحمد  إبراهيم") == "احمد ابراهيم"
    assert normalize_arabic("مُسْتَشْفَى") == "مستشفي"                              # diacritics removed
    assert normalize_arabic("الــقاهرة") == "القاهرة"                                # tatweel removed
    assert normalize_arabic(None) == ""


def test_clean_text_converts_digits_and_strips_hidden_characters():
    assert clean_text("  عيادة\u200f ١٢٣  ") == "عيادة 123"
    assert clean_text("\"Al Salam Hospital\"") == "Al Salam Hospital"
    assert clean_text("   ") is None and clean_text(None) is None


def test_specialty_words_map_to_one_controlled_list():
    vocab = pd.read_csv("data/reference/specialty_vocabulary.csv", dtype=str, encoding="utf-8-sig").fillna("")
    assert normalize_specialty("أطفال", vocab) == "Pediatrics"
    assert normalize_specialty("paediatrics", vocab) == "Pediatrics"
    assert normalize_specialty("gynaecology", vocab) == "Obstetrics and Gynecology"
    assert normalize_specialty("طب الأسنان", vocab) == "Dentistry"
    assert vocab.canonical_specialty.nunique() >= 15


# ---------------------------------------------------------------- dates
def test_date_converted_to_utc_with_cairo_summer_and_winter_offsets():
    assert parse_source_date("2026-08-01") == ("2026-07-31T21:00:00Z", "ok")        # UTC+3 (summer time)
    assert parse_source_date("2026-01-15") == ("2026-01-14T22:00:00Z", "ok")        # UTC+2 (winter time)
    assert parse_source_date("2012-02-29", "Africa/Cairo")[1] == "ok"               # real leap day


def test_invalid_dates_are_reported_not_guessed():
    assert parse_source_date("2026-02-30") == (None, "impossible_date")
    assert parse_source_date("1883") == (None, "wrong_format")
    assert parse_source_date("15/08/2026") == (None, "wrong_format")
    assert parse_source_date("") == (None, "missing") and parse_source_date(None) == (None, "missing")
    assert parse_source_date("2099-01-01") == (None, "in_future")
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    assert parse_source_date("2026-12-16", now=now) == (None, "in_future")


# ---------------------------------------------------------------- scraping and robots.txt
def test_wikipedia_city_is_kept_from_the_heading():
    html = b"""<div id="mw-content-text"><h2>Cairo[edit]</h2><ul><li><a href="/wiki/A">Hospital A</a></li></ul>
               <h2>Giza[edit]</h2><ul><li>Hospital B</li></ul></div>"""
    df = scrape_hospitals(html)
    assert dict(zip(df.hospital_name, df.city_or_group)) == {"Hospital A": "Cairo", "Hospital B": "Giza"}
    assert df.loc[df.hospital_name == "Hospital A", "wikipedia_url"].iloc[0].endswith("/wiki/A")


def test_wikipedia_lists_that_are_not_hospitals_are_ignored():
    html = b"""<div id="mw-content-text"><h2>Cairo[edit]</h2><ul><li>Hospital A</li></ul>
               <h2>Specialized hospitals[edit]</h2><h3>Eye Diseases[edit]</h3><ul><li>Eye Hospital</li></ul>
               <h2>See also</h2><ul><li>Not a hospital</li></ul>
               <h2>References</h2><ul><li>Reference 1</li></ul>
               <div class="navbox"><ul><li>Yemen</li><li>Taiwan</li></ul></div></div>"""
    df = scrape_hospitals(html)
    assert list(df.hospital_name) == ["Hospital A", "Eye Hospital"]
    assert df.loc[df.hospital_name == "Eye Hospital", "subsection"].iloc[0] == "Eye Diseases"


def test_robots_txt_rules_are_respected():
    robots = "User-agent: *\nDisallow: /private/\n"
    assert robots_allows(robots, "https://en.wikipedia.org/wiki/List_of_hospitals_in_Egypt", "HospitalDirectoryDataWrangling")
    assert not robots_allows(robots, "https://en.wikipedia.org/private/x", "HospitalDirectoryDataWrangling")
    assert robots_allows("", "https://en.wikipedia.org/wiki/X", "HospitalDirectoryDataWrangling")
