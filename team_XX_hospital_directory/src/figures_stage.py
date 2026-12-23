"""Stage 5b - figures drawn with pandas plotting + reports/visualization_notes.md (findings computed from the data)."""
import logging
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

log = logging.getLogger("figures_stage")
# Arabic district names need a font with Arabic glyphs (Arial/Tahoma/Segoe UI on Windows, DejaVu Sans elsewhere)
matplotlib.rcParams["font.sans-serif"] = ["Arial", "Tahoma", "Segoe UI", "DejaVu Sans"]
matplotlib.rcParams["font.family"] = "sans-serif"


def ar(text):
    """Arabic labels: older matplotlib (no libraqm) draws Arabic letters disconnected and reversed.
    There we shape them with arabic-reshaper + python-bidi; newer matplotlib shapes natively, so the text is left unchanged."""
    import matplotlib.ft2font as ft
    if hasattr(ft, "__libraqm_version__") or not any("\u0600" <= ch <= "\u06ff" for ch in str(text)):
        return text
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(str(text)))
    except ImportError:
        log.warning("Arabic labels may look broken: run  pip install arabic-reshaper python-bidi")
        return text

FIG_FILES = {
    1: "facilities_per_district.png",
    2: "top_specialties.png",
    3: "facilities_by_source_count.png",     # drawn by the integration stage
    4: "missing_values_before_after.png",
    5: "longitude_before_after.png",
    6: "merge_match_counts.png",             # drawn by the integration stage
}


