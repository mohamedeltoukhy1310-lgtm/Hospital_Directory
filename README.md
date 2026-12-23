# Hospital_Directory
# Greater Cairo Hospital & Clinic Directory
## 1. Project Overview

The **Greater Cairo Hospital & Clinic Directory** is a data wrangling project that aims to build a structured and reliable directory of hospitals and clinics across Cairo and Giza, Egypt.

The project collects healthcare facility information from three different public data sources, cleans and standardizes the collected records, identifies duplicate facilities, integrates matching records, and produces a unified dataset for further analysis.

The final directory provides information such as facility names, locations, contact numbers, healthcare specialties, and source coverage.

The project follows a complete data wrangling pipeline:

**Data Collection → Data Cleaning → Deduplication → Data Integration → Validation → Visualization → Publishing**

### Main Objectives

- Collect healthcare facility data from multiple public sources.
- Improve data consistency and reliability.
- Standardize Egyptian phone numbers into international format.
- Handle Arabic and English text variations.
- Detect and resolve duplicate records.
- Establish a clear policy for missing and invalid values.
- Preserve rejected records and document rejection reasons.
- Ensure complete data traceability and row-count reconciliation.
- Produce a unified and analysis-ready healthcare directory.

---

## 2. Data Sources

The project uses three independent data sources:

| Source | Collection Method | Main Information |
|---|---|---|
| OpenStreetMap (OSM) | Overpass API | Hospitals, clinics, names, coordinates, phone numbers, and specialties |
| GeoNames | Downloadable dataset | Hospital locations, names, and geographic information |
| Wikipedia | Web Scraping | Hospital names and their associated cities or regions |

Each source has different data structures, formats, and quality issues. Therefore, separate preprocessing and cleaning procedures were applied before integration.

Raw source files are preserved in `data/raw/` to maintain data provenance and reproducibility.

---

## 3. My Contribution – Data Cleaning & Deduplication

**Role: Cleaning Lead (Member 4)**

My main responsibility was implementing the data cleaning and deduplication stage of the project. This stage transforms the extracted raw records into standardized datasets that can be safely used by the integration and validation stages.

My work includes the following tasks:

### 3.1 Phone Number Standardization

One of the major data quality problems was the inconsistent representation of Egyptian phone numbers across the collected sources.

Phone numbers appeared in different formats, including:
- Arabic-Indic digits and Western digits.
- Numbers containing spaces, dashes, and special characters.
- Local Egyptian phone number formats.
- International formats with country codes.
- Multiple phone numbers stored in a single field.

To address these issues, I implemented a phone normalization process that:

1. Converts Arabic-Indic digits into standard Western digits.
2. Removes unnecessary spaces, separators, and non-numeric characters.
3. Identifies Egyptian mobile and landline number patterns.
4. Handles local numbers and international prefixes.
5. Converts valid Egyptian numbers into the international E.164-style format using the `+20` country code.
6. Separates hotline numbers from regular contact numbers.
7. Identifies invalid and incomplete phone numbers without inventing missing digits.

**Example:**

| Original Number | Standardized Number |
|---|---|
| 01006776555 | +201006776555 |
| ٠١٠٠٦٧٧٦٥٥٥ | +201006776555 |
| +20 100 677 6555 | +201006776555 |

Hotline numbers are stored separately and are not used as unique identifiers for duplicate detection because they may be shared by multiple facilities.

Incomplete numbers are not automatically completed because guessing missing area codes could introduce incorrect contact information.

### 3.2 Duplicate Detection and Removal

Another major responsibility was identifying duplicate facility records within each source.

Duplicate detection uses two main indicators:

- **Phone Number Matching:** Records sharing the same valid phone number are investigated as potential duplicates.
- **Name Similarity and Geographic Distance:** Records with highly similar names (similarity score ≥ 0.88) and a geographic distance of no more than 200 meters are considered potential confirmed duplicates.

The Haversine distance calculation is used to measure the geographic distance between facility coordinates.

The deduplication process distinguishes between:

- **Confirmed duplicates:** Records satisfying the defined matching rules.
- **Potential duplicates:** Records requiring further investigation because of conflicting phone numbers, different names, or moderate name similarity.
- **Independent facilities:** Records that do not satisfy the duplicate detection criteria.

When duplicate records are confirmed, available information can be consolidated into the retained record.

Rejected duplicate records are preserved in the rejected datasets, with their corresponding rejection reasons and duplicate references.

Importantly, similar names alone are not sufficient to merge two facilities.

### 3.3 Fuzzy Matching Review

Exact string matching is not sufficient for identifying duplicate healthcare facilities because facility names may contain spelling variations, formatting differences, or Arabic text variations.

Therefore, I worked with similarity-based matching rules to identify potentially related records.

The matching process considers:

- Normalized facility names.
- Arabic text normalization.
- Character-based name similarity.
- Geographic proximity.
- Shared phone numbers.

Arabic text normalization helps reduce differences caused by alternative Arabic letter forms, diacritics, and inconsistent spacing.

The system generates a review table containing:

- Record IDs.
- Facility names.
- Name similarity scores.
- Geographic distances.
- Shared phone numbers.
- Matching classifications.
- Reasons for flagging each pair.
- A decision field for review outcomes.

Ambiguous matches are flagged for human inspection instead of being automatically merged.

The main review output is:

`reports/duplicate_review.csv`

This approach reduces the risk of incorrectly merging two different healthcare facilities.

