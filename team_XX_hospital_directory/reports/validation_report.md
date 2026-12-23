# Validation Report

Generated: 2026-12-15 20:32:26 UTC

**19 of 19 checks passed.**

| # | check | passed | failing_rows | detail |
|--:|---|:-:|--:|---|
| 1 | raw files match the SHA-256 hashes in MANIFEST.csv | yes | 0 | 4 manifest files re-hashed |
| 2 | manifest timestamps are valid UTC (ISO 8601, ending in Z, not in the future) | yes | 0 | retrieved_at_utc of every raw file |
| 3 | all 3 sources contribute rows (OpenStreetMap, GeoNames, Wikipedia) | yes | 0 | all present |
| 4 | per source: raw rows = clean rows + rejected rows | yes | 0 |        source input_rows clean_rows rejected_rows reconciles OpenStreetMap        493        449            44       True      GeoNames        194        142    |
| 5 | clean records - merged duplicates = facilities | yes | 0 | 749 clean - 59 merged = 690; facilities file has 690 |
| 6 | every clean record is in exactly one facility | yes | 0 |  |
| 7 | facility_id is unique and not empty | yes | 0 |  |
| 8 | every facility has a name | yes | 0 |  |
| 9 | n_sources (1-3) equals the number of source flags | yes | 0 |  |
| 10 | phone_primary has valid international format (+20...) | yes | 0 | 101 facilities have a phone |
| 11 | every number in phones_all has valid international format | yes | 0 |  |
| 12 | source dates (osm_check_date_utc, geonames_modified_utc) are UTC timestamps and not in the future | yes | 0 | 173 dates checked |
| 13 | every raw date is converted to UTC or listed in invalid_dates.csv | yes | 0 | 227 converted, 0 invalid, 0 logged in reports/invalid_dates.csv |
| 14 | coordinates are inside the Greater Cairo bounding box | yes | 0 | 561 of 690 facilities have coordinates |
| 15 | no phone shared by two facilities without an explanation | yes | 0 | 9 shared phones on 24 facilities; explained = same building (<=300 m), see reports/shared_phone_review.csv |
| 16 | every rejected row has a reject_reason | yes | 0 | 220 rejected rows in data/rejected/ |
| 17 | link table: every specialty is in the controlled vocabulary | yes | 0 | 28 canonical specialties |
| 18 | link table: facility_id exists in facilities and (facility, specialty) is unique | yes | 0 |  |
| 19 | facility_type is one of the allowed values | yes | 0 |  |

## Failed checks
None.