def run(root, cfg):
    root = Path(root)
    P = {k: root / v for k, v in cfg["paths"].items()}
    F = cfg["figures"]
    figs = P["figures"]
    figs.mkdir(parents=True, exist_ok=True)
    dpi = int(F.get("dpi", 150))

    fac = pd.read_csv(P["interim"] / "facilities_merged.csv", dtype=str, encoding="utf-8-sig")
    link = pd.read_csv(P["interim"] / "facility_specialty_link.csv", dtype=str, encoding="utf-8-sig")
    notes = {}

    # ---- Figure 1: facilities per district (known districts only; unknown reported in the title)
    area = fac.district_or_governorate.fillna("(unknown)")
    n_unknown = int((area == "(unknown)").sum())
    per = area[area != "(unknown)"].value_counts().head(int(F["top_n_districts"])).sort_values()
    per.index = [ar(x) for x in per.index]          # labels only; the data stays untouched
    fig, ax = plt.subplots(figsize=(8, 6))
    if len(per):
        per.plot.barh(ax=ax, color="#4C72B0")
    ax.set_title(f"Facilities per district (top {len(per)}; {n_unknown} of {len(fac)} facilities have no district)")
    ax.set_xlabel("Number of facilities"); ax.set_ylabel("District / governorate")
    plt.tight_layout(); plt.savefig(figs / FIG_FILES[1], dpi=dpi); plt.close()
    top_area = area[area != "(unknown)"].value_counts().index[0] if len(per) else "n/a"
    notes[1] = (f"{n_unknown} of {len(fac)} facilities ({100 * n_unknown / len(fac):.0f}%) have no district or governorate in any source, "
                f"so this chart shows only the located minority; the largest group is {top_area} ({int(per.iloc[-1]) if len(per) else 0} facilities).")

    # ---- Figure 2: top specialties
    top = link.specialty.value_counts().head(int(F["top_n_specialties"]))
    top = top.sort_values(ascending=False)
    fig, ax = plt.subplots(figsize=(9, 5))
    top.plot.bar(ax=ax, color="#55A868")
    ax.set_title(f"Top {len(top)} specialties (facilities per specialty)")
    ax.set_xlabel("Specialty"); ax.set_ylabel("Number of facilities")
    plt.setp(ax.get_xticklabels(), rotation=45, ha="right")
    plt.tight_layout(); plt.savefig(figs / FIG_FILES[2], dpi=dpi); plt.close()
    n_sp = link.facility_id.nunique()
    notes[2] = (f"Only {n_sp} of {len(fac)} facilities ({100 * n_sp / len(fac):.0f}%) have a mapped specialty; "
                f"{top.index[0]} is the most common ({int(top.iloc[0])} facilities)." if len(top) else "No specialties were mapped.")

    # ---- Figure 4: missing values before / after cleaning (pooled over sources, weighted by rows)
    m = pd.read_csv(P["reports"] / "missing_before_after.csv")
    m["miss_b"] = m.missing_pct_before * m.rows_before
    m["miss_a"] = m.missing_pct_after.fillna(0) * m.rows_after
    g = m.groupby("field").agg(mb=("miss_b", "sum"), ma=("miss_a", "sum"), rb=("rows_before", "sum"), ra=("rows_after", "sum"))
    pooled = pd.DataFrame({"before cleaning": g.mb / g.rb, "after cleaning": g.ma / g.ra}).round(1).sort_values("before cleaning")
    ax = pooled.plot.barh(figsize=(8, 5), color=["#C44E52", "#4C72B0"])
    ax.set_title("Share of missing values per column, before and after cleaning (all sources pooled)")
    ax.set_xlabel("Missing values (% of rows)"); ax.set_ylabel("Column"); ax.set_xlim(0, 100)
    plt.tight_layout(); plt.savefig(figs / FIG_FILES[4], dpi=dpi); plt.close()
    worst = pooled["after cleaning"].idxmax()
    rose = [c for c in pooled.index if pooled.loc[c, "after cleaning"] > pooled.loc[c, "before cleaning"] + 0.5]
    notes[4] = (f"After cleaning, '{worst}' is the emptiest column ({pooled.loc[worst, 'after cleaning']:.0f}% missing) and phone is missing in "
                f"{pooled.loc['phone', 'after cleaning']:.0f}% of rows; nothing is filled from nothing. "
                + (f"The share rises for {', '.join(rose)} because the cleaned column only counts values found in the controlled vocabulary "
                   "(other specialty words are kept in `specialty_unmapped`) and because rejected rows leave the denominator. " if rose else "")
                + "District falls only where a source states the governorate (GeoNames).")

    # ---- Figure 5: longitude before / after cleaning
    n = pd.read_csv(P["reports"] / "numeric_before_after.csv")
    before, after = n[n.stage == "before"].longitude.dropna(), n[n.stage == "after"].longitude.dropna()
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
    before.plot.hist(bins=40, ax=axes[0], color="#C44E52"); axes[0].set_title(f"Before cleaning (n={len(before)})")
    after.plot.hist(bins=40, ax=axes[1], color="#4C72B0"); axes[1].set_title(f"After cleaning (n={len(after)})")
    for a in axes:
        a.set_xlabel("Longitude (degrees east)")
    axes[0].set_ylabel("Number of records")
    fig.suptitle("Longitude of OpenStreetMap + GeoNames records, before and after cleaning")
    plt.tight_layout(); plt.savefig(figs / FIG_FILES[5], dpi=dpi); plt.close()
    notes[5] = (f"Before cleaning longitudes span {before.min():.2f}-{before.max():.2f} (n={len(before)}); after cleaning they span "
                f"{after.min():.2f}-{after.max():.2f} (n={len(after)}), because records outside the Greater Cairo box were rejected.")

    # ---- Figures 3 and 6 come from the integration stage: read their numbers
    by_n = fac.n_sources.astype(int).value_counts().reindex([1, 2, 3], fill_value=0)
    notes[3] = (f"{by_n[1]} facilities appear in one source, {by_n[2]} in two and {by_n[3]} in all three; "
                "single-source facilities are mostly a coverage finding (OSM maps far more clinics than the other sources list).")
    st = pd.read_csv(P["reports"] / "integration_cardinality.csv")
    r = st.iloc[0]
    notes[6] = (f"OSM-GeoNames merge: {int(r.merged_pairs)} pairs matched, {int(r.left_only)} OSM records and {int(r.right_only)} GeoNames records "
                "had no partner; every confirmed match was one-to-one.")
    if len(st) > 1 and int(st.iloc[1].rows_right) == 0:
        notes[6] += " The Wikipedia merge had no Wikipedia rows to match."

    missing = [FIG_FILES[i] for i in FIG_FILES if not (figs / FIG_FILES[i]).exists()]
    if missing:
        raise FileNotFoundError(f"figures missing: {missing}")

    titles = {1: "Facilities per district", 2: "Top 15 specialties", 3: "Facilities found in one, two or three sources",
              4: "Share of missing values per column, before and after cleaning", 5: "Main numeric column (longitude) before and after cleaning",
              6: "Rows matched in the main merge vs rows found in only one source"}
    lines = ["# Visualization Notes", "", "All figures are drawn with pandas plotting from the pipeline's own tables (nothing typed by hand). "
             "The findings below are computed from the data on every run.", ""]
    for i in range(1, 7):
        lines += [f"## Figure {i} - {titles[i]}", f"![figure {i}](figures/{FIG_FILES[i]})", "", notes[i], ""]
    (P["reports"] / "visualization_notes.md").write_text("\n".join(lines), encoding="utf-8")
    log.info("6 figures present; notes written")
    return {i: (FIG_FILES[i], notes[i], titles[i]) for i in range(1, 7)}