### 3.4 Missing Value Policy

A consistent missing-value policy was established to protect the accuracy of the final dataset.

The main principle is:

**Missing information should remain missing unless reliable information from a confirmed duplicate record is available.**

The applied policy includes:

- Missing facility names are not invented.
- Missing phone numbers are not generated or guessed.
- Missing specialties are not assigned without supporting information.
- Missing district information is not inferred from coordinates.
- Missing values may only be filled using information from another record confirmed to represent the same facility.
- Invalid or incomplete values are handled according to their specific validation rules.

This prevents the introduction of fabricated or misleading information into the final directory.

### 3.5 Cleaning Changelog

To maintain transparency and traceability, I implemented:

`reports/cleaning_changelog.csv`

This file documents the transformations applied during the cleaning stage.

It records:

- Source dataset.
- Cleaning operation.
- Affected column.
- Applied transformation rule.
- Number of affected records.
- Example values before cleaning.
- Example values after cleaning.

The changelog makes the cleaning process reproducible and allows other team members to understand how the original data was transformed.

### 3.6 Rejected Records Management

Instead of permanently deleting invalid records, I implemented a rejection mechanism that preserves excluded records in separate CSV files.

The rejected records are stored in:

- `data/rejected/osm_rejected.csv`
- `data/rejected/geonames_rejected.csv`
- `data/rejected/wikipedia_rejected.csv`

Each rejected record retains its original record identifier and includes a `reject_reason` field explaining why it was excluded.

Examples of rejection reasons include:

- `missing_name`
- `missing_or_invalid_coordinates`
- `outside_greater_cairo_bbox`
- `not_human_healthcare`
- `dedup_reject_confirmed_duplicates`
- `empty_or_too_short_name`
- `non_facility_entry`

This ensures that excluded records remain available for auditing and future review.

### 3.7 Data Reconciliation and Integrity

An essential part of my responsibility was ensuring that no input records disappeared silently during cleaning.

For every source, the following reconciliation rule is applied:

**Raw Input Rows = Cleaned Rows + Rejected Rows**

The pipeline calculates the number of input, cleaned, and rejected records for each source and stores the results in:

`reports/row_counts_cleaning.csv`

A validation assertion checks that the equation holds for every source.

If the reconciliation fails, the cleaning stage raises an error rather than silently continuing.

This provides record-level accountability and ensures that every input row is accounted for.

---

## 4. Files and Modules I Worked On

The main files associated with my contribution are:

| File | Responsibility |
|---|---|
| `src/cleaning_stage.py` | Main cleaning, deduplication, rejection, and reconciliation logic |
| `src/wrangling_utils.py` | Shared phone normalization and supporting cleaning utilities |
| `data/interim/osm_clean.csv` | Cleaned OpenStreetMap records |
| `data/interim/geonames_clean.csv` | Cleaned GeoNames records |
| `data/interim/wikipedia_clean.csv` | Cleaned Wikipedia records |
| `data/rejected/` | Preserved rejected records with rejection reasons |
| `reports/cleaning_changelog.csv` | Documentation of cleaning operations |
| `reports/duplicate_review.csv` | Potential duplicate pairs and review information |
| `reports/shared_phone_review.csv` | Records sharing phone numbers |
| `reports/row_counts_cleaning.csv` | Raw, cleaned, and rejected row reconciliation |
| `notebooks/Cleaning_Deduplication.ipynb` | Cleaning and deduplication development notebook |
| `logs/cleaning.log` | Cleaning-stage execution logs |

---

## 5. Final Project Outputs

The complete pipeline produces the following main outputs:

- `data/final/facilities.csv`: Unified healthcare facilities dataset.
- `data/final/facility_specialty_link.csv`: Facility-to-specialty relationships.
- `data/final/district_specialty_counts.csv`: Specialty distribution across districts.
- `data/final/data_dictionary.csv`: Description of the final dataset fields.

The project also generates validation reports, data quality reports, integration reports, and six visualizations to support data analysis.

---

## 6. Reproducibility and Quality Assurance

The project includes several mechanisms to ensure reliability:

- Raw data snapshots are preserved.
- SHA-256 hashes are stored in the raw data manifest.
- Cleaning operations are documented.
- Rejected records are preserved with explicit reasons.
- Row-count reconciliation is performed.
- Validation checks are executed before publishing.
- Execution logs are maintained.
- Unit tests are provided for important data transformation functions.

The cleaning stage is designed to produce consistent results from the same raw input files.

---

## 7. Project Limitations

Although several cleaning and matching techniques were implemented, some limitations remain:

- Different transliterations of Arabic and English facility names may prevent some matches.
- Some facilities have incomplete or unavailable contact information.
- Shared reception numbers may belong to multiple facilities in the same building.
- Some potential duplicate pairs require human verification.
- Missing district information cannot always be recovered from the available sources.
- The original sources may contain outdated or incomplete information.

These limitations are documented rather than hidden to maintain transparency about the quality of the final dataset.

---

## 8. Conclusion

This project demonstrates how multiple heterogeneous public datasets can be transformed into a unified and structured healthcare directory through systematic data wrangling.

My contribution focused on improving data quality through phone number standardization, duplicate detection, fuzzy matching support, missing-value handling, rejection management, cleaning documentation, and row-count reconciliation.

These operations provide a reliable foundation for the subsequent data integration, validation, visualization, and publishing stages.
