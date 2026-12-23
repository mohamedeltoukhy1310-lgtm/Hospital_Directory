import json
import logging

import pandas as pd

from .http_client import request_with_retry


OVERPASS_SOURCE_URL = "https://overpass-api.de/api/interpreter"


def build_overpass_query(osm_config):
    english_names = "|".join(osm_config.get(
        "english_governorate_names", ["Cairo", "Giza"]
    ))
    arabic_names = "|".join(osm_config.get(
        "arabic_governorate_names", ["القاهرة", "الجيزة", "الجيزه"]
    ))
    query_timeout = int(osm_config.get("query_timeout_seconds", 120))

    # The query first finds Cairo and Giza governorate relations inside Egypt.
    # It then converts those relations to Overpass areas and retrieves facilities.
    return f"""
[out:json][timeout:{query_timeout}];
area["ISO3166-1"="EG"][admin_level=2]->.egypt;

(
  relation(area.egypt)
    ["boundary"="administrative"]
    ["admin_level"="4"]
    ["name"~"({arabic_names})",i];

  relation(area.egypt)
    ["boundary"="administrative"]
    ["admin_level"="4"]
    ["name:en"~"({english_names})",i];
)->.governorates;

.governorates map_to_area -> .study_areas;

(
  nwr["amenity"~"^(hospital|clinic)$"](area.study_areas);
  nwr["healthcare"~"^(hospital|clinic)$"](area.study_areas);
);

out center tags;
""".strip()


def fetch_overpass_json(session, osm_config, output_path):
    logger = logging.getLogger(__name__)
    query = build_overpass_query(osm_config)

    response = request_with_retry(
        session,
        "POST",
        osm_config["endpoint"],
        timeout=int(osm_config.get("request_timeout_seconds", 180)),
        max_retries=int(osm_config.get("max_retries", 5)),
        backoff_seconds=float(osm_config.get("backoff_seconds", 3)),
        data={"data": query},
    )

    raw_bytes = response.content
    response.close()

    try:
        payload = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Overpass returned a response that is not valid UTF-8 JSON.") from exc

    remark = payload.get("remark", "")
    if remark and ("runtime error" in remark.lower() or not payload.get("elements")):
        raise RuntimeError(f"Overpass query returned an error: {remark}")

    elements = payload.get("elements", [])
    if not elements:
        raise RuntimeError(
            "Overpass returned zero elements. Check the governorate-name filters "
            "in config.yaml and inspect the query before continuing."
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(raw_bytes)

    logger.info("Saved raw Overpass response: %s (%s elements)", output_path, len(elements))
    return payload, len(elements)


def extract_osm_rows(payload):
    rows = []

    for element in payload.get("elements", []):
        tags = element.get("tags") or {}

        if element.get("type") == "node":
            point = element
        else:
            point = element.get("center") or {}

        rows.append(
            {
                "osm_type": element.get("type"),
                "osm_id": element.get("id"),
                "facility_type": tags.get("amenity") or tags.get("healthcare"),
                "amenity": tags.get("amenity"),
                "healthcare": tags.get("healthcare"),
                "name": tags.get("name"),
                "name_ar": tags.get("name:ar") or tags.get("name:arz"),
                "name_en": tags.get("name:en"),
                "latitude": point.get("lat"),
                "longitude": point.get("lon"),
                "phone": tags.get("phone") or tags.get("contact:phone"),
                "specialty": (
                    tags.get("healthcare:speciality")
                    or tags.get("healthcare:specialty")
                ),
                "district": (
                    tags.get("addr:district")
                    or tags.get("addr:suburb")
                    or tags.get("addr:city_district")
                    or tags.get("addr:subdistrict")
                    or tags.get("addr:neighbourhood")
                ),
                "source": "OpenStreetMap",
                "tags_json": json.dumps(tags, ensure_ascii=False, sort_keys=True),
            }
        )

    columns = [
        "osm_type",
        "osm_id",
        "facility_type",
        "amenity",
        "healthcare",
        "name",
        "name_ar",
        "name_en",
        "latitude",
        "longitude",
        "phone",
        "specialty",
        "district",
        "source",
        "tags_json",
    ]
    return pd.DataFrame(rows, columns=columns)
