import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from .config import load_config, validate_contact_email
from .geonames import (
    extract_egypt_text_from_zip,
    filter_hospitals,
    read_geonames_file,
)
from .http_client import create_session
from .manifest import (
    file_mtime_utc,
    make_manifest_record,
    update_manifest,
    verify_manifest,
)
from .overpass import (
    OVERPASS_SOURCE_URL,
    extract_osm_rows,
    fetch_overpass_json,
)


def timestamp_for_filename():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def setup_logging(log_path):
    from .logging_utc import setup_logging as _setup
    _setup(log_path)


def ensure_directories(project_root, paths_config):
    resolved = {}
    for key, relative_path in paths_config.items():
        path = project_root / relative_path
        path.mkdir(parents=True, exist_ok=True)
        resolved[key] = path
    return resolved


def latest_snapshot(raw_dir, pattern):
    candidates = list(Path(raw_dir).glob(pattern))
    if not candidates:
        raise FileNotFoundError(
            f"No saved snapshot found for pattern '{pattern}' in {raw_dir}"
        )
    return max(candidates, key=lambda path: path.name)


def download_geonames_zip(session, geonames_config, output_path):
    import logging
    from .http_client import request_with_retry

    logger = logging.getLogger(__name__)
    response = request_with_retry(
        session,
        "GET",
        geonames_config["url"],
        timeout=180,
        max_retries=5,
        backoff_seconds=3,
        stream=True,
    )

    temporary_path = output_path.with_suffix(output_path.suffix + ".part")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        with temporary_path.open("wb") as file:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    file.write(chunk)
    finally:
        response.close()

    temporary_path.replace(output_path)

    if output_path.stat().st_size == 0:
        output_path.unlink(missing_ok=True)
        raise RuntimeError("GeoNames download produced an empty ZIP file.")

    logger.info("Downloaded GeoNames archive: %s", output_path)
    return output_path


def read_osm_payload(osm_path):
    with Path(osm_path).open("r", encoding="utf-8") as file:
        payload = json.load(file)

    if not isinstance(payload, dict) or "elements" not in payload:
        raise ValueError(f"Invalid Overpass JSON structure in {osm_path}")

    if payload.get("remark") and "runtime error" in payload["remark"].lower():
        raise RuntimeError(
            f"Saved Overpass response contains an error: {payload['remark']}"
        )

    return payload


