import pandas as pd

from src.geonames import filter_hospitals
from src.overpass import extract_osm_rows


def test_geonames_filter_keeps_only_egypt_hsp():
    sample = pd.DataFrame(
        [
            {"country_code": "EG", "feature_class": "S", "feature_code": "HSP", "name": "Hospital"},
            {"country_code": "EG", "feature_class": "S", "feature_code": "HSPC", "name": "Clinic"},
            {"country_code": "US", "feature_class": "S", "feature_code": "HSP", "name": "Other country"},
            {"country_code": "EG", "feature_class": "P", "feature_code": "HSP", "name": "Wrong class"},
        ]
    )

    result = filter_hospitals(sample)

    assert len(result) == 1
    assert result.iloc[0]["name"] == "Hospital"


def test_osm_extraction_reads_node_and_way_center():
    payload = {
        "elements": [
            {
                "type": "node",
                "id": 1,
                "lat": 30.0,
                "lon": 31.0,
                "tags": {"amenity": "hospital", "name": "Hospital A"},
            },
            {
                "type": "way",
                "id": 2,
                "center": {"lat": 30.1, "lon": 31.1},
                "tags": {"amenity": "clinic", "name:ar": "عيادة"},
            },
        ]
    }

    result = extract_osm_rows(payload)

    assert len(result) == 2
    assert result.loc[0, "latitude"] == 30.0
    assert result.loc[1, "longitude"] == 31.1
    assert result.loc[1, "name_ar"] == "عيادة"


def test_manifest_hash_detects_changed_file(tmp_path):
    from src.manifest import (
        calculate_sha256,
        make_manifest_record,
        update_manifest,
        verify_manifest,
    )

    project_root = tmp_path
    raw_dir = project_root / "data" / "raw"
    raw_dir.mkdir(parents=True)
    raw_file = raw_dir / "sample.json"
    raw_file.write_text('{"value": 1}', encoding="utf-8")

    manifest_path = raw_dir / "MANIFEST.csv"
    record = make_manifest_record(
        raw_file,
        project_root,
        "https://example.test/source",
        rows=1,
        notes="test",
        retrieved_at_utc="2026-12-10T00:00:00Z",
    )
    update_manifest(manifest_path, [record])

    assert calculate_sha256(raw_file) == record["sha256"]
    assert len(verify_manifest(manifest_path, project_root)) == 1

    raw_file.write_text('{"value": 2}', encoding="utf-8")
    try:
        verify_manifest(manifest_path, project_root)
    except RuntimeError as exc:
        assert "HASH MISMATCH" in str(exc)
    else:
        raise AssertionError("Expected hash mismatch after modifying raw file.")


def test_wikipedia_stage_refuses_to_publish_without_raw_snapshot(tmp_path):
    from src.wikipedia_stage import run

    raw = tmp_path / "data" / "raw"
    interim = tmp_path / "data" / "interim"
    raw.mkdir(parents=True)
    interim.mkdir(parents=True)
    cfg = {
        "paths": {"raw": "data/raw", "interim": "data/interim"},
        "sources": {"wikipedia": {"snapshot_pattern": "wikipedia_*.html"}},
    }

    try:
        run(tmp_path, cfg, fetch=False)
    except FileNotFoundError as exc:
        assert "three sources" in str(exc)
    else:
        raise AssertionError("Expected missing Wikipedia raw snapshot to stop the stage.")
