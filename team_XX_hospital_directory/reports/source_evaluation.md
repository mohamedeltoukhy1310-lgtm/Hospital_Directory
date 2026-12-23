# Source Evaluation

Project: Greater Cairo Hospital & Clinic Directory  
Scope: data collection & ingestion

## 1. OpenStreetMap (Overpass API)

**What we collect:** hospital and clinic objects located inside the Cairo and Giza governorate areas. The query looks for `amenity=hospital`, `amenity=clinic`, `healthcare=hospital`, and `healthcare=clinic`.

| Evaluation dimension | Assessment |
|---|---|
| Reliability | Useful community-maintained geographic data. Individual records can vary in accuracy and update frequency. |
| Readability | The API returns structured JSON. Tags are stored as key-value pairs. |
| Cleanliness | Names may be Arabic or English; phone numbers and specialty values may be missing or stored in different formats. |
| Longevity | The public Overpass endpoint and OSM data are available for ongoing use, but query performance depends on server load and service policy. |

**Main defects / limitations**
- Not every hospital or clinic is necessarily mapped.
- Some objects have no name, phone number, or specialty.
- One facility may be represented as a node, way, or relation.
- Some tags are inconsistent or use different keys.
- Public Overpass servers can return timeouts or rate-limit responses.

**Collection controls**
- Use a descriptive `User-Agent` with the team's contact email.
- Set a request timeout.
- Retry temporary failures with increasing waits.
- Save the original JSON response unchanged.
- Later offline runs read the saved response and do not contact the API.

**Attribution:** © OpenStreetMap contributors. OpenStreetMap data is available under the Open Database License (ODbL). See https://www.openstreetmap.org/copyright.

## 2. GeoNames Egypt Download

**What we collect:** the official Egypt country extract (`EG.zip`). The original archive and its extracted `EG.txt` are preserved. A working CSV is then created for records with `feature_class = S` and `feature_code = HSP`.

| Evaluation dimension | Assessment |
|---|---|
| Reliability | A recognized geographic gazetteer with a documented tab-delimited schema. |
| Readability | UTF-8, tab-delimited text. The file has no header row, so the column names must be assigned from the official README. |
| Cleanliness | Alternate names are packed into one comma-separated field; records may have missing or outdated attributes. |
| Longevity | Country extracts are published for download and can be refreshed, but the snapshot date must be recorded. |

**Main defects / limitations**
- The file has no header row.
- `alternatenames` contains multiple names in one field.
- It is a geographic gazetteer, not a complete official register of healthcare providers.
- The extract may omit facilities or contain records that need later verification.
- `HSP` means hospital. `HSPC` means a clinic associated with a hospital; the hospital-only filter uses `HSP` as required by this role's extraction step.

**Collection controls**
- Download the original ZIP archive without editing it.
- Extract `EG.txt` byte-for-byte from the ZIP into `data/raw`.
- Read the file with the 19 column names documented in GeoNames `readme.txt`.
- Keep the original columns and values in the working hospital CSV; do not normalize names or phone numbers in the ingestion stage.
- Record the ZIP and extracted text file in `MANIFEST.csv`.

**License:** GeoNames data is provided under Creative Commons Attribution 4.0 (CC BY 4.0). See https://creativecommons.org/licenses/by/4.0/.

## 3. Why both sources are used

OpenStreetMap contributes facility-oriented mapping information, including coordinates and tags such as phone and specialty when available. GeoNames provides an independent geographic gazetteer with a feature-code classification. Using both sources gives the later team stages more opportunities to compare coverage and identify facilities that appear in only one source.

Neither source should be treated as a complete or authoritative hospital register. Differences between the sources are findings to report, not a reason to silently discard records.

## 4. References

- GeoNames README: https://download.geonames.org/export/dump/readme.txt
- GeoNames feature codes: https://www.geonames.org/export/codes.html
- GeoNames Egypt archive: https://download.geonames.org/export/dump/EG.zip
- Overpass API: https://wiki.openstreetmap.org/wiki/Overpass_API
- OSM hospital tag: https://wiki.openstreetmap.org/wiki/Tag:amenity=hospital
- OSM clinic tag: https://wiki.openstreetmap.org/wiki/Tag:amenity=clinic
- OpenStreetMap copyright and license: https://www.openstreetmap.org/copyright

## 5. Wikipedia "List of hospitals in Egypt" (scraped list)

**What we collect:** the hospital names listed under each city heading of https://en.wikipedia.org/wiki/List_of_hospitals_in_Egypt (HTML page, scraped politely, saved once in `data/raw/` and read from there afterwards).

| Evaluation dimension | Assessment |
|---|---|
| Reliability | Volunteer-edited list; no references per hospital and no guarantee of completeness. Useful as a third, independent opinion on which facilities exist. |
| Readability | Plain HTML headings and bullet lists; the city is the nearest heading above each item, so it must be kept while scraping. |
| Cleanliness | Items can contain footnote marks, extra text after a comma (location hints), group labels instead of hospitals, and names spelled differently from OSM/GeoNames. |
| Longevity | The page can change at any time, so the dated raw snapshot and its hash are what make the run reproducible. |

**Main defects / limitations**
- National list: most sections are outside Greater Cairo and are rejected as `outside_scope_section`.
- No coordinates, phone numbers or districts; the "Specialized hospitals" section has no city.
- Some items are group labels, not facilities (rejected as `non_facility_entry`).
- The page also holds lists that are not hospitals: reference lists and navigation boxes with country names, "Category" and "Portal" links. The first version of the scraper read them as hospitals (139 of 421 rows); the scraper now ignores everything below the *References* heading, navigation boxes and category links (282 list entries remain; covered by `tests/test_wrangling_utils.py`).

**Collection controls (ethics):** the code reads `robots.txt` first and stops if the page is forbidden (`check_robots` in `src/wikipedia_stage.py`), waits at least 1 second between requests, sends a descriptive User-Agent with the team's contact e-mail, makes a single request (no crawling of individual hospital pages), uses no login, and caches the snapshot with its SHA-256 in `MANIFEST.csv`; every later run reads the cache, never the live site.

**License:** Wikipedia text is available under CC BY-SA 4.0.
