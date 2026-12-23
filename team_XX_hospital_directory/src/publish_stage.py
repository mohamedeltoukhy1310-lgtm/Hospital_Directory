"""Stage 5c - publish: data/final/*, data_dictionary.csv, row-count summary and the auto-filled parts of README.md."""
import logging
import re
import shutil
from pathlib import Path

import pandas as pd

log = logging.getLogger("publish_stage")

FAC_DICT = {
    "facility_id": ("text", "Stable unique ID of the facility (fac_#####), one row per real-world facility.", "Primary key"),
    "name_display": ("text", "Name to show: OSM name first, then Wikipedia, then GeoNames.", ""),
    "name_ar": ("text", "Arabic name (OSM, else GeoNames Arabic alternate name).", "Original spelling kept; normalised only inside matching keys"),
    "name_en": ("text", "English name (OSM, else Wikipedia, else GeoNames ascii name).", "GeoNames ascii names are transliterations"),
    "facility_type": ("text", "hospital or clinic.", "hospital | clinic"),
    "latitude": ("float", "WGS84 latitude in degrees.", "OSM first, then GeoNames; inside Greater Cairo box"),
    "longitude": ("float", "WGS84 longitude in degrees.", "OSM first, then GeoNames; inside Greater Cairo box"),
    "district": ("text", "District from OSM addr tags (district, suburb, city district, subdistrict, neighbourhood).", "Empty for most facilities; never guessed"),
    "governorate": ("text", "Cairo or Giza when a source states it (OSM address tag, GeoNames admin code, Wikipedia section).", "Never guessed from coordinates"),
    "district_or_governorate": ("text", "district, else governorate; used for the district charts.", ""),
    "phone_primary": ("text", "First valid phone in international format +20XXXXXXXXXX.", "Incomplete numbers are not completed"),
    "phones_all": ("text", "All valid phones, separated by ' | '.", ""),
    "hotlines": ("text", "Short hotline numbers (5 digits, e.g. 16xxx), separated by ' | '.", "Not used for matching"),
    "phone_shared_with": ("text", "Other facility_id values that have the same phone_primary.", ""),
    "phone_share_type": ("text", "same_location_<=300m (clinics in one building) or different_locations.", ""),
    "specialty_canonical": ("text", "Specialties from the controlled vocabulary, separated by ';'. One row per specialty is in the link table.", ""),
    "specialty_unmapped": ("text", "Specialty words not in the vocabulary (kept, not invented).", ""),
    "in_osm": ("bool", "Facility has a record in OpenStreetMap.", ""),
    "in_geonames": ("bool", "Facility has a record in GeoNames.", ""),
    "in_wikipedia": ("bool", "Facility has a record in Wikipedia.", ""),
    "n_sources": ("int", "Number of sources that contain the facility (1-3).", "1 | 2 | 3"),
    "source_combo": ("text", "Which sources, e.g. 'OSM + GeoNames'.", ""),
    "n_source_records": ("int", "Number of clean source records merged into this facility.", ""),
    "source_record_ids": ("text", "record_id values of the merged source records (trace back to raw).", "osm:type:id | geonames:id | wiki:n"),
    "match_basis": ("text", "Evidence used to merge sources (name+distance, +phone, name_only).", "Empty when the facility is in one source"),
    "location_status": ("text", "known = has coordinates; unknown = Wikipedia entry with no location.", ""),
    "wikipedia_section": ("text", "City/section heading under which Wikipedia lists the facility.", ""),
    "wikipedia_url": ("text", "Link of the Wikipedia entry.", ""),
    "osm_check_date_utc": ("datetime (UTC)", "Latest OSM check_date of the facility (day read as local midnight Africa/Cairo, stored as UTC).", "ISO 8601, ends in Z; empty if OSM has no check_date"),
    "geonames_modified_utc": ("datetime (UTC)", "GeoNames modification_date (day read as local midnight Africa/Cairo, stored as UTC).", "ISO 8601, ends in Z; empty if the facility is not in GeoNames"),
    "merged_duplicate_ids": ("text", "Duplicates inside one source that were merged into this record during cleaning.", ""),
}
LINK_DICT = {
    "facility_id": ("text", "Foreign key to facilities.facility_id.", ""),
    "specialty": ("text", "One specialty from the controlled vocabulary.", ""),
    "specialty_source": ("text", "Sources that state this specialty for the facility.", ""),
    "name_display": ("text", "Facility name (copied for readability).", ""),
    "district_or_governorate": ("text", "Facility district or governorate (copied).", ""),
}
DS_DICT = {
    "district_or_governorate": ("text", "District, else governorate, else (unknown).", ""),
    "specialty": ("text", "Specialty or '(no specialty)'.", ""),
    "n_facilities": ("int", "Number of distinct facilities.", ""),
}


