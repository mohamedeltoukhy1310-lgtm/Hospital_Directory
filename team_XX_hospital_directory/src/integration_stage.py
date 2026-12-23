# -*- coding: utf-8 -*-
"""Stage 4 - Integration & Transformation
AUTO-EXPORTED from notebooks/Integration.ipynb by tools/export_notebooks.py - edit the notebook, then re-export.
Run by pipeline.py (python src/integration_stage.py); the project root is the parent of src/.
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
import matplotlib
import matplotlib.pyplot as plt

try:
    import yaml
except ImportError:
    yaml = None

BASE = Path(__file__).resolve().parent.parent
INTERIM, REPORTS, LOGS = BASE / "data" / "interim", BASE / "reports", BASE / "logs"
FIGS = REPORTS / "figures"
for p in (INTERIM, REPORTS, FIGS, LOGS):
    p.mkdir(parents=True, exist_ok=True)

# Default values - can be overridden from config.yaml under the `integration:` key
CFG = {
    "bbox": {"lat_min": 29.70, "lat_max": 30.40, "lon_min": 30.80, "lon_max": 31.90},
    "match_distance_m": 300,     # OSM vs GeoNames: two sources place the same building a bit differently
    "wide_distance_m": 2000,     # same name but 300 m - 2 km apart -> review only
    "name_sim_high": 0.88,       # strong name similarity (same as the cleaning stage)
    "name_sim_review": 0.75,     # moderate similarity -> review only
    "wiki_name_sim_high": 0.92,  # Wikipedia has no coordinates/phones, so the name must be almost identical
    "generic_words": ["مستشفي", "مستشفى", "عياده", "عيادة", "عيادات", "مركز", "مجمع", "دكتور", "د", "دكتوره",
                      "hospital", "clinic", "clinics", "center", "centre", "medical", "dr", "el", "al", "the", "of"],
    "trace_seed": 7,
}
cfg_file = BASE / "config.yaml"
if yaml and cfg_file.exists():
    CFG.update((yaml.safe_load(cfg_file.read_text(encoding="utf-8")) or {}).get("integration", {}))

class UTCFormatter(logging.Formatter):
    converter = __import__("time").gmtime

log = logging.getLogger("integration")
log.setLevel(logging.INFO)
if not log.handlers:
    h = logging.FileHandler(LOGS / "integration.log", encoding="utf-8")
    h.setFormatter(UTCFormatter("%(asctime)s UTC | %(levelname)s | %(message)s"))
    log.addHandler(h)
    sh = logging.StreamHandler(); sh.setFormatter(UTCFormatter("%(levelname)s | %(message)s")); log.addHandler(sh)
log.info("Start integration run. BASE=%s", BASE)

import sys
sys.path.insert(0, str(BASE / "src"))
from wrangling_utils import AR_DIGITS, clean_text, normalize_arabic   # shared, unit-tested helpers

GENERIC = set(normalize_arabic(w).casefold() for w in CFG["generic_words"])

def match_key(s):
    s = clean_text(s)
    if not s:
        return ""
    s = normalize_arabic(s).replace("ة", "ه")
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).casefold()
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"[^\w\s]|_", " ", s)
    toks = [(t[2:] if t.startswith("ال") and len(t) > 4 else t) for t in s.split() if t]   # drop Arabic "al-" prefix: القصر العيني == قصر عيني
    core = [t for t in toks if t not in GENERIC]
    return " ".join(sorted(core or toks))

def keys_of(*cells):
    # list of distinct match keys from cells that may hold several names joined with ' | '
    out = []
    for c in cells:
        for x in (str(c).split(" | ") if isinstance(c, str) else []):
            k = match_key(x)
            if k and k not in out:
                out.append(k)
    return out

def haversine_rect(lat1, lon1, lat2, lon2):
    # distance in metres between every point of set 1 (n) and every point of set 2 (m) -> (n, m); NaN if a coordinate is missing
    la1, lo1 = np.radians(lat1)[:, None], np.radians(lon1)[:, None]
    la2, lo2 = np.radians(lat2)[None, :], np.radians(lon2)[None, :]
    a = np.sin((la1 - la2) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo1 - lo2) / 2) ** 2
    return 6371000 * 2 * np.arcsin(np.sqrt(a))

def _best(la, lb, floor):
    if not la or not lb:
        return None
    best = 0.0
    for x in la:
        for y in lb:
            sm = SequenceMatcher(None, x, y)
            if floor and (sm.real_quick_ratio() < floor or sm.quick_ratio() < floor):
                continue
            best = max(best, sm.ratio())
    return best

def name_sim(a_ar, a_en, b_ar, b_en, floor=0.0):
    # Arabic is compared with Arabic and English with English only. None = names are not comparable.
    s = [x for x in (_best(a_ar, b_ar, floor), _best(a_en, b_en, floor)) if x is not None]
    return max(s) if s else None

OUT_COLS = ["record_id", "source", "facility_type", "name_original", "name_display", "name_ar", "name_en",
            "aliases_ar", "aliases_en", "latitude", "longitude", "phone_raw", "phone_primary", "phones_all", "hotlines",
            "phone_status", "specialty_raw", "specialty_canonical", "specialty_unmapped", "district", "governorate",
            "city_or_group", "subsection", "locality_hint", "location_status", "wikipedia_url", "merged_duplicate_ids", "source_date_utc", "source_date_kind"]

def load_clean(stem, required):
    f = INTERIM / f"{stem}_clean.csv"
    if not f.exists():
        if required:
            raise FileNotFoundError(f"{f} not found - run the cleaning notebook first")
        log.warning("%s not found - this source is skipped", f.name)
        return pd.DataFrame(columns=OUT_COLS)
    df = pd.read_csv(f, dtype=str, encoding="utf-8-sig")
    for c in OUT_COLS:
        if c not in df:
            df[c] = None
    for c in ("latitude", "longitude"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df[OUT_COLS]

SRC = {"OpenStreetMap": "OSM", "GeoNames": "GeoNames", "Wikipedia": "Wikipedia"}
osm = load_clean("osm", True)
geo = load_clean("geonames", True)
wiki = load_clean("wikipedia", False)
IN_COUNTS = {"OpenStreetMap": len(osm), "GeoNames": len(geo), "Wikipedia": len(wiki)}
print(IN_COUNTS)

nodes = pd.concat([osm, geo, wiki], ignore_index=True)
assert nodes.record_id.is_unique, "record_id must be unique across sources"
nodes["prio"] = nodes.source.map({"OpenStreetMap": 0, "GeoNames": 1, "Wikipedia": 2})
nodes["ar"] = [keys_of(a, b) for a, b in zip(nodes.name_ar, nodes.aliases_ar)]
nodes["en"] = [keys_of(a, b) for a, b in zip(nodes.name_en, nodes.aliases_en)]
nodes["phones"] = [set(p.split(" | ")) if isinstance(p, str) else set() for p in nodes.phones_all]
log.info("Loaded %d records: %s", len(nodes), IN_COUNTS)

CAND_COLS = ["stage", "eid_a", "eid_b", "source_a", "source_b", "name_a", "name_b", "name_similarity", "distance_m",
             "shared_phone", "classification", "reason", "match_basis"]

def entities(df):
    # One row per entity (= cluster of already merged records) with the features used for matching.
    d = df.sort_values(["prio", "record_id"])
    rows = []
    for cl, g in d.groupby("cluster", sort=False):
        ll = g.dropna(subset=["latitude", "longitude"])
        gov = g.governorate.dropna()
        sec = g.city_or_group.dropna()
        rows.append(dict(eid=cl, label=g.name_display.dropna().iloc[0] if g.name_display.notna().any() else cl,
                         ar=list(dict.fromkeys(k for l in g.ar for k in l)), en=list(dict.fromkeys(k for l in g.en for k in l)),
                         phones=set().union(*g.phones) if len(g) else set(),
                         lat=ll.latitude.iloc[0] if len(ll) else np.nan, lon=ll.longitude.iloc[0] if len(ll) else np.nan,
                         gov=gov.iloc[0] if len(gov) else None, section=sec.iloc[0] if len(sec) else None,
                         source=" + ".join(dict.fromkeys(SRC[s] for s in g.source))))
    return pd.DataFrame(rows, columns=["eid", "label", "ar", "en", "phones", "lat", "lon", "gov", "section", "source"])

def classify_geo(near, wide, sim, shared, conflict):
    hi, lo = CFG["name_sim_high"], CFG["name_sim_review"]
    if near and sim is not None and sim >= hi:
        if conflict:
            return "review", "same location + similar name but different phones", "name+distance"
        return "confirmed", "similar name within %d m" % CFG["match_distance_m"] + (" + same phone" if shared else ""), \
               "name+distance" + ("+phone" if shared else "")
    if near and shared and sim is None:
        return "confirmed", "same phone within %d m (names not comparable)" % CFG["match_distance_m"], "phone+distance"
    if near and shared:
        return "review", "same phone & location but names differ", "phone+distance"
    if shared:
        return "review", "same phone but not within %d m" % CFG["match_distance_m"], "phone"
    if near and sim is not None and sim >= lo:
        return "review", "within %d m, moderately similar name" % CFG["match_distance_m"], "name+distance"
    if wide and sim is not None and sim >= hi:
        return "review", "similar name but %d m - %d km apart" % (CFG["match_distance_m"], CFG["wide_distance_m"] // 1000), "name+distance"
    if near and sim is None:
        return "review", "close together but names not comparable (Arabic vs English)", "distance"
    return None

def classify_name_only(sim, gov_a, gov_b):
    if sim is None:
        return None
    clash = bool(gov_a and gov_b and gov_a != gov_b)
    if sim >= CFG["wiki_name_sim_high"]:
        return ("review", "same name but different city (Cairo vs Giza)", "name_only") if clash else \
               ("confirmed", "very similar name, no coordinates/phone available (name only)", "name_only")
    if sim >= CFG["name_sim_review"]:
        return "review", "moderately similar name, no coordinates/phone available", "name_only"
    return None

WIKI_GOV = {"cairo": "Cairo", "giza": "Giza"}

def find_candidates(A, B, stage, use_geo):
    # Candidate pairs between entity tables A and B with their classification.
    if A.empty or B.empty:
        return pd.DataFrame(columns=CAND_COLS)
    A, B = A.reset_index(drop=True), B.reset_index(drop=True)
    pairs = set()
    if use_geo:
        D = haversine_rect(A.lat.values.astype(float), A.lon.values.astype(float), B.lat.values.astype(float), B.lon.values.astype(float))
        pairs |= {(int(i), int(j)) for i, j in np.argwhere(D <= CFG["wide_distance_m"])}   # NaN comparisons are False
        pidx = {}
        for j, ph in enumerate(B.phones):
            for p in ph:
                pidx.setdefault(p, []).append(j)
        for i, ph in enumerate(A.phones):
            for p in ph:
                pairs |= {(i, j) for j in pidx.get(p, [])}
    else:
        pairs = {(i, j) for i in range(len(A)) for j in range(len(B))}
    rows, near_dropped = [], 0
    for i, j in sorted(pairs):
        a, b = A.loc[i], B.loc[j]
        if use_geo:
            d = float(D[i, j]); d = None if np.isnan(d) else d
            shared = a.phones & b.phones
            conflict = bool(a.phones and b.phones and not shared)
            sim = name_sim(a.ar, a.en, b.ar, b.en)
            res = classify_geo(d is not None and d <= CFG["match_distance_m"], d is not None and d <= CFG["wide_distance_m"], sim, shared, conflict)
        else:
            d, shared = None, set()
            sim = name_sim(a.ar, a.en, b.ar, b.en, floor=CFG["name_sim_review"])    # speed: skip hopeless pairs
            res = classify_name_only(sim, a.gov, WIKI_GOV.get(str(b.section).lower()))
        if not res and use_geo and d is not None and d <= CFG["match_distance_m"]:
            near_dropped += 1          # close together but clearly different names (e.g. a clinic next to a hospital)
        if res:
            rows.append(dict(stage=stage, eid_a=a.eid, eid_b=b.eid, source_a=a.source, source_b=b.source, name_a=a.label, name_b=b.label,
                             name_similarity=None if sim is None else round(sim, 3), distance_m=None if d is None else round(d, 1),
                             shared_phone=" | ".join(sorted(shared)) or None, classification=res[0], reason=res[1], match_basis=res[2]))
    out = pd.DataFrame(rows, columns=CAND_COLS)
    out.attrs["near_dropped"] = near_dropped
    return out

def check_cardinality(pairs):
    # Relationship between the keys of the two sides, measured on the CONFIRMED candidates.
    c = pairs[pairs.classification == "confirmed"]
    da, db = c.groupby("eid_a").eid_b.transform("nunique"), c.groupby("eid_b").eid_a.transform("nunique")
    kind = np.select([(da == 1) & (db == 1), (da > 1) & (db == 1), (da == 1) & (db > 1)], ["one_to_one", "one_to_many", "many_to_one"], "many_to_many")
    return pd.Series(kind, index=c.index, dtype=object)

def run_stage(A, B, stage, use_geo, left, right):
    pairs = find_candidates(A, B, stage, use_geo)
    near_dropped = pairs.attrs.get("near_dropped", 0)
    kind = check_cardinality(pairs) if len(pairs) else pd.Series(dtype=object)
    counts = kind.value_counts().to_dict()
    bad = kind[kind != "one_to_one"].index
    pairs.loc[bad, "reason"] = "ambiguous (" + kind[bad] + "): " + pairs.loc[bad, "reason"]
    pairs.loc[bad, "classification"] = "review"
    merged = pairs[pairs.classification == "confirmed"]
    summ = dict(stage=stage, left=left, right=right, rows_left=len(A), rows_right=len(B), candidate_pairs=len(pairs),
                confirmed_candidates=int(len(kind)), one_to_one=counts.get("one_to_one", 0), one_to_many=counts.get("one_to_many", 0),
                many_to_one=counts.get("many_to_one", 0), many_to_many=counts.get("many_to_many", 0),
                merged_pairs=len(merged), review_pairs=int((pairs.classification == "review").sum()), near_but_different_names=near_dropped,
                left_only=len(A) - len(merged), right_only=len(B) - len(merged),
                rows_before=len(A) + len(B), rows_after=len(A) + len(B) - len(merged))
    log.info("[%s] %s", stage, summ)
    return pairs, summ

parent = {r: r for r in nodes.record_id}
def find(x):
    while parent[x] != x:
        parent[x] = parent[parent[x]]; x = parent[x]
    return x
def union(a, b):
    parent[find(a)] = find(b)

def apply_merges(pairs):
    for a, b in zip(pairs[pairs.classification == "confirmed"].eid_a, pairs[pairs.classification == "confirmed"].eid_b):
        union(a, b)

nodes["cluster"] = nodes.record_id
A1 = entities(nodes[nodes.source == "OpenStreetMap"])
B1 = entities(nodes[nodes.source == "GeoNames"])
pairs1, sum1 = run_stage(A1, B1, "1: OSM <-> GeoNames", True, "OpenStreetMap", "GeoNames")
apply_merges(pairs1)
print(pd.Series(sum1).to_string())
display(pairs1.classification.value_counts().rename("pairs"))

nodes["cluster"] = nodes.record_id.map(find)
A2 = entities(nodes[nodes.source != "Wikipedia"])
B2 = entities(nodes[nodes.source == "Wikipedia"])
pairs2, sum2 = run_stage(A2, B2, "2: (OSM+GeoNames) <-> Wikipedia", False, "OSM+GeoNames facilities", "Wikipedia")
apply_merges(pairs2)
nodes["cluster"] = nodes.record_id.map(find)
print(pd.Series(sum2).to_string())
display(pairs2.classification.value_counts().rename("pairs"))

def latest_date(g, source):
    """Latest UTC timestamp (ISO strings sort chronologically) among the records of one source in this facility."""
    d = g.loc[g.source == source, "source_date_utc"].dropna()
    return d.max() if len(d) else None

def first(g, col, order=(0, 1, 2)):
    for p in order:
        s = g.loc[g.prio == p, col].dropna()
        s = s[s.astype(str).str.strip() != ""]
        if len(s):
            return s.iloc[0]
    return None

def join_unique(series, sep=";"):
    vals = []
    for v in series.dropna():
        for x in str(v).split(sep):
            x = x.strip()
            if x and x not in vals:
                vals.append(x)
    return sep.join(vals) or None

def join_pipe(series):
    return " | ".join(dict.fromkeys(x.strip() for v in series.dropna() for x in str(v).split("|") if x.strip())) or None

PAIR_BASIS = {}
for p in (pairs1, pairs2):
    for _, r in p[p.classification == "confirmed"].iterrows():
        PAIR_BASIS.setdefault(find(r.eid_a), []).append(r.match_basis)

rows = []
for cl, g in nodes.sort_values(["prio", "record_id"]).groupby("cluster", sort=False):
    sec = (first(g, "city_or_group") or "")
    gov = first(g, "governorate") or WIKI_GOV.get(str(sec).lower())
    srcs = [SRC[s] for s in ["OpenStreetMap", "GeoNames", "Wikipedia"] if (g.source == s).any()]
    rows.append(dict(
        name_display=first(g, "name_display", (0, 2, 1)), name_ar=first(g, "name_ar", (0, 1, 2)), name_en=first(g, "name_en", (0, 2, 1)),
        facility_type=first(g, "facility_type", (0, 1)), latitude=first(g, "latitude", (0, 1)), longitude=first(g, "longitude", (0, 1)),
        district=first(g, "district", (0, 1)), governorate=gov,
        phone_primary=first(g, "phone_primary", (0, 1)), phones_all=join_pipe(g.phones_all), hotlines=join_pipe(g.hotlines),
        specialty_canonical=join_unique(g.specialty_canonical), specialty_unmapped=join_unique(g.specialty_unmapped),
        in_osm=(g.source == "OpenStreetMap").any(), in_geonames=(g.source == "GeoNames").any(), in_wikipedia=(g.source == "Wikipedia").any(),
        n_sources=len(srcs), source_combo=" + ".join(srcs), n_source_records=len(g), source_record_ids=" | ".join(g.record_id),
        match_basis=" ; ".join(dict.fromkeys(PAIR_BASIS.get(cl, []))) or None,
        merged_duplicate_ids=join_unique(g.merged_duplicate_ids, "|"),
        wikipedia_section=sec or None, location_status=("known" if g[["latitude", "longitude"]].notna().all(axis=1).any() else
                                                         (first(g, "location_status", (2,)) or "unknown")),
        wikipedia_url=first(g, "wikipedia_url", (2,)),
        osm_check_date_utc=latest_date(g, "OpenStreetMap"), geonames_modified_utc=latest_date(g, "GeoNames")))
fac = pd.DataFrame(rows)
fac = fac.sort_values(["n_sources", "source_record_ids"], ascending=[False, True]).reset_index(drop=True)
fac.insert(0, "facility_id", ["fac_" + str(i + 1).zfill(5) for i in range(len(fac))])
fac["district_or_governorate"] = fac.district.fillna(fac.governorate)

# Shared phones: two different facilities with the same phone are NOT merged (cleaning-stage rule), but they must be explained for validation.
#   same_location_<=300m  -> usually clinics/doctors in one building sharing one reception number
#   different_locations   -> needs a manual look
fac["phone_shared_with"] = None
fac["phone_share_type"] = None
shared_rows = []
for ph, g in fac[fac.phone_primary.notna()].groupby("phone_primary"):
    if len(g) < 2:
        continue
    dmax = np.nanmax(haversine_rect(g.latitude.values.astype(float), g.longitude.values.astype(float),
                                    g.latitude.values.astype(float), g.longitude.values.astype(float)))
    kind = "same_location_<=%dm" % CFG["match_distance_m"] if dmax <= CFG["match_distance_m"] else "different_locations"
    for fid in g.facility_id:
        fac.loc[fac.facility_id == fid, ["phone_shared_with", "phone_share_type"]] = [" | ".join(x for x in g.facility_id if x != fid), kind]
        shared_rows.append(dict(phone=ph, facility_id=fid, name=g.loc[g.facility_id == fid, "name_display"].iloc[0], group_size=len(g),
                                max_distance_m=round(float(dmax), 1), share_type=kind))
shared_phone = pd.DataFrame(shared_rows, columns=["phone", "facility_id", "name", "group_size", "max_distance_m", "share_type"])
print(fac.shape, "| phones shared by several facilities:", shared_phone.phone.nunique())
fac.head()

sp = nodes[["record_id", "source", "cluster", "specialty_canonical"]].dropna(subset=["specialty_canonical"]).copy()
sp["specialty"] = sp.specialty_canonical.str.split(";")
sp = sp.explode("specialty")
sp["specialty"] = sp.specialty.str.strip()
sp = sp[sp.specialty != ""]
sp["source"] = sp.source.map(SRC)
cl2fid = dict(zip(fac.source_record_ids.str.split(" \| ").str[0].map(find), fac.facility_id))
sp["facility_id"] = sp.cluster.map(cl2fid)
link = (sp.groupby(["facility_id", "specialty"]).source.agg(lambda s: " + ".join(dict.fromkeys(s))).rename("specialty_source").reset_index()
        .merge(fac[["facility_id", "name_display", "district_or_governorate"]], on="facility_id", how="left"))
link = link.sort_values(["facility_id", "specialty"]).reset_index(drop=True)

has_sp = set(link.facility_id)
dc = link.assign(district_or_governorate=link.district_or_governorate.fillna("(unknown)"))
counts_ds = dc.groupby(["district_or_governorate", "specialty"]).facility_id.nunique().rename("n_facilities").reset_index()
nosp = (fac[~fac.facility_id.isin(has_sp)].assign(district_or_governorate=lambda d: d.district_or_governorate.fillna("(unknown)"))
        .groupby("district_or_governorate").facility_id.nunique().rename("n_facilities").reset_index().assign(specialty="(no specialty)"))
district_specialty = (pd.concat([counts_ds, nosp[counts_ds.columns]], ignore_index=True)
                      .sort_values(["district_or_governorate", "n_facilities"], ascending=[True, False]).reset_index(drop=True))
print("link rows:", len(link), "| facilities with a specialty:", len(has_sp), "of", len(fac))
display(district_specialty.head(10))

src_flags = fac[["in_osm", "in_geonames", "in_wikipedia"]]
overlap = fac.groupby(["n_sources", "source_combo"]).size().rename("n_facilities").reset_index().sort_values(["n_sources", "n_facilities"], ascending=[True, False])
by_n = fac.n_sources.value_counts().sort_index()

merged_away = int((fac.n_source_records - 1).sum())
total_in = int(sum(IN_COUNTS.values()))
rc = pd.DataFrame([dict(item="input records (OSM + GeoNames + Wikipedia, after cleaning)", rows=total_in),
                   dict(item="records merged into another record (duplicates across sources)", rows=merged_away),
                   dict(item="facilities in facilities_merged.csv", rows=len(fac)),
                   dict(item="check: input - merged = facilities", rows=total_in - merged_away),
                   dict(item="facility-specialty link rows (separate table, not part of the count)", rows=len(link))])
stage_df = pd.DataFrame([sum1, sum2])

# ---- Checks
all_ids = [x for s in fac.source_record_ids for x in s.split(" | ")]
assert len(all_ids) == len(set(all_ids)) == len(nodes) and set(all_ids) == set(nodes.record_id), "a record was lost or used twice"
assert total_in - merged_away == len(fac), "row counts do not reconcile"
assert fac.facility_id.is_unique
assert (fac.n_sources == fac[["in_osm", "in_geonames", "in_wikipedia"]].sum(axis=1)).all()
assert (stage_df.rows_after == stage_df.rows_before - stage_df.merged_pairs).all()
assert (fac.groupby("facility_id").size() == 1).all()
for _, r in stage_df.iterrows():
    assert r.one_to_one == r.confirmed_candidates - r.one_to_many - r.many_to_one - r.many_to_many
print("OK: no record lost, no record used twice, counts reconcile")
display(rc)
display(stage_df.T)
display(overlap)

# Figure 1: facilities by number of sources
f1 = by_n.reindex([1, 2, 3], fill_value=0)
f1.index = ["1 source", "2 sources", "3 sources"]
ax = f1.plot.bar(color="#4C72B0", rot=0, figsize=(6, 4))
ax.set_title("Facilities by number of sources that contain them")
ax.set_xlabel("Sources containing the facility"); ax.set_ylabel("Number of facilities")
for p in ax.patches:
    ax.annotate(int(p.get_height()), (p.get_x() + p.get_width() / 2, p.get_height()), ha="center", va="bottom")
plt.tight_layout(); plt.savefig(FIGS / "facilities_by_source_count.png", dpi=150); plt.show()

# Figure 2: matched vs only on one side, for each merge
f2 = stage_df.set_index("stage")[["merged_pairs", "left_only", "right_only"]]
f2.columns = ["matched (pairs)", "only in left source", "only in right source"]
ax = f2.plot.bar(rot=0, figsize=(8, 4.5), color=["#55A868", "#4C72B0", "#C44E52"])
ax.set_title("Rows matched vs rows found in only one source (each merge)")
ax.set_xlabel("Merge step"); ax.set_ylabel("Number of rows")
plt.tight_layout(); plt.savefig(FIGS / "merge_match_counts.png", dpi=150); plt.show()

fac_out = fac[["facility_id", "name_display", "name_ar", "name_en", "facility_type", "latitude", "longitude", "district", "governorate",
               "district_or_governorate", "phone_primary", "phones_all", "hotlines", "phone_shared_with", "phone_share_type", "specialty_canonical", "specialty_unmapped",
               "in_osm", "in_geonames", "in_wikipedia", "n_sources", "source_combo", "n_source_records", "source_record_ids", "match_basis",
               "location_status", "wikipedia_section", "wikipedia_url", "osm_check_date_utc", "geonames_modified_utc", "merged_duplicate_ids"]]
fac_out.to_csv(INTERIM / "facilities_merged.csv", index=False, encoding="utf-8-sig")
link.to_csv(INTERIM / "facility_specialty_link.csv", index=False, encoding="utf-8-sig")
district_specialty.to_csv(INTERIM / "district_specialty_counts.csv", index=False, encoding="utf-8-sig")

pairs_all = pd.concat([pairs1, pairs2], ignore_index=True)
pairs_all[pairs_all.classification == "confirmed"].to_csv(REPORTS / "integration_matches.csv", index=False, encoding="utf-8-sig")
review = pairs_all[pairs_all.classification == "review"].assign(decision="")
review.to_csv(REPORTS / "integration_match_review.csv", index=False, encoding="utf-8-sig")
shared_phone.to_csv(REPORTS / "shared_phone_review.csv", index=False, encoding="utf-8-sig")
rc.to_csv(REPORTS / "integration_row_counts.csv", index=False)
stage_df.to_csv(REPORTS / "integration_cardinality.csv", index=False)
overlap.to_csv(REPORTS / "facility_source_overlap.csv", index=False)

try:
    import tabulate  # noqa
    md_table = lambda df: df.to_markdown(index=False)
except ImportError:
    md_table = lambda df: "```\n" + df.to_string(index=False) + "\n```"

only = {s: int((fac.source_combo == s).sum()) for s in ["OSM", "GeoNames", "Wikipedia"]}
wiki_unlocated = int(((fac.source_combo == "Wikipedia") & (fac.location_status != "known")).sum())
no_coord = int(fac.latitude.isna().sum())
n_review_noncomp = int(review.reason.str.contains("not comparable").sum()) if len(review) else 0
n_review_amb = int(review.reason.str.startswith("ambiguous").sum()) if len(review) else 0
cols = ["stage", "rows_left", "rows_right", "candidate_pairs", "confirmed_candidates", "one_to_one", "one_to_many", "many_to_one",
        "many_to_many", "merged_pairs", "review_pairs", "near_but_different_names", "left_only", "right_only", "rows_before", "rows_after"]

rep = f'''# Integration Report

Generated: {dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M:%S} UTC

## 1. Inputs and keys
Inputs are the cleaning stage's clean files: OSM {IN_COUNTS["OpenStreetMap"]} rows, GeoNames {IN_COUNTS["GeoNames"]} rows, Wikipedia {IN_COUNTS["Wikipedia"]} rows.
There is **no shared ID** between the sources, so facilities are matched on evidence:
- **OSM <-> GeoNames:** normalised name (`match_key`: Arabic normalisation, generic words such as "hospital/مستشفى" removed) + distance <= {CFG["match_distance_m"]} m. Phone is used when both sides have one (GeoNames has none, so it rarely applies here).
- **Wikipedia <-> the rest:** Wikipedia has no coordinates or phones, so only the normalised name (similarity >= {CFG["wiki_name_sim_high"]}) and a compatible city (Cairo/Giza) are available. These matches are labelled `name_only` in `match_basis`.
- Similarity: difflib ratio; Arabic names compared with Arabic, English with English. Hotlines are excluded from phone matching.

## 2. Key relationship check before each merge
Before any pair is merged, the confirmed candidates are classified by the relationship between the two keys. **Only one-to-one pairs are merged**; the others were moved to review.

{md_table(stage_df[cols])}

## 3. Row counts before and after
{md_table(rc)}

Each input record ends up in exactly one facility (`source_record_ids` in `facilities_merged.csv` lists them). `input - merged = facilities`.

## 4. Facilities by number of sources
{md_table(overlap)}

Figures: `reports/figures/facilities_by_source_count.png`, `reports/figures/merge_match_counts.png`.

## 5. Facilities found in only one source (kept, not dropped)
- Only in OpenStreetMap: **{only["OSM"]}**
- Only in GeoNames: **{only["GeoNames"]}**
- Only in Wikipedia: **{only["Wikipedia"]}** (of which {wiki_unlocated} have no known location; the Wikipedia "Specialized hospitals" section lists no city)
- Facilities without coordinates: {no_coord}

How to read them: a facility that exists only in OSM is mostly a **coverage finding** (OSM is the largest and most detailed source, while GeoNames lists only a few hospitals and the Wikipedia list is short), not necessarily a defect. Part of the single-source rows can also be a **missed match** because of naming differences; those risky cases are listed in `reports/integration_match_review.csv`.

## 6. Pairs needing a human decision
`reports/integration_match_review.csv` has {len(review)} pairs (column `decision` is empty for the team): {n_review_amb} are ambiguous (not one-to-one), {n_review_noncomp} are close together but have names that cannot be compared (Arabic on one side and English on the other). They were **not merged**, so no facility was lost or wrongly combined.

## 7. Phones shared by several facilities (for the validation stage)
{shared_phone.phone.nunique()} phone numbers appear on more than one facility ({len(shared_phone)} facilities). They are **not merged** (different names), but each is explained in `phone_share_type`:
{md_table(shared_phone.groupby("share_type").phone.nunique().rename("phones").reset_index()) if len(shared_phone) else "none"}
Details: `reports/shared_phone_review.csv`. `same_location` = clinics/doctors in one building sharing a reception number (a real-world explanation); `different_locations` needs a manual look.

## 8. Other outputs
- `data/interim/facility_specialty_link.csv`: {len(link)} rows ({len(has_sp)} facilities have at least one specialty).
- `data/interim/district_specialty_counts.csv`: facilities per district (district, else governorate) and specialty.

## 9. Limitations
- `district` is empty for most OSM records and OSM has no governorate, so `district_or_governorate` is unknown for many facilities ({int(fac.district_or_governorate.isna().sum())} of {len(fac)}); we do not guess an area from coordinates. The district figure should state this.
- Name similarity is character based (no transliteration), so an Arabic name in one source and an English name in the other cannot be compared; only distance/phone can connect them.
- Wikipedia matches rely on the name only; common names (e.g. "Al-Salam Hospital") can belong to several branches, which is why one-to-many cases are sent to review.
- Coordinates and districts come from OSM first, then GeoNames; GeoNames has only a governorate, so `district` is often empty and the governorate is used instead (`district_or_governorate`).
'''
(REPORTS / "integration_report.md").write_text(rep, encoding="utf-8")
log.info("Saved facilities_merged.csv (%d rows), link table (%d), report", len(fac), len(link))
print(rep[:1800])

n1, n2, n3 = (int(by_n.get(k, 0)) for k in (1, 2, 3))
tot = max(len(fac), 1)
print(f"Facilities in 1 source : {n1} ({100*n1/tot:.0f}%)  -> found by only one source. Either that source has better coverage there (a coverage finding),")
print("                         or the same facility is written differently elsewhere and the match was missed (a data-quality risk).")
print(f"Facilities in 2 sources: {n2} ({100*n2/tot:.0f}%)  -> two independent sources agree: higher confidence in existence, name and location.")
print(f"Facilities in 3 sources: {n3} ({100*n3/tot:.0f}%)  -> best confirmed facilities (the three sources agree).")
print(f"Only OSM: {only['OSM']} | only GeoNames: {only['GeoNames']} | only Wikipedia: {only['Wikipedia']} | review pairs not merged: {len(review)}")

multi = fac[fac.n_sources >= 2]
sample = (multi if len(multi) else fac).sample(min(3, len(fac)), random_state=CFG["trace_seed"])
for _, r in sample.iterrows():
    print("=" * 90, f"\nFACILITY {r.facility_id} | {r.name_display} | sources: {r.source_combo} | basis: {r.match_basis}")
    ids = r.source_record_ids.split(" | ")
    display(nodes[nodes.record_id.isin(ids)][["record_id", "name_display", "name_ar", "name_en", "latitude", "longitude", "phone_primary", "specialty_canonical"]])
log.info("Integration run finished OK.")
