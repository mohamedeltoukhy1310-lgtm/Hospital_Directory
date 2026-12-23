from pathlib import Path
from zipfile import ZipFile

import pandas as pd


GEONAMES_COLUMNS = [
    "geonameid",
    "name",
    "asciiname",
    "alternatenames",
    "latitude",
    "longitude",
    "feature_class",
    "feature_code",
    "country_code",
    "cc2",
    "admin1_code",
    "admin2_code",
    "admin3_code",
    "admin4_code",
    "population",
    "elevation",
    "dem",
    "timezone",
    "modification_date",
]


def extract_egypt_text_from_zip(zip_path, output_txt_path):
    zip_path = Path(zip_path)
    output_txt_path = Path(output_txt_path)
    output_txt_path.parent.mkdir(parents=True, exist_ok=True)

    with ZipFile(zip_path, "r") as archive:
        candidates = [
            name for name in archive.namelist()
            if Path(name).name.lower() == "eg.txt"
        ]

        if not candidates:
            raise FileNotFoundError(
                "EG.txt was not found inside the GeoNames Egypt ZIP archive."
            )

        raw_text_bytes = archive.read(candidates[0])

    # Save the extracted text exactly as it exists inside the ZIP.
    output_txt_path.write_bytes(raw_text_bytes)
    return output_txt_path


def read_geonames_file(text_path):
    df = pd.read_csv(
        text_path,
        sep="\t",
        header=None,
        names=GEONAMES_COLUMNS,
        dtype=str,
        keep_default_na=False,
        encoding="utf-8",
    )

    if len(df.columns) != len(GEONAMES_COLUMNS):
        raise ValueError(
            f"Expected {len(GEONAMES_COLUMNS)} GeoNames columns, "
            f"but found {len(df.columns)}."
        )

    return df


def filter_hospitals(
    geonames_df,
    country_code="EG",
    feature_class="S",
    hospital_feature_codes=None,
):
    if hospital_feature_codes is None:
        hospital_feature_codes = ["HSP"]

    mask = (
        geonames_df["country_code"].eq(country_code)
        & geonames_df["feature_class"].eq(feature_class)
        & geonames_df["feature_code"].isin(hospital_feature_codes)
    )

    return geonames_df.loc[mask].copy().reset_index(drop=True)
