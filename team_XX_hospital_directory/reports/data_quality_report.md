# Data Quality Report — Cleaning & Deduplication

Generated: 2026-12-15 20:32:13 UTC

## 1. Row counts (input = clean + rejected)
| source        |   input_rows |   clean_rows |   rejected_rows | reconciles   |
|:--------------|-------------:|-------------:|----------------:|:-------------|
| OpenStreetMap |          493 |          449 |              44 | True         |
| GeoNames      |          194 |          142 |              52 | True         |
| Wikipedia     |          282 |          158 |             124 | True         |

## 2. Rejected rows by reason
**OpenStreetMap**

```
reject_reason
missing_name                         20
duplicate_of:*                       16
not_human_healthcare (veterinary)     6
outside_greater_cairo_bbox            2
```

**GeoNames**

```
reject_reason
outside_greater_cairo_bbox    50
duplicate_of:*                 2
```

**Wikipedia**

```
reject_reason
outside_scope_section:Alexandria                 58
outside_scope_section:Zagazig                    44
duplicate_of:*                                   12
outside_scope_section:Red Sea                     4
outside_scope_section:Mansoura                    3
non_facility_entry (group label/heading)          1
empty_or_too_short_name                           1
outside_scope_section:South Sinai Governorate     1
```

## 3. Missing values before vs after
| source        | field       |   rows_before |   missing_pct_before |   rows_after |   missing_pct_after |
|:--------------|:------------|--------------:|---------------------:|-------------:|--------------------:|
| OpenStreetMap | name        |           493 |                  4.1 |          449 |                 0   |
| OpenStreetMap | phone       |           493 |                 76.3 |          449 |                77.5 |
| OpenStreetMap | specialty   |           493 |                 68   |          449 |                68.2 |
| OpenStreetMap | district    |           493 |                 93.3 |          449 |                87.3 |
| OpenStreetMap | coordinates |           493 |                  0   |          449 |                 0   |
| GeoNames      | name        |           194 |                  0   |          142 |                 0   |
| GeoNames      | phone       |           194 |                100   |          142 |               100   |
| GeoNames      | specialty   |           194 |                100   |          142 |               100   |
| GeoNames      | district    |           194 |                100   |          142 |                 8.5 |
| GeoNames      | coordinates |           194 |                  0   |          142 |                 0   |
| Wikipedia     | name        |           282 |                  0   |          158 |                 0   |
| Wikipedia     | phone       |           282 |                100   |          158 |               100   |
| Wikipedia     | specialty   |           282 |                100   |          158 |                51.9 |
| Wikipedia     | district    |           282 |                100   |          158 |               100   |
| Wikipedia     | coordinates |           282 |                100   |          158 |               100   |

Note: the denominator changes because rejected rows are removed.

## 4. Phone quality (OpenStreetMap, clean rows)
```
phone_status
missing                         339
valid                           101
hotline_only                      6
invalid_format                    2
incomplete_missing_area_code      1
```
GeoNames and Wikipedia have no phone field. Incomplete numbers (8 digits, no area code) are not completed by guessing.

## 5. Duplicate detection
- Confirmed (merged, duplicates rejected): 19 pairs
- Needs manual review: 51 pairs -> `reports/duplicate_review.csv`
- Rule: same valid phone, or similar name within 200 m. Hotlines (1XXXX) are excluded from phone matching.
- Similar names alone are never merged. Cross-source matching is done in the integration stage.

## 6. Dates (explicit format -> UTC)
| source        | date_column                |   rows |   rows_with_date |   converted_to_utc |   invalid |
|:--------------|:---------------------------|-------:|-----------------:|-------------------:|----------:|
| OpenStreetMap | osm_check_date             |    493 |               33 |                 33 |         0 |
| GeoNames      | geonames_modification_date |    194 |              194 |                194 |         0 |

Rule: OSM `check_date` and the GeoNames `modification_date` column are both `YYYY-MM-DD` (a calendar day, no clock time). We read a day as
local midnight in the row's time zone (`Africa/Cairo`, from the GeoNames `timezone` column; OSM has none, so the same zone) and store it
as a UTC timestamp, e.g. 2026-08-01 -> 2026-07-31T21:00:00Z (Cairo is UTC+3 in summer). Wrong formats, impossible days such as 2026-02-30 and
dates in the future are left empty and listed in `reports/invalid_dates.csv` (0 invalid in this run); the facility row is kept.

## 7. Known limitations
- Greater Cairo bounding box: {'lat_min': 29.7, 'lat_max': 30.4, 'lon_min': 30.8, 'lon_max': 31.9}. Facilities outside it are rejected, not deleted.
- Name similarity is character-based (difflib) after Arabic normalisation. It does not use transliteration, so Arabic vs English names of the same place cannot be compared.
- Specialties not in the specialty vocabulary are kept in `specialty_unmapped` (see `specialty_unmapped_for_review.csv`, built from OpenStreetMap and Wikipedia).
