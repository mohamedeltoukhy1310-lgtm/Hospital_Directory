# -*- coding: utf-8 -*-
"""Stage 3 - Cleaning & Deduplication
AUTO-EXPORTED from notebooks/Cleaning_Deduplication.ipynb by tools/export_notebooks.py - edit the notebook, then re-export.
Run by pipeline.py (python src/cleaning_stage.py); the project root is the parent of src/.
"""
import warnings
warnings.filterwarnings("ignore")
import matplotlib
matplotlib.use("Agg")

def display(x):
    print(x.to_string() if hasattr(x, "to_string") else x)

import re, json, unicodedata, logging, datetime as dt
from pathlib import Path
from difflib import SequenceMatcher

import numpy as np
import pandas as pd

try:
    import yaml
except ImportError:
    yaml = None

BASE = Path(__file__).resolve().parent.parent
RAW, INTERIM, REJECTED, FINAL = (BASE / "data" / d for d in ["raw", "interim", "rejected", "final"])
REPORTS, LOGS = BASE / "reports", BASE / "logs"
for p in (INTERIM, REJECTED, REPORTS, LOGS):
    p.mkdir(parents=True, exist_ok=True)

# Default values — can be overridden from config.yaml under the `cleaning:` key
CFG = {
    # Greater Cairo extent (urban Cairo + Giza). Any point outside it is rejected.
    "bbox": {"lat_min": 29.70, "lat_max": 30.40, "lon_min": 30.80, "lon_max": 31.90},
    "dup_distance_m": 200,        # project rule
    "name_sim_high": 0.88,        # strong name similarity
    "name_sim_review": 0.75,      # moderate similarity -> review only
    "wikipedia_keep_sections": ["cairo", "giza", "greater cairo", "specialized hospitals"],
    "generic_words": ["مستشفي", "مستشفى", "عياده", "عيادة", "عيادات", "مركز", "مجمع", "دكتور", "د", "دكتوره",
                      "hospital", "clinic", "clinics", "center", "centre", "medical", "dr", "el", "al", "the", "of"],
    "trace_seed": 7,
}
cfg_file = BASE / "config.yaml"
if yaml and cfg_file.exists():
    CFG.update((yaml.safe_load(cfg_file.read_text(encoding="utf-8")) or {}).get("cleaning", {}))

class UTCFormatter(logging.Formatter):
    converter = __import__("time").gmtime

log = logging.getLogger("cleaning")
log.setLevel(logging.INFO)
if not log.handlers:
    h = logging.FileHandler(LOGS / "cleaning.log", encoding="utf-8")
    h.setFormatter(UTCFormatter("%(asctime)s UTC | %(levelname)s | %(message)s"))
    log.addHandler(h)
    sh = logging.StreamHandler(); sh.setFormatter(UTCFormatter("%(levelname)s | %(message)s")); log.addHandler(sh)
log.info("Start cleaning run. BASE=%s", BASE)

CHANGELOG, REJECTS = [], {}

def _same(a, b):
    a = a.fillna("").astype(str); b = b.fillna("").astype(str)
    return a == b

def track(source, step, column, rule, before, after):
    """Record how many rows changed in a column plus a before/after example; returns `after`."""
    changed = ~_same(before, after)
    n = int(changed.sum())
    ex_b = ex_a = ""
    if n:
        i = changed[changed].index[0]
        ex_b, ex_a = str(before.loc[i]), str(after.loc[i])
    CHANGELOG.append(dict(source=source, step=step, column=column, rule=rule, rows_affected=n,
                          example_before=ex_b[:120], example_after=ex_a[:120]))
    log.info("[%s] %s | %s | rows=%d", source, step, column, n)
    return after

def log_rows(source, step, column, rule, n, ex_b="", ex_a=""):
    CHANGELOG.append(dict(source=source, step=step, column=column, rule=rule, rows_affected=int(n),
                          example_before=str(ex_b)[:120], example_after=str(ex_a)[:120]))
    log.info("[%s] %s | %s | rows=%d", source, step, column, n)

def reject(df, mask, reason, source, step):
    """Remove rows where mask=True and save them with reject_reason. Returns the remaining DataFrame."""
    mask = mask.fillna(False)
    if mask.any():
        r = df[mask].copy()
        r["reject_reason"] = reason if isinstance(reason, str) else reason[mask].values
        REJECTS.setdefault(source, []).append(r)
    log_rows(source, step, "(row)", f"reject rows: {reason if isinstance(reason, str) else step}", mask.sum(),
             df[mask].iloc[0]["record_id"] if mask.any() else "", "-> rejected")
    return df[~mask].copy()

import sys
sys.path.insert(0, str(BASE / "src"))
from wrangling_utils import (AR_DIGITS, DATE_FORMAT, DEFAULT_TZ, clean_text, normalize_arabic,   # shared, unit-tested helpers
                             parse_phone_part, parse_phones, parse_source_date)

