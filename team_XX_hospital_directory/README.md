# Greater Cairo Hospital & Clinic Directory (Project 10)

**Personal twist (from the instructor):** [write the parameter your team received]

## 1. Question
Where are the hospitals and clinics of Cairo and Giza, what are their specialties and contact numbers, and which of them appear in only one of three public sources?
The result is one located directory (`data/final/facilities.csv`) with one row per facility, plus a facility-specialty link table and a district x specialty count table.

## 2. Sources
Full assessment (reliability, readability, cleanliness, longevity): `reports/source_evaluation.md`.

| Source | Type | What it contains | Main defects |
|---|---|---|---|
| OpenStreetMap (Overpass API) | API | Hospitals and clinics of Cairo + Giza: name, coordinates, phone, specialty, district | Mixed Arabic/English names, missing specialties, several values in one field, phone numbers in many formats incl. Arabic digits |
| GeoNames Egypt (`EG.zip`) | Downloadable file | Places with feature code HSP (hospital) | No header row, Arabic names hidden in a packed alternate-names cell, no phones/specialties, includes hospitals outside Greater Cairo |
| Wikipedia "List of hospitals in Egypt" | Web page (scraped, cached) | Hospital names grouped by city | National list (not only Cairo), linked names, no coordinates/phones, names written differently, navigation boxes and reference lists on the same page |

Raw snapshots are in `data/raw/` with SHA-256 hashes in `data/raw/MANIFEST.csv`. They are never edited.

## 3. How to run
```
pip install -r requirements.txt
python pipeline.py
```
That single command (it forwards to `src/pipeline.py`) runs everything **from the saved raw files, offline** (no downloads): verify raw hashes -> Wikipedia + Arabic names -> cleaning & deduplication -> integration -> validation -> 6 figures -> `data/final/`. It writes `logs/pipeline.log` (UTC timestamps). No API key is needed.

- Re-download the sources (needs internet and the team e-mail in `config.yaml`, `project.contact_email`): `python pipeline.py --online --fetch-wikipedia`. New dated snapshots are added to `data/raw/` and `MANIFEST.csv`; old ones are kept. The Wikipedia download first reads `robots.txt`, waits at least 1 second, makes **one** request with an identifying User-Agent, and every later run reads the saved snapshot.
- The pipeline stops before figures/publishing if any validation check fails, and it refuses to run with a missing Wikipedia snapshot.
- One stage only: `python pipeline.py --only cleaning` (stages: ingestion, wikipedia, cleaning, integration, validation, figures, publish).
- Tests of the text, phone, date, scraping and ingestion rules: `python -m pytest tests`.
- Settings (paths, API addresses, thresholds) are in `config.yaml`. The notebooks in `notebooks/` are for exploration; the pipeline runs `src/*_stage.py`, which are exported from them with `python tools/export_notebooks.py`.

## 4. Row counts
<!-- ROWCOUNTS:START -->
| Source | Raw rows used | Rejected (with reason) | Clean | Facilities that contain it |
|---|--:|--:|--:|--:|
| OpenStreetMap | 493 | 44 | 449 | 449 |
| GeoNames | 194 | 52 | 142 | 142 |
| Wikipedia | 282 | 124 | 158 | 158 |

**How it reconciles.** Per source: raw rows used = clean + rejected (checked by validation). Across sources: 749 clean records - 59 records merged into a facility from another source = **690 final facilities**. The specialty link table has 310 rows (one per facility and specialty) and is a separate table, so it is not part of this count. GeoNames note: EG.txt has 35,031 rows; the 194 hospital rows (feature code HSP) are the input of the cleaning stage.
<!-- ROWCOUNTS:END -->

<!-- FINALSHAPE:START -->
Final file `data/final/facilities.csv`: **690 rows x 31 columns** (+ `facility_specialty_link.csv` 310 rows, `district_specialty_counts.csv` 99 rows).
<!-- FINALSHAPE:END -->

## 5. Key cleaning decisions
1. **Phones -> international format `+20...`** (Arabic digits converted, spaces/dashes removed). Mobile `1[0125]xxxxxxxx`, Cairo/Giza landline `2xxxxxxxx`. Hotlines (5 digits, e.g. 16xxx) are stored separately and never used for matching because many facilities share one. **An 8-digit number without area code is not completed** - we do not guess the area code; the original stays in `phone_raw`.
2. **Duplicates inside one source** = same valid phone, or a very similar name (>= 0.88) within **200 m**. Names alone are never merged. Doubtful pairs (similar name but different phones, moderate similarity, shared phone but different names) go to `reports/duplicate_review.csv` for a human decision.
3. **Missing-value policy:** a missing value stays missing; we never invent a name, phone, specialty or district. A field is filled only from another record of the *same* facility (confirmed duplicate).
4. **Bounding box:** records outside Greater Cairo (lat 29.70-30.40, lon 30.80-31.90) are rejected, not deleted (they are in `data/rejected/` with `reject_reason`). Veterinary and nameless records are rejected the same way.
5. **Specialties** are mapped to a controlled vocabulary (`data/reference/specialty_vocabulary.csv`, 28 specialties, Arabic + English aliases). Words not in the vocabulary are kept in `specialty_unmapped` (and counted in `reports/specialty_unmapped_for_review.csv`) instead of inventing synonyms.
6. **Cross-source matching (OSM <-> GeoNames):** normalised name (Arabic letters unified, "al-" and words like hospital/مستشفى removed) with similarity >= 0.88 **and** distance <= 300 m. The relationship between the keys is checked first; only **one-to-one** pairs are merged, ambiguous ones go to `reports/integration_match_review.csv`. Wikipedia (no coordinates, no phone) is matched by name only with a stricter threshold (>= 0.92) and a compatible city, labelled `name_only`.
7. **Wikipedia parsing:** each bullet keeps the heading it sits under (`city_or_group`, `subsection`), so the city is never lost. Lists below *References*, navigation boxes and category links are **not** hospitals and are not read (they were 139 of the first 421 extracted rows: country names such as "Yemen", "Category", "Asia portal").
8. **Dates:** OSM `check_date` and the GeoNames `modification_date` are explicit `YYYY-MM-DD` days. A day is read as local midnight in `Africa/Cairo` and stored as a UTC timestamp (2026-08-01 -> `2026-07-31T21:00:00Z`). Wrong formats, impossible days and future dates are left empty and listed in `reports/invalid_dates.csv`; the row is kept.