def _dictionary(table, df, spec):
    rows = []
    for c in df.columns:
        t, d, n = spec.get(c, ("text", "", ""))
        ex = df[c].dropna().astype(str)
        rows.append(dict(table=table, column=c, type=t, description=d, notes=n,
                         pct_missing=round(100 * df[c].isna().mean(), 1), example=ex.iloc[0][:60] if len(ex) else ""))
    return rows


def _replace(text, tag, body):
    pat = re.compile(rf"(<!-- {tag}:START -->).*?(<!-- {tag}:END -->)", re.S)
    return pat.sub(lambda m: f"{m.group(1)}\n{body}\n{m.group(2)}", text)


def run(root, cfg, fig_notes):
    root = Path(root)
    P = {k: root / v for k, v in cfg["paths"].items()}
    P["final"].mkdir(parents=True, exist_ok=True)
    fac = pd.read_csv(P["interim"] / "facilities_merged.csv", dtype=str, encoding="utf-8-sig")
    link = pd.read_csv(P["interim"] / "facility_specialty_link.csv", dtype=str, encoding="utf-8-sig")
    ds = pd.read_csv(P["interim"] / "district_specialty_counts.csv", dtype=str, encoding="utf-8-sig")

    fac.to_csv(P["final"] / "facilities.csv", index=False, encoding="utf-8-sig")
    shutil.copyfile(P["interim"] / "facility_specialty_link.csv", P["final"] / "facility_specialty_link.csv")
    shutil.copyfile(P["interim"] / "district_specialty_counts.csv", P["final"] / "district_specialty_counts.csv")
    dd = pd.DataFrame(_dictionary("facilities.csv", fac, FAC_DICT) + _dictionary("facility_specialty_link.csv", link, LINK_DICT)
                      + _dictionary("district_specialty_counts.csv", ds, DS_DICT))
    dd.to_csv(P["final"] / "data_dictionary.csv", index=False, encoding="utf-8-sig")

    # ---- row counts (raw -> clean/rejected -> facilities)
    cnt = pd.read_csv(P["reports"] / "row_counts_cleaning.csv")
    man = pd.read_csv(P["raw"] / "MANIFEST.csv", encoding="utf-8-sig")
    geo_all = int(man.loc[man.file.str.endswith(".txt") & man.file.str.contains("geonames"), "rows"].max())
    flags = {"OpenStreetMap": "in_osm", "GeoNames": "in_geonames", "Wikipedia": "in_wikipedia"}
    cnt["facilities_containing_source"] = [int((fac[flags[s]] == "True").sum()) for s in cnt.source]
    cnt = cnt.rename(columns={"input_rows": "raw_rows_used", "clean_rows": "clean_rows", "rejected_rows": "rejected_rows"})
    merged_away = int((pd.to_numeric(fac.n_source_records) - 1).sum())
    total_clean = int(cnt.clean_rows.sum())
    cnt[["source", "raw_rows_used", "rejected_rows", "clean_rows", "facilities_containing_source", "reconciles"]].to_csv(
        P["reports"] / "row_counts_summary.csv", index=False)
    tbl = ["| Source | Raw rows used | Rejected (with reason) | Clean | Facilities that contain it |", "|---|--:|--:|--:|--:|"]
    for _, r in cnt.iterrows():
        tbl.append(f"| {r.source} | {r.raw_rows_used} | {r.rejected_rows} | {r.clean_rows} | {r.facilities_containing_source} |")
    rc = "\n".join(tbl) + (
        f"\n\n**How it reconciles.** Per source: raw rows used = clean + rejected (checked by validation). "
        f"Across sources: {total_clean} clean records - {merged_away} records merged into a facility from another source = **{len(fac)} final facilities**. "
        f"The specialty link table has {len(link)} rows (one per facility and specialty) and is a separate table, so it is not part of this count. "
        f"GeoNames note: EG.txt has {geo_all:,} rows; the {int(cnt.loc[cnt.source == 'GeoNames', 'raw_rows_used'].iloc[0])} hospital rows (feature code HSP) are the input of the cleaning stage.")
    figs = []
    for i in range(1, 7):
        f, note, title = fig_notes[i]
        figs.append(f"{i}. **{title}** (`reports/figures/{f}`): {note}")
    readme = root / "README.md"
    text = readme.read_text(encoding="utf-8")
    text = _replace(text, "ROWCOUNTS", rc)
    text = _replace(text, "FIGURES", "\n".join(figs))
    text = _replace(text, "FINALSHAPE", f"Final file `data/final/facilities.csv`: **{len(fac)} rows x {fac.shape[1]} columns** "
                    f"(+ `facility_specialty_link.csv` {len(link)} rows, `district_specialty_counts.csv` {len(ds)} rows).")
    readme.write_text(text, encoding="utf-8")
    log.info("Published data/final: %d facilities x %d columns; link %d rows", len(fac), fac.shape[1], len(link))
    return {"facilities": len(fac), "columns": fac.shape[1], "link_rows": len(link)}