AR_RE = re.compile(r"[\u0600-\u06FF]")
LAT_RE = re.compile(r"[A-Za-z]")

GENERIC = set(normalize_arabic(w).casefold() for w in CFG["generic_words"])

def match_key(s):
    """Matching key: Arabic normalisation + taa marbuta -> haa + strip Latin diacritics, symbols and generic words + sort tokens."""
    s = clean_text(s)
    if not s:
        return ""
    s = normalize_arabic(s).replace("ة", "ه")
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).casefold()
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"[^\w\s]|_", " ", s)
    toks = [t for t in s.split() if t]
    core = [t for t in toks if t not in GENERIC]
    return " ".join(sorted(core or toks))

def inbbox(lat, lon):
    b = CFG["bbox"]
    return lat.between(b["lat_min"], b["lat_max"]) & lon.between(b["lon_min"], b["lon_max"])

# ---- Dates: explicit format -> UTC (the parsing rule itself is parse_source_date in src/wrangling_utils.py)
DATE_ISSUES, DATE_STATS = [], []

def convert_dates(df, source, kind, tz=None):
    """df.source_date_raw (explicit %Y-%m-%d = local calendar day) -> df.source_date_utc. Invalid dates are logged, never guessed."""
    zones = list(tz) if tz is not None else [DEFAULT_TZ] * len(df)
    res = [parse_source_date(v, z) for v, z in zip(df["source_date_raw"], zones)]
    df["source_date_utc"] = [r[0] for r in res]
    df["source_date_kind"] = [kind if r[0] else None for r in res]
    bad = [(rid, raw, r[1]) for rid, raw, r in zip(df.record_id, df.source_date_raw, res) if r[1] not in ("ok", "missing")]
    for rid, raw, why in bad:
        DATE_ISSUES.append(dict(source=source, record_id=rid, date_column=kind, raw_value=raw, issue=why, action="date left empty; row kept"))
        log.warning("[%s] invalid date %r (%s) in %s", source, raw, why, rid)
    n_raw, n_ok = int(df.source_date_raw.notna().sum()), int(df.source_date_utc.notna().sum())
    DATE_STATS.append(dict(source=source, date_column=kind, rows=len(df), rows_with_date=n_raw, converted_to_utc=n_ok, invalid=len(bad)))
    ex = df[df.source_date_utc.notna()].head(1)
    log_rows(source, "dates_to_utc", "source_date_utc",
             f"{kind}: explicit {DATE_FORMAT} = local calendar day ({DEFAULT_TZ}) -> UTC timestamp; invalid dates -> reports/invalid_dates.csv",
             n_ok, ex.source_date_raw.iloc[0] if len(ex) else "", ex.source_date_utc.iloc[0] if len(ex) else "")

# Quick check of the rules
tests = ["+201006776555", "+202 23801142; 16332; 01000020211", "0127 849 6233", "+224825471", "002 01000751172",
         "24180293", "+20 19989", "+2 02 37488556;+20 10 3330 4332", "+20 554400922", "٠١٠٠٦٧٧٦٥٥٥", "0222040416"]
pd.DataFrame([dict(raw=t, **parse_phones(t)) for t in tests])

vocab = pd.read_csv(INTERIM / "specialty_vocabulary.csv", dtype=str, encoding="utf-8-sig").fillna("")
VOCAB_MAP = {}
for _, r in vocab.iterrows():
    for term in [r["canonical_specialty"], r["source_term"]] + r["known_variants"].split(";"):
        k = normalize_arabic(term.replace("_", " ")).casefold().strip()
        if k:
            VOCAB_MAP[k] = r["canonical_specialty"]
print(f"Vocabulary: {vocab.shape[0]} canonical specialties, {len(VOCAB_MAP)} aliases")

def map_specialty(raw):
    if raw is None or pd.isna(raw):
        return pd.Series(dict(specialty_canonical=None, specialty_unmapped=None))
    ok, bad = [], []
    for tok in re.split(r"[;,/|]", str(raw)):
        t = tok.strip()
        if not t:
            continue
        k = normalize_arabic(t.replace("_", " ")).casefold().strip()
        (ok if k in VOCAB_MAP else bad).append(VOCAB_MAP.get(k, t))
    return pd.Series(dict(specialty_canonical=";".join(dict.fromkeys(ok)) or None,
                          specialty_unmapped=";".join(dict.fromkeys(bad)) or None))

def haversine_matrix(lat, lon):
    la, lo = np.radians(lat)[:, None], np.radians(lon)[:, None]
    a = np.sin((la - la.T) / 2) ** 2 + np.cos(la) * np.cos(la.T) * np.sin((lo - lo.T) / 2) ** 2
    return 6371000 * 2 * np.arcsin(np.sqrt(a))

def _keys(*cells):
    out = []
    for c in cells:
        for x in (str(c).split(" | ") if isinstance(c, str) else []):
            k = match_key(x)
            if k and k not in out:
                out.append(k)
    return out

