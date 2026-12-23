"""Stage 2 - Wikipedia scraping + GeoNames Arabic names (wired into the pipeline).

Offline by default: reads the saved Wikipedia snapshot in data/raw/. The page is downloaded only with
`python pipeline.py --fetch-wikipedia` (one polite request, identifying User-Agent, saved once with its hash in MANIFEST.csv).
"""
import logging
import time
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

from .config import validate_contact_email
from .manifest import make_manifest_record, update_manifest, utc_now_iso
from .text_processing import normalize_arabic
from .wikipedia_scraper import scrape_hospitals

log = logging.getLogger("wikipedia_stage")


def latest_snapshot(raw_dir, pattern):
    files = sorted(Path(raw_dir).glob(pattern))
    return files[-1] if files else None


def robots_allows(robots_txt, url, agent):
    """True when the text of a robots.txt allows `agent` to fetch `url` (an empty robots.txt allows everything)."""
    rp = RobotFileParser()
    rp.parse(robots_txt.splitlines())
    return rp.can_fetch(agent, url)


def check_robots(url, headers, agent, timeout):
    """Fetch robots.txt of the site and stop if it forbids our request. 4xx (no file) = allowed, 401/403 = forbidden, 5xx = try later."""
    parts = urlsplit(url)
    resp = requests.get(f"{parts.scheme}://{parts.netloc}/robots.txt", headers=headers, timeout=timeout)
    if resp.status_code >= 500:
        raise RuntimeError(f"robots.txt is unavailable (HTTP {resp.status_code}); not downloading, retry later")
    if resp.status_code in (401, 403):
        raise RuntimeError(f"robots.txt answered HTTP {resp.status_code}; treated as 'no access', not downloading")
    allowed = robots_allows(resp.text if resp.status_code == 200 else "", url, agent)
    log.info("robots.txt checked (HTTP %s): %s is %s for agent %s", resp.status_code, url, "ALLOWED" if allowed else "FORBIDDEN", agent)
    if not allowed:
        raise RuntimeError(f"robots.txt forbids fetching {url}")


def fetch_snapshot(root, cfg):
    """Download the Wikipedia list ONCE (after a robots.txt check and a polite pause), save it unchanged under a dated name
    and record it in the manifest. Every later run reads this saved snapshot, never the live site."""
    wcfg = cfg["sources"]["wikipedia"]
    email = validate_contact_email(cfg)
    product = cfg["project"].get("user_agent_product", "HospitalDirectoryDataWrangling/1.0")
    ua = f"{product} (educational project; contact: {email})"
    headers, timeout = {"User-Agent": ua}, (10, int(wcfg.get("request_timeout_seconds", 45)))
    check_robots(wcfg["url"], headers, product.split("/")[0], timeout)
    time.sleep(max(1.0, float(wcfg.get("min_delay_seconds", 1))))      # at least 1 second between requests
    log.info("Downloading %s (single request)", wcfg["url"])
    resp = requests.get(wcfg["url"], headers=headers, timeout=timeout)
    resp.raise_for_status()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = root / cfg["paths"]["raw"] / f"wikipedia_list_of_hospitals_in_egypt_{stamp}.html"
    path.write_bytes(resp.content)
    rows = len(scrape_hospitals(resp.content))
    update_manifest(root / cfg["paths"]["raw"] / "MANIFEST.csv", [make_manifest_record(
        path, root, wcfg["url"], rows=rows, notes="Untouched Wikipedia HTML snapshot (List of hospitals in Egypt); rows = list entries extracted.",
        retrieved_at_utc=utc_now_iso())])
    log.info("Saved %s (%d entries) and recorded it in MANIFEST.csv", path.name, rows)
    return path


def run(root, cfg, fetch=False):
    root = Path(root)
    interim = root / cfg["paths"]["interim"]
    raw = root / cfg["paths"]["raw"]
    out_csv = interim / "wikipedia_hospitals.csv"

    # --- GeoNames: Arabic alternate names split out of the packed cell
    geo_file = interim / "geonames_hospitals.csv"
    if geo_file.exists():
        geo = pd.read_csv(geo_file, dtype=str, encoding="utf-8-sig").fillna("")
        geo["arabic_alternate_names"] = geo["alternatenames"].map(lambda s: " | ".join(dict.fromkeys(
            x.strip() for x in str(s).split(",") if x.strip() and any("؀" <= ch <= "ۿ" for ch in x))))
        geo[["geonameid", "name", "asciiname", "arabic_alternate_names", "latitude", "longitude"]].to_csv(
            interim / "geonames_arabic_names.csv", index=False, encoding="utf-8-sig")
        log.info("GeoNames Arabic names: %d rows (%d with an Arabic name)", len(geo), int((geo.arabic_alternate_names != "").sum()))
    else:
        log.warning("%s missing - run the ingestion stage first", geo_file.name)

    # --- Wikipedia
    pattern = cfg["sources"]["wikipedia"]["snapshot_pattern"]
    snap = latest_snapshot(raw, pattern)
    # Explicit fetch always creates a new immutable dated snapshot; otherwise use the
    # latest saved snapshot. Never silently fall back to an interim CSV without provenance.
    if fetch:
        snap = fetch_snapshot(root, cfg)
    if snap is None:
        raise FileNotFoundError(
            "Wikipedia raw snapshot is missing. Add a real team contact email to "
            "config.yaml, then run `python pipeline.py --fetch-wikipedia`. "
            "The pipeline will not publish a two-source dataset as Project 10 requires three sources."
        )
    wiki = scrape_hospitals(snap.read_bytes())
    wiki = wiki.fillna("")
    wiki["hospital_name_normalized"] = wiki["hospital_name"].map(normalize_arabic)
    wiki["city_or_group_normalized"] = wiki["city_or_group"].map(normalize_arabic)
    wiki.to_csv(out_csv, index=False, encoding="utf-8-sig")
    log.info("Wikipedia: %d entries parsed from %s", len(wiki), snap.name)
    return {"rows": len(wiki), "mode": "snapshot"}
