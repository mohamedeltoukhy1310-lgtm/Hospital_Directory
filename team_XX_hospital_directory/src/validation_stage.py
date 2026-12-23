"""Stage 5a - validation: every check has a name, passed/failed and the number of failing rows."""
import csv
import logging
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .manifest import calculate_sha256

log = logging.getLogger("validation_stage")


def _read(path, **kw):
    path = Path(path)
    return pd.read_csv(path, dtype=str, encoding="utf-8-sig", **kw) if path.exists() else pd.DataFrame()


def run(root, cfg):
    root = Path(root)
    P = {k: root / v for k, v in cfg["paths"].items()}
    V = cfg["validation"]
    fac = _read(P["interim"] / "facilities_merged.csv")
    link = _read(P["interim"] / "facility_specialty_link.csv")
    vocab = _read(root / "data/reference/specialty_vocabulary.csv")
    manifest = _read(P["raw"] / "MANIFEST.csv")
    counts = _read(P["reports"] / "row_counts_cleaning.csv")
    clean = {s: _read(P["interim"] / f"{s}_clean.csv") for s in ("osm", "geonames", "wikipedia")}
    rejected = {s: _read(P["rejected"] / f"{s}_rejected.csv") for s in ("osm", "geonames", "wikipedia")}
    for c in ("latitude", "longitude"):
        fac[c] = pd.to_numeric(fac[c], errors="coerce")

    results = []

    def check(name, failing, detail=""):
        failing = int(failing)
        results.append(dict(check=name, passed=failing == 0, failing_rows=failing, detail=detail))
        log.info("[validation] %-62s %s (failing=%d)", name, "PASS" if failing == 0 else "FAIL", failing)

    # 1-2 raw provenance
    bad = 0
    for _, r in manifest.iterrows():
        f = root / r["file"]
        if not f.exists() or calculate_sha256(f) != r["sha256"]:
            bad += 1
    check("raw files match the SHA-256 hashes in MANIFEST.csv", bad, f"{len(manifest)} manifest files re-hashed")
    bad_ts = 0
    for ts in manifest.get("retrieved_at_utc", []):
        try:
            t = datetime.strptime(str(ts), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            bad_ts += t > datetime.now(timezone.utc)
        except ValueError:
            bad_ts += 1
    check("manifest timestamps are valid UTC (ISO 8601, ending in Z, not in the future)", bad_ts,
          "retrieved_at_utc of every raw file")

    # 3 sources
    missing_src = [s for s in clean if len(clean[s]) == 0]
    check("all 3 sources contribute rows (OpenStreetMap, GeoNames, Wikipedia)", len(missing_src),
          "no rows from: " + ", ".join(missing_src) if missing_src else "all present")

    # 4-6 reconciliation
    nrec = int((counts.reconciles.astype(str) != "True").sum()) if len(counts) else 3
    check("per source: raw rows = clean rows + rejected rows", nrec, counts.to_string(index=False) if len(counts) else "row_counts_cleaning.csv missing")
    n_in = sum(len(v) for v in clean.values())
    merged_away = int((pd.to_numeric(fac.n_source_records) - 1).sum())
    check("clean records - merged duplicates = facilities", abs(n_in - merged_away - len(fac)),
          f"{n_in} clean - {merged_away} merged = {n_in - merged_away}; facilities file has {len(fac)}")
    ids = [x for s in fac.source_record_ids.dropna() for x in s.split(" | ")]
    all_ids = set().union(*[set(v.record_id) for v in clean.values() if len(v)])
    check("every clean record is in exactly one facility", len(ids) - len(set(ids)) + len(all_ids ^ set(ids)))

    # 7-9 identity / names / flags
    check("facility_id is unique and not empty", fac.facility_id.duplicated().sum() + fac.facility_id.isna().sum())
    check("every facility has a name", fac.name_display.isna().sum() + (fac.name_display.fillna("").str.strip() == "").sum())
    flags = fac[["in_osm", "in_geonames", "in_wikipedia"]].apply(lambda c: c.astype(str).eq("True")).sum(axis=1)
    check("n_sources (1-3) equals the number of source flags", ((pd.to_numeric(fac.n_sources) != flags) | ~flags.between(1, 3)).sum())

    # 10 phone format
    ph = fac.phone_primary.dropna()
    check("phone_primary has valid international format (+20...)", (~ph.str.fullmatch(V["phone_regex"])).sum(), f"{len(ph)} facilities have a phone")
    allp = [p.strip() for s in fac.phones_all.dropna() for p in s.split("|") if p.strip()]
    check("every number in phones_all has valid international format", sum(not re.fullmatch(V["phone_regex"], p) for p in allp))

    # dates: explicit format -> UTC, invalid dates logged
    ts_re = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
    now_s = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    dts = pd.concat([fac.get("osm_check_date_utc", pd.Series(dtype=str)), fac.get("geonames_modified_utc", pd.Series(dtype=str))]).dropna()
    check("source dates (osm_check_date_utc, geonames_modified_utc) are UTC timestamps and not in the future",
          (~dts.str.fullmatch(ts_re)).sum() + (dts > now_s).sum(), f"{len(dts)} dates checked")
    dsum = _read(P["reports"] / "date_conversion_summary.csv")
    unlogged = 0 if len(dsum) == 0 else int((pd.to_numeric(dsum.rows_with_date) - pd.to_numeric(dsum.converted_to_utc) - pd.to_numeric(dsum.invalid)).abs().sum())
    inv_file = P["reports"] / "invalid_dates.csv"
    n_inv_logged = len(_read(inv_file)) if inv_file.exists() else -1
    n_inv = 0 if len(dsum) == 0 else int(pd.to_numeric(dsum.invalid).sum())
    check("every raw date is converted to UTC or listed in invalid_dates.csv", unlogged + (1 if n_inv_logged != n_inv else 0),
          f"{int(pd.to_numeric(dsum.converted_to_utc).sum()) if len(dsum) else 0} converted, {n_inv} invalid, {max(n_inv_logged, 0)} logged in reports/invalid_dates.csv")

    # 11 coordinates
    b = V["bbox"]
    ll = fac.dropna(subset=["latitude", "longitude"])
    out = ~(ll.latitude.between(b["lat_min"], b["lat_max"]) & ll.longitude.between(b["lon_min"], b["lon_max"]))
    check("coordinates are inside the Greater Cairo bounding box", out.sum(), f"{len(ll)} of {len(fac)} facilities have coordinates")

    # 12 shared phone
    sh = fac[fac.phone_primary.notna() & fac.phone_primary.duplicated(keep=False)]
    unexplained = sh[~sh.phone_share_type.fillna("").str.startswith("same_location")]
    check("no phone shared by two facilities without an explanation", len(unexplained),
          f"{sh.phone_primary.nunique()} shared phones on {len(sh)} facilities; explained = same building (<=300 m), see reports/shared_phone_review.csv")

    # 13 rejects
    bad_rej = sum(int(df.reject_reason.isna().sum()) if "reject_reason" in df else len(df) for df in rejected.values() if len(df))
    check("every rejected row has a reject_reason", bad_rej, f"{sum(len(d) for d in rejected.values())} rejected rows in data/rejected/")

    # 14-16 specialties / link table
    canon = set(vocab.canonical_specialty) if len(vocab) else set()
    check("link table: every specialty is in the controlled vocabulary", (~link.specialty.isin(canon)).sum(), f"{len(canon)} canonical specialties")
    check("link table: facility_id exists in facilities and (facility, specialty) is unique",
          (~link.facility_id.isin(fac.facility_id)).sum() + link.duplicated(["facility_id", "specialty"]).sum())
    check("facility_type is one of the allowed values", (~fac.facility_type.dropna().isin(V["allowed_facility_types"])).sum())

    res = pd.DataFrame(results)
    res.to_csv(P["reports"] / "validation_results.csv", index=False, encoding="utf-8-sig")
    passed = int(res.passed.sum())
    lines = ["# Validation Report", "",
             f"Generated: {datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} UTC", "",
             f"**{passed} of {len(res)} checks passed.**", "",
             "| # | check | passed | failing_rows | detail |", "|--:|---|:-:|--:|---|"]
    for i, r in res.iterrows():
        lines.append(f"| {i + 1} | {r['check']} | {'yes' if r.passed else '**NO**'} | {r.failing_rows} | {str(r.detail).replace(chr(10), ' ').replace('|', '/')[:160]} |")
    failed = res[~res.passed]
    lines += ["", "## Failed checks"]
    lines += [f"- **{r['check']}**: {r.failing_rows} failing. {r.detail}" for _, r in failed.iterrows()] or ["None."]
    (P["reports"] / "validation_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    log.info("Validation: %d/%d passed", passed, len(res))
    return res