def name_similarity(a_ar, a_en, b_ar, b_en):
    best = None
    for la, lb in ((a_ar, b_ar), (a_en, b_en)):
        for x in la:
            for y in lb:
                s = SequenceMatcher(None, x, y).ratio()
                best = s if best is None else max(best, s)
    return best

def detect_duplicates(df, source):
    """Return the table of candidate pairs with their confirmed/review classification."""
    df = df.reset_index(drop=True)
    n = len(df)
    lat, lon = df["latitude"].astype(float).values, df["longitude"].astype(float).values
    D = haversine_matrix(lat, lon) if n else np.empty((0, 0))
    phones = [set(p.split(" | ")) if isinstance(p, str) else set() for p in df["phones_all"]]
    ar = [_keys(r.name_ar, r.aliases_ar) for r in df.itertuples()]
    en = [_keys(r.name_en, r.aliases_en) for r in df.itertuples()]
    dmax, hi, lo = CFG["dup_distance_m"], CFG["name_sim_high"], CFG["name_sim_review"]
    rows = []
    for i in range(n):
        for j in range(i + 1, n):
            near = bool(D[i, j] <= dmax)
            shared = phones[i] & phones[j]
            if not (near or shared):
                continue
            sim = name_similarity(ar[i], en[i], ar[j], en[j])
            conflict = bool(phones[i] and phones[j] and not shared)
            if near and sim is not None and sim >= hi:
                cls, why = ("review", "same location + similar name but different phones") if conflict else \
                           ("confirmed", "similar name within 200 m" + (" + same phone" if shared else ""))
            elif near and shared and sim is None:
                cls, why = "confirmed", "same phone within 200 m (names not comparable)"
            elif near and shared:
                cls, why = "review", "same phone & location but names differ"
            elif shared and sim is not None and sim >= hi:
                cls, why = "review", "same phone + similar name but far apart/no coordinates"
            elif shared:
                cls, why = "review", "same phone, names differ or not comparable, not within 200 m"
            elif near and sim is not None and sim >= lo:
                cls, why = "review", "within 200 m, moderately similar name"
            else:
                continue
            rows.append(dict(source=source, record_id_a=df.record_id[i], record_id_b=df.record_id[j],
                             name_a=df.name_display[i], name_b=df.name_display[j],
                             name_similarity=None if sim is None else round(sim, 3),
                             distance_m=None if np.isnan(D[i, j]) else round(float(D[i, j]), 1),
                             shared_phone=" | ".join(sorted(shared)) or None,
                             classification=cls, reason=why, decision=""))
    return pd.DataFrame(rows, columns=["source", "record_id_a", "record_id_b", "name_a", "name_b", "name_similarity",
                                       "distance_m", "shared_phone", "classification", "reason", "decision"])

FILL_COLS = ["name_ar", "name_en", "district", "specialty_raw", "specialty_canonical", "specialty_unmapped"]
PHONE_COLS = ["phone_raw", "phone_primary", "phones_all", "hotlines", "phone_status"]
COMPLETE_COLS = ["name_ar", "name_en", "phone_primary", "specialty_canonical", "district", "latitude"]

def resolve_duplicates(df, pairs, source):
    """Merge confirmed groups: keep the most complete record, fill its gaps from the duplicates, reject the rest."""
    df = df.reset_index(drop=True).copy()
    df["merged_duplicate_ids"] = None
    conf = pairs[pairs.classification == "confirmed"]
    parent = {r: r for r in df.record_id}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    for a, b in zip(conf.record_id_a, conf.record_id_b):
        parent[find(a)] = find(b)
    df["_cluster"] = df.record_id.map(find)
    df["_score"] = df[COMPLETE_COLS].notna().sum(axis=1)
    drop_reason = pd.Series(index=df.index, dtype=object)
    filled = 0
    for cl, g in df.groupby("_cluster"):
        if len(g) < 2:
            continue
        g = g.sort_values(["_score", "record_id"], ascending=[False, True])
        keep, dups = g.index[0], list(g.index[1:])
        for d in dups:
            drop_reason[d] = f"duplicate_of:{df.record_id[keep]}"
            for c in FILL_COLS:
                if pd.isna(df.at[keep, c]) and pd.notna(df.at[d, c]):
                    df.at[keep, c] = df.at[d, c]; filled += 1
            if pd.isna(df.at[keep, "phone_primary"]) and pd.notna(df.at[d, "phone_primary"]):
                for c in PHONE_COLS:
                    df.at[keep, c] = df.at[d, c]
                filled += 1
        df.at[keep, "merged_duplicate_ids"] = " | ".join(df.record_id[dups])
    log_rows(source, "dedup_fill", "(various)", "fill empty fields of kept record from its confirmed duplicates", filled)
    df = reject(df, drop_reason.notna(), drop_reason, source, "dedup_reject_confirmed_duplicates")
    return df.drop(columns=["_cluster", "_score"])