def write_csv_with_fallback(dataframe, output_path):
    """
    Write a CSV to its normal path. If Windows reports PermissionError
    (commonly because Excel has the file open), save a timestamped copy
    instead of stopping the entire pipeline.
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        dataframe.to_csv(output_path, index=False, encoding="utf-8-sig")
        return output_path
    except PermissionError as original_error:
        fallback_path = output_path.with_name(
            f"{output_path.stem}_{timestamp_for_filename()}{output_path.suffix}"
        )
        try:
            dataframe.to_csv(fallback_path, index=False, encoding="utf-8-sig")
        except PermissionError:
            raise PermissionError(
                f"Cannot write '{output_path}' or fallback file '{fallback_path}'. "
                "Close the CSV in Excel or another application, then rerun "
                "'python pipeline.py'."
            ) from original_error

        logging.getLogger(__name__).warning(
            "Could not overwrite %s (it may be open in Excel). "
            "Saved this run to %s instead.",
            output_path,
            fallback_path,
        )
        return fallback_path


def run_pipeline(config_path, offline=False):
    config_path = Path(config_path).resolve()
    project_root = config_path.parent
    config = load_config(config_path)

    paths = ensure_directories(project_root, config["paths"])
    manifest_path = paths["raw"] / "MANIFEST.csv"
    setup_logging(paths["logs"] / "pipeline.log")
    logger = logging.getLogger("ingestion_pipeline")

    osm_config = config["sources"]["osm"]
    geonames_config = config["sources"]["geonames"]

    if offline:
        logger.info("OFFLINE MODE: no network requests will be made.")

        # Find the saved raw snapshots first.
        osm_path = latest_snapshot(paths["raw"], "osm_cairo_giza_*.json")
        geonames_zip_path = latest_snapshot(paths["raw"], "geonames_egypt_*.zip")
        geonames_txt_path = paths["raw"] / f"{geonames_zip_path.stem}.txt"

        # Re-create the extracted TXT from the ZIP if it is missing.
        # Integrity verification is performed after this step so a missing
        # extracted copy can be safely restored from the preserved ZIP.
        if not geonames_txt_path.exists():
            logger.warning(
                "GeoNames TXT is missing. Re-extracting it from the saved ZIP."
            )
            extract_egypt_text_from_zip(geonames_zip_path, geonames_txt_path)

        # Verify every raw file listed in MANIFEST.csv before processing.
        verified_records = verify_manifest(manifest_path, project_root)
        logger.info(
            "Raw-file integrity verification passed for %s manifest records.",
            len(verified_records),
        )

        osm_retrieved_at = file_mtime_utc(osm_path)
        geonames_retrieved_at = file_mtime_utc(geonames_zip_path)

    else:
        email = validate_contact_email(config)
        product = config["project"].get(
            "user_agent_product", "HospitalDirectoryDataWrangling/1.0"
        )
        user_agent = f"{product} (educational project; contact: {email})"
        session = create_session(user_agent)

        stamp = timestamp_for_filename()
        osm_path = paths["raw"] / f"osm_cairo_giza_{stamp}.json"
        geonames_zip_path = paths["raw"] / f"geonames_egypt_{stamp}.zip"
        geonames_txt_path = paths["raw"] / f"geonames_egypt_{stamp}.txt"

        logger.info("Starting live data collection.")

        try:
            fetch_overpass_json(session, osm_config, osm_path)
            osm_retrieved_at = datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ).replace("+00:00", "Z")

            download_geonames_zip(session, geonames_config, geonames_zip_path)
            geonames_retrieved_at = datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ).replace("+00:00", "Z")

            extract_egypt_text_from_zip(
                geonames_zip_path,
                geonames_txt_path,
            )
        finally:
            session.close()

    # Read and extract the saved OSM snapshot.
    osm_payload = read_osm_payload(osm_path)
    osm_rows = extract_osm_rows(osm_payload)
    osm_output = paths["interim"] / "osm_hospitals_clinics_extracted.csv"
    osm_output = write_csv_with_fallback(osm_rows, osm_output)

    # Read GeoNames using the 19-column order documented in its README.
    geonames_df = read_geonames_file(geonames_txt_path)
    hospital_codes = geonames_config.get("hospital_feature_codes", ["HSP"])
    geonames_hospitals = filter_hospitals(
        geonames_df,
        country_code=geonames_config.get("country_code", "EG"),
        feature_class=geonames_config.get("hospital_feature_class", "S"),
        hospital_feature_codes=hospital_codes,
    )

    geonames_output = paths["interim"] / "geonames_hospitals.csv"
    geonames_output = write_csv_with_fallback(
        geonames_hospitals,
        geonames_output,
    )

    # Count raw records for provenance; GeoNames rows are counted before filtering.
    osm_count = len(osm_payload.get("elements", []))
    geonames_raw_count = len(geonames_df)

    records = [
        make_manifest_record(
            osm_path,
            project_root,
            OVERPASS_SOURCE_URL,
            rows=osm_count,
            notes=(
                "Untouched raw Overpass JSON response for Cairo and Giza "
                "hospital/clinic query."
            ),
            retrieved_at_utc=osm_retrieved_at,
        ),
        make_manifest_record(
            geonames_zip_path,
            project_root,
            geonames_config["url"],
            rows=geonames_raw_count,
            notes=(
                "Original downloaded GeoNames Egypt ZIP archive; "
                "rows counted in EG.txt."
            ),
            retrieved_at_utc=geonames_retrieved_at,
        ),
        make_manifest_record(
            geonames_txt_path,
            project_root,
            geonames_config["url"],
            rows=geonames_raw_count,
            notes=(
                "Unmodified EG.txt extracted from the original GeoNames ZIP archive."
            ),
            retrieved_at_utc=geonames_retrieved_at,
        ),
    ]
    update_manifest(manifest_path, records)

    summary = {
        "project": config["project"]["name"],
        "stage": "ingestion",
        "responsibility": "Data Collection & Ingestion",
        "run_mode": "offline" if offline else "online",
        "raw_integrity_verified": bool(offline),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        ).replace("+00:00", "Z"),
        "osm_raw_file": str(osm_path.relative_to(project_root)),
        "osm_extracted_rows": int(osm_count),
        "geonames_raw_file": str(geonames_zip_path.relative_to(project_root)),
        "geonames_raw_rows": int(geonames_raw_count),
        "geonames_hospital_rows": int(len(geonames_hospitals)),
        "osm_interim_file": str(osm_output.relative_to(project_root)),
        "geonames_interim_file": str(geonames_output.relative_to(project_root)),
        "manifest_file": str(manifest_path.relative_to(project_root)),
    }

    summary_path = paths["reports"] / "collection_summary.json"
    with summary_path.open("w", encoding="utf-8") as file:
        json.dump(summary, file, ensure_ascii=False, indent=2)

    logger.info("Ingestion stage completed successfully.")
    logger.info("OSM elements extracted: %s", osm_count)
    logger.info("GeoNames raw records: %s", geonames_raw_count)
    logger.info("GeoNames hospital records (HSP): %s", len(geonames_hospitals))
    logger.info("Manifest: %s", manifest_path)
    logger.info("Summary: %s", summary_path)

    print("\\n========== COLLECTION SUMMARY ==========")
    print(f"Run mode: {summary['run_mode']}")
    print(f"OSM records: {summary['osm_extracted_rows']}")
    print(f"GeoNames raw records: {summary['geonames_raw_rows']}")
    print(f"GeoNames hospitals (HSP): {summary['geonames_hospital_rows']}")
    print(f"Manifest: {summary['manifest_file']}")
    print("=================================================\\n")

    return summary


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Data collection & ingestion"
    )
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    run_pipeline(args.config, offline=args.offline)


if __name__ == "__main__":
    main()