Phones shared by several facilities (clinics in one building sharing a reception number) are **not** merged; they are flagged (`phone_share_type`) and explained in `reports/shared_phone_review.csv`.

## 6. Figures
Drawn with pandas by the pipeline; one finding each (also in `reports/visualization_notes.md`):
<!-- FIGURES:START -->
1. **Facilities per district** (`reports/figures/facilities_per_district.png`): 439 of 690 facilities (64%) have no district or governorate in any source, so this chart shows only the located minority; the largest group is Cairo (185 facilities).
2. **Top 15 specialties** (`reports/figures/top_specialties.png`): Only 218 of 690 facilities (32%) have a mapped specialty; Dentistry is the most common (35 facilities).
3. **Facilities found in one, two or three sources** (`reports/figures/facilities_by_source_count.png`): 638 facilities appear in one source, 45 in two and 7 in all three; single-source facilities are mostly a coverage finding (OSM maps far more clinics than the other sources list).
4. **Share of missing values per column, before and after cleaning** (`reports/figures/missing_values_before_after.png`): After cleaning, 'phone' is the emptiest column (86% missing) and phone is missing in 86% of rows; nothing is filled from nothing. District falls only where a source states the governorate (GeoNames).
5. **Main numeric column (longitude) before and after cleaning** (`reports/figures/longitude_before_after.png`): Before cleaning longitudes span 28.97-34.16 (n=687); after cleaning they span 30.91-31.81 (n=591), because records outside the Greater Cairo box were rejected.
6. **Rows matched in the main merge vs rows found in only one source** (`reports/figures/merge_match_counts.png`): OSM-GeoNames merge: 30 pairs matched, 419 OSM records and 112 GeoNames records had no partner; every confirmed match was one-to-one.
<!-- FIGURES:END -->

## 7. Limitations
- **District/governorate is mostly unknown**: only a minority of OSM records carry an address tag, and we never infer an area from coordinates. Charts per district describe only the located minority.
- Name similarity is character based (no transliteration): an Arabic name in one source and an English name in the other cannot be compared, so some facilities that exist in two sources may still appear as two (see the review file).
- OSM-only facilities are mostly a **coverage finding** (OSM maps many clinics that GeoNames does not list), but a part could be missed matches.
- GeoNames has no phones or specialties; Wikipedia has no coordinates, phones or districts and its "Specialized hospitals" section has no city.
- Only two date fields exist (OSM `check_date`, 33 records; GeoNames `modification_date`, 194 records). They say when a record was last checked or edited, not when the facility opened.
- None of the sources is a complete official register of healthcare providers.

## 8. Team roles (6 members)
Each member owns one part, wrote its code and is ready to explain it. Shared helpers: `src/wrangling_utils.py` (text functions: member 3, phone functions: member 4, date function: member 5).

| # | Member | Part | Files owned |
|---|--------|------|-------------|
| 1 | [student name] | Files and profiling lead | `src/ingestion.py`, `src/geonames.py`, `src/manifest.py`, `data/raw/`, `reports/source_evaluation.md`, `reports/data_quality_report.md` |
| 2 | [student name] | API and integration lead | `src/overpass.py`, `src/http_client.py`, `src/integration_stage.py` (merges), `reports/integration_report.md` |
| 3 | [student name] | Scraping and text lead | `src/wikipedia_scraper.py`, `src/wikipedia_stage.py`, `src/text_processing.py`, `data/reference/specialty_vocabulary.csv`, `tests/test_wrangling_utils.py` (text, scraper, robots) |
| 4 | [student name] | Cleaning lead | `src/cleaning_stage.py`, `data/interim/*_clean.csv`, `data/rejected/`, `reports/cleaning_changelog.csv`, `reports/duplicate_review.csv`, `reports/shared_phone_review.csv` |
| 5 | [student name] | Dates and transformation lead | `parse_source_date` and the date conversion, `reports/invalid_dates.csv`, link and district tables in `src/integration_stage.py`, `src/figures_stage.py`, `reports/figures/`, `reports/visualization_notes.md` |
| 6 | [student name] | Validation and publishing lead | `src/pipeline.py`, `pipeline.py`, `src/validation_stage.py`, `src/publish_stage.py`, `config.yaml`, `requirements.txt`, `schedule.md`, `README.md`, `reports/validation_report.md`, `data/final/`, `logs/` |