osm_in = pd.read_csv(INTERIM / "osm_hospitals_clinics_extracted.csv", dtype=str)
geo_in = pd.read_csv(INTERIM / "geonames_hospitals.csv", dtype=str)
geo_ar_file = INTERIM / "geonames_arabic_names.csv"
wiki_file = INTERIM / "wikipedia_hospitals.csv"
wiki_in = pd.read_csv(wiki_file, dtype=str, encoding="utf-8-sig") if wiki_file.exists() else None

IN_COUNTS = {"OpenStreetMap": len(osm_in), "GeoNames": len(geo_in), "Wikipedia": 0 if wiki_in is None else len(wiki_in)}
print(IN_COUNTS)
if wiki_in is None:
    log.warning("wikipedia_hospitals.csv not found — run `python pipeline.py --only wikipedia` first (Wikipedia will be skipped).")

SRC = "OpenStreetMap"
o = osm_in.copy()
o["record_id"] = "osm:" + o.osm_type + ":" + o.osm_id
o["source"] = SRC

# 6.1 Text cleaning
for c in ["name", "name_ar", "name_en", "district", "specialty"]:
    o[c] = track(SRC, "clean_text", c, "NFKC + hidden chars + Arabic digits + whitespace", o[c], o[c].map(clean_text))

# 6.2 Split the name into Arabic/English by script (no translation)
b = o.name_ar.copy()
o["name_ar"] = o.name_ar.where(o.name_ar.notna(), o.name.where(o.name.fillna("").str.contains(AR_RE)))
track(SRC, "split_name_by_script", "name_ar", "name_ar empty & name has Arabic letters -> copy name", b, o.name_ar)
b = o.name_en.copy()
o["name_en"] = o.name_en.where(o.name_en.notna(), o.name.where(~o.name.fillna("x").str.contains(AR_RE) & o.name.fillna("").str.contains(LAT_RE)))
track(SRC, "split_name_by_script", "name_en", "name_en empty & name is Latin only -> copy name", b, o.name_en)
o["name_display"] = o.name.fillna(o.name_ar).fillna(o.name_en)
o["name_original"] = o.name
o["aliases_ar"] = None
o["aliases_en"] = None

# 6.3 Phones: phone + mobile + contact:phone + contact:mobile
def phone_cell(row):
    vals = [row.phone] if pd.notna(row.phone) else []
    try:
        t = json.loads(row.tags_json)
        vals += [t[k] for k in ("phone", "mobile", "contact:phone", "contact:mobile") if t.get(k)]
    except (TypeError, ValueError):
        pass
    vals = [clean_text(v) for v in vals if clean_text(v)]
    return " ; ".join(dict.fromkeys(vals)) or None
b = o.phone.copy()
o["phone_raw"] = o.apply(phone_cell, axis=1)
track(SRC, "collect_phone_tags", "phone_raw", "combine phone + mobile + contact:phone + contact:mobile tags (source data only)", b, o.phone_raw)
parsed = pd.DataFrame(o.phone_raw.map(parse_phones).tolist(), index=o.index)
o = pd.concat([o, parsed], axis=1)
log_rows(SRC, "phone_to_e164", "phone_primary", "Egypt E.164 normalisation (see section 2)", o.phone_primary.notna().sum(),
         o.loc[o.phone_primary.notna(), "phone_raw"].iloc[0], o.loc[o.phone_primary.notna(), "phone_primary"].iloc[0])
print(o.phone_status.value_counts())

# 6.3b Dates: OSM `check_date` (explicit YYYY-MM-DD) -> UTC; invalid values are logged and the row is kept
def _check_date(js):
    try:
        return clean_text(json.loads(js).get("check_date"))
    except (TypeError, ValueError, AttributeError):
        return None
o["source_date_raw"] = o.tags_json.map(_check_date)
convert_dates(o, SRC, "osm_check_date")

# 6.4 Specialties
o["specialty_raw"] = o.specialty
o = pd.concat([o, o.specialty_raw.apply(map_specialty)], axis=1)
log_rows(SRC, "map_specialty", "specialty_canonical", "split on ';' and map to controlled vocabulary", o.specialty_canonical.notna().sum())

# 6.5 Coordinates
for c in ["latitude", "longitude"]:
    o[c] = track(SRC, "to_numeric", c, "string -> float, round 6 dp", o[c], pd.to_numeric(o[c], errors="coerce").round(6))
GOV_MAP = {"cairo": "Cairo", "cairo governorate": "Cairo", "القاهره": "Cairo", "القاهرة": "Cairo", "محافظه القاهره": "Cairo", "محافظة القاهرة": "Cairo",
           "giza": "Giza", "giza governorate": "Giza", "الجيزه": "Giza", "الجيزة": "Giza", "محافظه الجيزه": "Giza", "محافظة الجيزة": "Giza"}
def gov_from_tags(js):
    """Governorate only when an address tag literally names Cairo or Giza; never guessed from coordinates."""
    try:
        t = json.loads(js)
    except (TypeError, ValueError):
        return None
    for key in ("addr:province", "addr:state", "addr:city"):
        v = clean_text(t.get(key))
        if v and normalize_arabic(v).casefold() in GOV_MAP:
            return GOV_MAP[normalize_arabic(v).casefold()]
    return None
