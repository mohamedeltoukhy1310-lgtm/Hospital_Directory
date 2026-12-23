# Integration Report

Generated: 2026-12-15 20:32:26 UTC

## 1. Inputs and keys
Inputs are the cleaning stage's clean files: OSM 449 rows, GeoNames 142 rows, Wikipedia 158 rows.
There is **no shared ID** between the sources, so facilities are matched on evidence:
- **OSM <-> GeoNames:** normalised name (`match_key`: Arabic normalisation, generic words such as "hospital/مستشفى" removed) + distance <= 300 m. Phone is used when both sides have one (GeoNames has none, so it rarely applies here).
- **Wikipedia <-> the rest:** Wikipedia has no coordinates or phones, so only the normalised name (similarity >= 0.92) and a compatible city (Cairo/Giza) are available. These matches are labelled `name_only` in `match_basis`.
- Similarity: difflib ratio; Arabic names compared with Arabic, English with English. Hotlines are excluded from phone matching.

## 2. Key relationship check before each merge
Before any pair is merged, the confirmed candidates are classified by the relationship between the two keys. **Only one-to-one pairs are merged**; the others were moved to review.

| stage                           |   rows_left |   rows_right |   candidate_pairs |   confirmed_candidates |   one_to_one |   one_to_many |   many_to_one |   many_to_many |   merged_pairs |   review_pairs |   near_but_different_names |   left_only |   right_only |   rows_before |   rows_after |
|:--------------------------------|------------:|-------------:|------------------:|-----------------------:|-------------:|--------------:|--------------:|---------------:|---------------:|---------------:|---------------------------:|------------:|-------------:|--------------:|-------------:|
| 1: OSM <-> GeoNames             |         449 |          142 |                41 |                     30 |           30 |             0 |             0 |              0 |             30 |             11 |                        140 |         419 |          112 |           591 |          561 |
| 2: (OSM+GeoNames) <-> Wikipedia |         561 |          158 |               131 |                     45 |           29 |             4 |             4 |              8 |             29 |            102 |                          0 |         532 |          129 |           719 |          690 |

## 3. Row counts before and after
| item                                                                 |   rows |
|:---------------------------------------------------------------------|-------:|
| input records (OSM + GeoNames + Wikipedia, after cleaning)           |    749 |
| records merged into another record (duplicates across sources)       |     59 |
| facilities in facilities_merged.csv                                  |    690 |
| check: input - merged = facilities                                   |    690 |
| facility-specialty link rows (separate table, not part of the count) |    310 |

Each input record ends up in exactly one facility (`source_record_ids` in `facilities_merged.csv` lists them). `input - merged = facilities`.

## 4. Facilities by number of sources
|   n_sources | source_combo               |   n_facilities |
|------------:|:---------------------------|---------------:|
|           1 | OSM                        |            400 |
|           1 | Wikipedia                  |            129 |
|           1 | GeoNames                   |            109 |
|           2 | OSM + GeoNames             |             23 |
|           2 | OSM + Wikipedia            |             19 |
|           2 | GeoNames + Wikipedia       |              3 |
|           3 | OSM + GeoNames + Wikipedia |              7 |

Figures: `reports/figures/facilities_by_source_count.png`, `reports/figures/merge_match_counts.png`.

## 5. Facilities found in only one source (kept, not dropped)
- Only in OpenStreetMap: **400**
- Only in GeoNames: **109**
- Only in Wikipedia: **129** (of which 129 have no known location; the Wikipedia "Specialized hospitals" section lists no city)
- Facilities without coordinates: 129

How to read them: a facility that exists only in OSM is mostly a **coverage finding** (OSM is the largest and most detailed source, while GeoNames lists only a few hospitals and the Wikipedia list is short), not necessarily a defect. Part of the single-source rows can also be a **missed match** because of naming differences; those risky cases are listed in `reports/integration_match_review.csv`.

## 6. Pairs needing a human decision
`reports/integration_match_review.csv` has 113 pairs (column `decision` is empty for the team): 16 are ambiguous (not one-to-one), 0 are close together but have names that cannot be compared (Arabic on one side and English on the other). They were **not merged**, so no facility was lost or wrongly combined.

## 7. Phones shared by several facilities (for the validation stage)
9 phone numbers appear on more than one facility (24 facilities). They are **not merged** (different names), but each is explained in `phone_share_type`:
| share_type           |   phones |
|:---------------------|---------:|
| same_location_<=300m |        9 |
Details: `reports/shared_phone_review.csv`. `same_location` = clinics/doctors in one building sharing a reception number (a real-world explanation); `different_locations` needs a manual look.

## 8. Other outputs
- `data/interim/facility_specialty_link.csv`: 310 rows (218 facilities have at least one specialty).
- `data/interim/district_specialty_counts.csv`: facilities per district (district, else governorate) and specialty.

## 9. Limitations
- `district` is empty for most OSM records and OSM has no governorate, so `district_or_governorate` is unknown for many facilities (439 of 690); we do not guess an area from coordinates. The district figure should state this.
- Name similarity is character based (no transliteration), so an Arabic name in one source and an English name in the other cannot be compared; only distance/phone can connect them.
- Wikipedia matches rely on the name only; common names (e.g. "Al-Salam Hospital") can belong to several branches, which is why one-to-many cases are sent to review.
- Coordinates and districts come from OSM first, then GeoNames; GeoNames has only a governorate, so `district` is often empty and the governorate is used instead (`district_or_governorate`).