o["governorate"] = o.tags_json.map(gov_from_tags)
log_rows(SRC, "governorate_from_tags", "governorate", "literal Cairo/Giza value of addr:province / addr:state / addr:city (never guessed from coordinates)", o.governorate.notna().sum())
o["facility_type"] = o.facility_type.str.lower()

# 6.6 Rejections (fixed order)
o = reject(o, o.name_display.isna(), "missing_name", SRC, "reject_missing_name")
is_vet = o.specialty_raw.fillna("").str.contains(r"vet", case=False) | o.name_display.str.contains(r"بيطر|veterinar|\bvet\b|\bpets?\b", case=False, regex=True)
o = reject(o, is_vet, "not_human_healthcare (veterinary)", SRC, "reject_veterinary")
o = reject(o, o.latitude.isna() | o.longitude.isna(), "missing_or_invalid_coordinates", SRC, "reject_missing_coordinates")
o = reject(o, ~inbbox(o.latitude, o.longitude), "outside_greater_cairo_bbox", SRC, "reject_outside_bbox")

# 6.7 Duplicates
osm_pairs = detect_duplicates(o, SRC)
print(osm_pairs.classification.value_counts())
o = resolve_duplicates(o, osm_pairs, SRC)

SRC = "GeoNames"
g = geo_in.copy()
g["record_id"] = "geonames:" + g.geonameid
g["source"] = SRC

# Arabic names from the GeoNames Arabic-names file (or computed here if the file is missing)
if geo_ar_file.exists():
    ar_map = pd.read_csv(geo_ar_file, dtype=str, encoding="utf-8-sig").set_index("geonameid")["arabic_alternate_names"]
else:
    ar_map = g.set_index("geonameid")["alternatenames"].map(
        lambda s: " | ".join(x.strip() for x in str(s).split(",") if AR_RE.search(x)))
g["_ar"] = g.geonameid.map(ar_map).fillna("")
g["_ar_list"] = g._ar.map(lambda s: [clean_text(x) for x in s.split(" | ") if clean_text(x)])
g["name_ar"] = g._ar_list.map(lambda l: l[0] if l else None)
g["aliases_ar"] = g._ar_list.map(lambda l: " | ".join(l[1:]) or None)
g["name_en"] = g.asciiname.map(clean_text)
g["aliases_en"] = g.alternatenames.map(lambda s: " | ".join(dict.fromkeys(
    clean_text(x) for x in str(s).split(",") if clean_text(x) and not AR_RE.search(x))) if isinstance(s, str) else None)
log_rows(SRC, "arabic_aliases", "name_ar", "first Arabic alternate name -> name_ar, rest -> aliases_ar", g.name_ar.notna().sum())
g["name_original"] = g.name
g["name_display"] = g.name_ar.fillna(g.name_en).fillna(g.name.map(clean_text))
for c in ["latitude", "longitude"]:
    g[c] = track(SRC, "to_numeric", c, "string -> float, round 6 dp", g[c], pd.to_numeric(g[c], errors="coerce").round(6))
g["facility_type"] = "hospital"
# Dates: GeoNames modification_date (explicit YYYY-MM-DD) -> UTC, using the row's own timezone column
g["source_date_raw"] = g.modification_date
convert_dates(g, SRC, "geonames_modification_date", tz=g.timezone)
g["district"] = None
g["governorate"] = g.admin1_code.astype(float).map({11.0: "Cairo", 8.0: "Giza"})
for c in ["phone_raw", "phone_primary", "phones_all", "hotlines", "specialty_raw", "specialty_canonical", "specialty_unmapped"]:
    g[c] = None
g["phone_status"] = "missing"
log_rows(SRC, "phones", "phone_*", "GeoNames has no phone field -> left empty (never invented)", len(g))

g = reject(g, g.latitude.isna() | g.longitude.isna(), "missing_or_invalid_coordinates", SRC, "reject_missing_coordinates")
g = reject(g, ~inbbox(g.latitude, g.longitude), "outside_greater_cairo_bbox", SRC, "reject_outside_bbox")
geo_pairs = detect_duplicates(g, SRC)
print(geo_pairs.classification.value_counts())
g = resolve_duplicates(g, geo_pairs, SRC)

SRC = "Wikipedia"
w_clean = pd.DataFrame()
if wiki_in is not None:
    w = wiki_in.copy()
    w["_row"] = np.arange(1, len(w) + 1)
    w["record_id"] = "wiki:" + w._row.astype(str)
    w["source"] = SRC
    w["name_original"] = w.hospital_name
    CITE = re.compile(r"\[\s*(\d{1,3}|[a-z]|citation needed|note \d+)\s*\]", re.I)
    t = w.hospital_name.map(lambda x: CITE.sub("", x) if isinstance(x, str) else x)
    t = t.map(clean_text).map(lambda x: re.sub(r"^[\u2022\-\*\d\.\)\s]+", "", x) if x else x)
    track(SRC, "clean_text", "hospital_name", "remove citation marks [n], bullets, hidden chars", w.hospital_name, t)
    w["_full"] = t
    # Name = text before the first comma; the rest is a location hint
    w["name_en"] = w._full.map(lambda x: x.split(",")[0].strip() if x else None)
    w["locality_hint"] = w._full.map(lambda x: ", ".join(p.strip() for p in x.split(",")[1:]) or None if x else None)
    log_rows(SRC, "split_locality", "locality_hint", "text after first comma -> locality_hint", w.locality_hint.notna().sum(),
             w.loc[w.locality_hint.notna(), "_full"].iloc[0] if w.locality_hint.notna().any() else "",
             w.loc[w.locality_hint.notna(), "name_en"].iloc[0] if w.locality_hint.notna().any() else "")
    w["name_ar"] = w.name_en.where(w.name_en.fillna("").str.contains(AR_RE))
    w["name_en"] = w.name_en.where(~w.name_en.fillna("").str.contains(AR_RE))
    w["name_display"] = w.name_en.fillna(w.name_ar)
    w["city_or_group"] = w.city_or_group.map(clean_text)
    w["subsection"] = w.subsection.map(clean_text)
    w["aliases_ar"] = None; w["aliases_en"] = None
    # Specialty from the sub-section heading (e.g. Specialized hospitals > Bone diseases)
    w["specialty_raw"] = w.subsection.where(w.city_or_group.fillna("").str.lower().str.contains("specialized"))
    w = pd.concat([w, w.specialty_raw.apply(map_specialty)], axis=1)
    keep = set(CFG["wikipedia_keep_sections"])
    sec = w.city_or_group.fillna("").str.lower()
    w["location_status"] = np.where(sec.str.contains("specialized"), "unknown", np.where(sec.isin(keep), "greater_cairo_section", "outside"))
    for c in ["latitude", "longitude", "phone_raw", "phone_primary", "phones_all", "hotlines", "district", "governorate"]:
        w[c] = None
    w["phone_status"] = "missing"; w["facility_type"] = None

    nm = w.name_display.fillna("")
    w = reject(w, nm.str.len() < 3, "empty_or_too_short_name", SRC, "reject_empty_name")
    nm = w.name_display.fillna("")
    w = reject(w, w._full.fillna("").str.endswith(":") | nm.str.match(r"(?i)^(hospitals? in|list of|see also|main article|private hospitals|ministry of health)"),
               "non_facility_entry (group label/heading)", SRC, "reject_non_facility")
    w = reject(w, w.location_status == "outside", "outside_scope_section:" + w.city_or_group.fillna("?"), SRC, "reject_outside_scope_section")
    # Duplicates: same key within the same section = confirmed; same key across sections = review
    w["_key"] = w.name_display.map(match_key)
    dup_same = w.duplicated(subset=["_key", "city_or_group"], keep="first")
    first_id = w.drop_duplicates(["_key", "city_or_group"]).set_index(["_key", "city_or_group"]).record_id
    reason = pd.Series([f"duplicate_of:{first_id[(k, c)]}" if d else None
                        for k, c, d in zip(w._key, w.city_or_group, dup_same)], index=w.index)
    w = reject(w, dup_same, reason, SRC, "dedup_reject_same_name_same_section")
    cross = w[w.duplicated("_key", keep=False)].sort_values("_key")
    wiki_pairs = []
    for k, grp in cross.groupby("_key"):
        ids = grp.record_id.tolist()
        for a in range(len(ids)):
            for b2 in range(a + 1, len(ids)):
                wiki_pairs.append(dict(source=SRC, record_id_a=ids[a], record_id_b=ids[b2], name_a=grp.name_display.iloc[a],
                                       name_b=grp.name_display.iloc[b2], name_similarity=1.0, distance_m=None, shared_phone=None,
                                       classification="review", reason="same name in different Wikipedia sections", decision=""))
    wiki_pairs = pd.DataFrame(wiki_pairs, columns=osm_pairs.columns)
    w_clean = w.drop(columns=["_key"])
else:
    wiki_pairs = pd.DataFrame(columns=osm_pairs.columns)

OUT_COLS = ["record_id", "source", "facility_type", "name_original", "name_display", "name_ar", "name_en",
            "aliases_ar", "aliases_en", "latitude", "longitude", "phone_raw", "phone_primary", "phones_all", "hotlines",
            "phone_status", "specialty_raw", "specialty_canonical", "specialty_unmapped", "district", "governorate",
            "city_or_group", "subsection", "locality_hint", "location_status", "wikipedia_url", "merged_duplicate_ids", "source_date_utc", "source_date_kind"]

def finalize(df):
    df = df.copy()
    for c in OUT_COLS:
        if c not in df:
            df[c] = None
    return df[OUT_COLS].reset_index(drop=True)

def sanitize_rej(df):
    return finalize(df).assign(reject_reason=df["reject_reason"].values)

clean = {"OpenStreetMap": finalize(o), "GeoNames": finalize(g), "Wikipedia": finalize(w_clean) if len(w_clean) else pd.DataFrame(columns=OUT_COLS)}
rejected = {s: (sanitize_rej(pd.concat(REJECTS[s])) if s in REJECTS else pd.DataFrame(columns=OUT_COLS + ["reject_reason"])) for s in clean}
fname = {"OpenStreetMap": "osm", "GeoNames": "geonames", "Wikipedia": "wikipedia"}
for s in clean:
    clean[s].to_csv(INTERIM / f"{fname[s]}_clean.csv", index=False, encoding="utf-8-sig")
    rejected[s].to_csv(REJECTED / f"{fname[s]}_rejected.csv", index=False, encoding="utf-8-sig")

pairs_all = pd.concat([osm_pairs, geo_pairs, wiki_pairs], ignore_index=True)
pairs_all.to_csv(REPORTS / "duplicate_review.csv", index=False, encoding="utf-8-sig")
pd.DataFrame(DATE_STATS).to_csv(REPORTS / "date_conversion_summary.csv", index=False, encoding="utf-8-sig")
pd.DataFrame(DATE_ISSUES, columns=["source", "record_id", "date_column", "raw_value", "issue", "action"]).to_csv(
    REPORTS / "invalid_dates.csv", index=False, encoding="utf-8-sig")
pd.DataFrame(CHANGELOG).to_csv(REPORTS / "cleaning_changelog.csv", index=False, encoding="utf-8-sig")

# Specialty suggestions for review
unm = (pd.concat([clean["OpenStreetMap"].specialty_unmapped, clean["Wikipedia"].specialty_unmapped]).dropna().str.split(";").explode().str.strip().value_counts()
       .rename_axis("unmapped_specialty_token").reset_index(name="count"))
unm["suggested_canonical"] = ""
unm.to_csv(REPORTS / "specialty_unmapped_for_review.csv", index=False, encoding="utf-8-sig")

counts = pd.DataFrame([dict(source=s, input_rows=IN_COUNTS[s], clean_rows=len(clean[s]), rejected_rows=len(rejected[s]),
                            reconciles=IN_COUNTS[s] == len(clean[s]) + len(rejected[s])) for s in clean])
counts.to_csv(REPORTS / "row_counts_cleaning.csv", index=False)
display(counts)
assert counts.reconciles.all(), "raw != clean + rejected"
for s in clean:
    print(s, "rejected by reason:\n", rejected[s].reject_reason.str.replace(r"duplicate_of:.*", "duplicate_of:*", regex=True).value_counts().to_string(), "\n")

def present(df, kind):
    if kind == "OpenStreetMap":
        return pd.DataFrame({"name": df[["name", "name_ar", "name_en"]].notna().any(axis=1), "phone": df.phone.notna(),
                             "specialty": df.specialty.notna(), "district": df.district.notna(),
                             "coordinates": df.latitude.notna() & df.longitude.notna()})
    if kind == "GeoNames":
        return pd.DataFrame({"name": df.name.notna(), "phone": False, "specialty": False, "district": False,
                             "coordinates": df.latitude.notna() & df.longitude.notna()})
    return pd.DataFrame({"name": df.hospital_name.notna(), "phone": False, "specialty": False, "district": False, "coordinates": False})

def present_clean(df):
    return pd.DataFrame({"name": df.name_display.notna(), "phone": df.phone_primary.notna(), "specialty": df.specialty_canonical.notna(),
                         "district": df.district.notna() | df.governorate.notna(), "coordinates": df.latitude.notna() & df.longitude.notna()})

raw_frames = {"OpenStreetMap": osm_in.assign(**{c: pd.to_numeric(osm_in[c], errors="coerce") for c in ["latitude", "longitude"]}),
              "GeoNames": geo_in.assign(**{c: pd.to_numeric(geo_in[c], errors="coerce") for c in ["latitude", "longitude"]}),
              "Wikipedia": wiki_in if wiki_in is not None else pd.DataFrame(columns=["hospital_name"])}
miss, num = [], []
for s in clean:
    if IN_COUNTS[s] == 0:
        continue
    pb, pa = present(raw_frames[s], s), present_clean(clean[s])
    for f in pb.columns:
        miss.append(dict(source=s, field=f, rows_before=len(pb), missing_pct_before=round(100 * (1 - pb[f].mean()), 1),
                         rows_after=len(pa), missing_pct_after=round(100 * (1 - pa[f].mean()), 1) if len(pa) else None))
    if s != "Wikipedia":
        for stage, fr in (("before", raw_frames[s]), ("after", clean[s])):
            num.append(pd.DataFrame({"source": s, "stage": stage, "latitude": pd.to_numeric(fr.latitude), "longitude": pd.to_numeric(fr.longitude)}))
miss = pd.DataFrame(miss); miss.to_csv(REPORTS / "missing_before_after.csv", index=False)
pd.concat(num).to_csv(REPORTS / "numeric_before_after.csv", index=False)
display(miss)

ph = clean["OpenStreetMap"].phone_status.value_counts().to_string()
def md_table(df):
    return df.to_markdown(index=False) if hasattr(df, "to_markdown") else df.to_string(index=False)
try:
    import tabulate  # noqa
except ImportError:
    md_table = lambda df: "```\n" + df.to_string(index=False) + "\n```"

rep = f"""# Data Quality Report — Cleaning & Deduplication

Generated: {dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M:%S} UTC

## 1. Row counts (input = clean + rejected)
{md_table(counts)}

## 2. Rejected rows by reason
""" + "\n".join(f"**{s}**\n\n```\n{rejected[s].reject_reason.str.replace(r'duplicate_of:.*', 'duplicate_of:*', regex=True).value_counts().to_string() if len(rejected[s]) else 'none'}\n```\n" for s in rejected) + f"""
## 3. Missing values before vs after
{md_table(miss)}

Note: the denominator changes because rejected rows are removed.

## 4. Phone quality (OpenStreetMap, clean rows)
```
{ph}
```
GeoNames and Wikipedia have no phone field. Incomplete numbers (8 digits, no area code) are not completed by guessing.

## 5. Duplicate detection
- Confirmed (merged, duplicates rejected): {int((pairs_all.classification == 'confirmed').sum())} pairs
- Needs manual review: {int((pairs_all.classification == 'review').sum())} pairs -> `reports/duplicate_review.csv`
- Rule: same valid phone, or similar name within {CFG['dup_distance_m']} m. Hotlines (1XXXX) are excluded from phone matching.
- Similar names alone are never merged. Cross-source matching is done in the integration stage.

## 6. Dates (explicit format -> UTC)
{md_table(pd.DataFrame(DATE_STATS))}

Rule: OSM `check_date` and the GeoNames `modification_date` column are both `YYYY-MM-DD` (a calendar day, no clock time). We read a day as
local midnight in the row's time zone (`Africa/Cairo`, from the GeoNames `timezone` column; OSM has none, so the same zone) and store it
as a UTC timestamp, e.g. 2026-08-01 -> 2026-07-31T21:00:00Z (Cairo is UTC+3 in summer). Wrong formats, impossible days such as 2026-02-30 and
dates in the future are left empty and listed in `reports/invalid_dates.csv` ({len(DATE_ISSUES)} invalid in this run); the facility row is kept.

## 7. Known limitations
- Greater Cairo bounding box: {CFG['bbox']}. Facilities outside it are rejected, not deleted.
- Name similarity is character-based (difflib) after Arabic normalisation. It does not use transliteration, so Arabic vs English names of the same place cannot be compared.
- Specialties not in the specialty vocabulary are kept in `specialty_unmapped` (see `specialty_unmapped_for_review.csv`, built from OpenStreetMap and Wikipedia).
"""
(REPORTS / "data_quality_report.md").write_text(rep, encoding="utf-8")
print(rep[:1500])

allc = pd.concat(clean.values(), ignore_index=True)
assert allc.record_id.is_unique, "duplicate record_id"
assert allc.source_date_utc.dropna().str.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z").all(), "bad UTC date"
assert allc.phone_primary.dropna().str.fullmatch(r"\+20\d{9,10}").all(), "bad phone format"
geo_rows = allc.dropna(subset=["latitude"])
assert inbbox(geo_rows.latitude.astype(float), geo_rows.longitude.astype(float)).all()
for s in rejected:
    assert rejected[s].reject_reason.notna().all()
print("OK: all checks passed")

def trace(record_id):
    src = record_id.split(":")[0]
    if src == "osm":
        _, typ, oid = record_id.split(":")
        f = sorted(RAW.glob("osm_*.json"))[-1]
        for el in json.loads(f.read_text(encoding="utf-8"))["elements"]:
            if el["type"] == typ and str(el["id"]) == oid:
                return f.name, el
    if src == "geonames":
        f = sorted(RAW.glob("geonames_egypt_*.txt"))[-1]
        gid = record_id.split(":")[1] + "\t"
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                if line.startswith(gid):
                    return f.name, line.rstrip("\n")
    return None, "raw record not found / Wikipedia: see data/cache HTML"

sample = allc[allc.source != "Wikipedia"].sample(3, random_state=CFG["trace_seed"])
for _, r in sample.iterrows():
    fn, raw = trace(r.record_id)
    print("=" * 90, f"\nFINAL  : {r.record_id} | {r.name_display} | {r.phone_primary} | ({r.latitude},{r.longitude})")
    print(f"RAW    : {fn}\n", json.dumps(raw, ensure_ascii=False)[:500] if isinstance(raw, dict) else str(raw)[:500])
log.info("Cleaning run finished OK.")
