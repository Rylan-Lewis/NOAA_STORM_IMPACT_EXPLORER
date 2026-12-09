"""Transform NOAA Storm Events CSVs and load the normalized MySQL schema."""

from __future__ import annotations

import argparse
import gzip
import os
import re
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from urllib.parse import quote_plus


RAW_DIR = Path("data/raw")
DETAIL_RE = re.compile(r"StormEvents_details-ftp_v1\.0_d(\d{4})_.*\.csv\.gz$", re.I)
LOCATION_RE = re.compile(r"StormEvents_locations-ftp_v1\.0_d(\d{4})_.*\.csv\.gz$", re.I)
FATALITY_RE = re.compile(r"StormEvents_fatalities-ftp_v1\.0_d(\d{4})_.*\.csv\.gz$", re.I)


def mysql_engine():
    host = os.environ["MYSQL_HOST"]
    port = os.environ.get("MYSQL_PORT", "3306")
    database = os.environ["MYSQL_DATABASE"]
    user = quote_plus(os.environ["MYSQL_USER"])
    password = quote_plus(os.environ["MYSQL_PASSWORD"])
    return create_engine(
        f"mysql+mysqlconnector://{user}:{password}@{host}:{port}/{database}",
        pool_pre_ping=True,
    )


def read_gzip_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, compression="gzip", encoding="latin-1", low_memory=False)


def damage_to_usd(value: object) -> float:
    if pd.isna(value) or str(value).strip() == "":
        return 0.0
    raw = str(value).strip().upper()
    multiplier = 1.0
    if raw[-1:] in {"K", "M", "B"}:
        multiplier = {"K": 1_000.0, "M": 1_000_000.0, "B": 1_000_000_000.0}[raw[-1]]
        raw = raw[:-1]
    try:
        return float(raw) * multiplier
    except ValueError:
        return 0.0


def number(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").fillna(0)


def files_by_year(pattern: re.Pattern[str]) -> dict[int, Path]:
    result: dict[int, Path] = {}
    for path in RAW_DIR.glob("*.csv.gz"):
        match = pattern.match(path.name)
        if match:
            result[int(match.group(1))] = path
    return result


def clean_datetime(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, errors="coerce", format="mixed")


def load_frame(connection: Connection, table: str, frame: pd.DataFrame) -> None:
    if frame.empty:
        return
    frame.to_sql(table, con=connection, if_exists="append", index=False, chunksize=2000, method="multi")


def load_database(replace: bool) -> None:
    detail_files = files_by_year(DETAIL_RE)
    location_files = files_by_year(LOCATION_RE)
    fatality_files = files_by_year(FATALITY_RE)
    years = sorted(detail_files)
    if not years:
        raise RuntimeError("No NOAA Details files found in data/raw")

    details = pd.concat([read_gzip_csv(detail_files[y]).assign(SOURCE_YEAR=y) for y in years], ignore_index=True)
    locations = pd.concat([read_gzip_csv(location_files[y]) for y in years], ignore_index=True)
    fatalities = pd.concat([read_gzip_csv(fatality_files[y]) for y in years], ignore_index=True)

    details["BEGIN_DATE_TIME"] = clean_datetime(details["BEGIN_DATE_TIME"])
    details["END_DATE_TIME"] = clean_datetime(details["END_DATE_TIME"])
    details = details.dropna(subset=["EVENT_ID", "EPISODE_ID", "BEGIN_DATE_TIME", "STATE", "EVENT_TYPE"])
    details["EVENT_ID"] = pd.to_numeric(details["EVENT_ID"], errors="coerce")
    details["EPISODE_ID"] = pd.to_numeric(details["EPISODE_ID"], errors="coerce")
    details = details.dropna(subset=["EVENT_ID", "EPISODE_ID"]).drop_duplicates("EVENT_ID")

    states = details[["STATE"]].drop_duplicates().rename(columns={"STATE": "STATE_CODE"})
    states["STATE_NAME"] = states["STATE_CODE"]

    event_types = details[["EVENT_TYPE"]].drop_duplicates().rename(columns={"EVENT_TYPE": "EVENT_TYPE_NAME"})
    details["SOURCE"] = details["SOURCE"].fillna("Unknown")
    sources = details[["SOURCE"]].drop_duplicates().rename(columns={"SOURCE": "SOURCE_NAME"})

    jurisdictions = details[["STATE", "CZ_TYPE", "CZ_FIPS", "CZ_NAME"]].drop_duplicates()
    jurisdictions = jurisdictions.rename(columns={
        "STATE": "STATE_CODE", "CZ_TYPE": "JURISDICTION_TYPE_RAW",
        "CZ_FIPS": "JURISDICTION_CODE", "CZ_NAME": "JURISDICTION_NAME",
    })
    jurisdictions["JURISDICTION_TYPE"] = jurisdictions["JURISDICTION_TYPE_RAW"].map(
        {"C": "COUNTY", "Z": "ZONE"}
    ).fillna("OTHER")
    jurisdictions["JURISDICTION_NAME"] = jurisdictions["JURISDICTION_NAME"].fillna("Unknown")
    jurisdictions["JURISDICTION_CODE"] = jurisdictions["JURISDICTION_CODE"].fillna(0).astype(str)
    details["CZ_FIPS"] = details["CZ_FIPS"].fillna(0).astype(str)
    details["CZ_NAME"] = details["CZ_NAME"].fillna("Unknown")

    engine = mysql_engine()
    with engine.begin() as connection:
        if replace:
            connection.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            for table in ("fatalities", "event_locations", "storm_events", "jurisdictions", "states", "event_types", "event_sources", "episodes", "fatality_types"):
                connection.execute(text(f"TRUNCATE TABLE {table}"))
            connection.execute(text("SET FOREIGN_KEY_CHECKS = 1"))

        load_frame(connection, "states", states.rename(columns={"STATE_CODE": "state_code", "STATE_NAME": "state_name"}))
        load_frame(connection, "event_types", event_types.rename(columns={"EVENT_TYPE_NAME": "event_type_name"}))
        load_frame(connection, "event_sources", sources.rename(columns={"SOURCE_NAME": "source_name"}))

        state_map = pd.read_sql(text("SELECT state_id, state_code FROM states"), connection)
        type_map = pd.read_sql(text("SELECT event_type_id, event_type_name FROM event_types"), connection)
        source_map = pd.read_sql(text("SELECT source_id, source_name FROM event_sources"), connection)

        jurisdictions = jurisdictions.merge(state_map, left_on="STATE_CODE", right_on="state_code")
        jurisdictions = jurisdictions[["state_id", "JURISDICTION_TYPE", "JURISDICTION_CODE", "JURISDICTION_NAME"]]
        jurisdictions = jurisdictions.rename(columns={
            "state_id": "state_id", "JURISDICTION_TYPE": "jurisdiction_type",
            "JURISDICTION_CODE": "jurisdiction_code", "JURISDICTION_NAME": "jurisdiction_name",
        })
        load_frame(connection, "jurisdictions", jurisdictions)
        jurisdiction_map = pd.read_sql(
            text("SELECT jurisdiction_id, state_id, jurisdiction_type, jurisdiction_code, jurisdiction_name FROM jurisdictions"),
            connection,
        )

        episodes = details[["EPISODE_ID", "SOURCE_YEAR"]].drop_duplicates().rename(columns={
            "EPISODE_ID": "episode_id", "SOURCE_YEAR": "source_year",
        })
        episodes["source_file"] = "NOAA StormEvents details annual file"
        load_frame(connection, "episodes", episodes)

        detail = details.merge(type_map, left_on="EVENT_TYPE", right_on="event_type_name")
        detail = detail.merge(source_map, left_on="SOURCE", right_on="source_name", how="left")

        # Resolve generated jurisdiction IDs using the original NOAA key fields.
        j_key = jurisdiction_map.copy()
        j_key["STATE_CODE"] = j_key["state_id"].map(state_map.set_index("state_id")["state_code"])
        j_key["JURISDICTION_TYPE_RAW"] = j_key["jurisdiction_type"].map({"COUNTY": "C", "ZONE": "Z"}).fillna("M")
        detail = detail.merge(
            j_key[["jurisdiction_id", "STATE_CODE", "JURISDICTION_TYPE_RAW", "jurisdiction_code", "jurisdiction_name"]],
            left_on=["STATE", "CZ_TYPE", "CZ_FIPS", "CZ_NAME"],
            right_on=["STATE_CODE", "JURISDICTION_TYPE_RAW", "jurisdiction_code", "jurisdiction_name"],
            how="left",
            suffixes=("", "_j"),
        )
        if detail["jurisdiction_id"].isna().any():
            missing = int(detail["jurisdiction_id"].isna().sum())
            raise RuntimeError(f"Could not resolve {missing:,} storm events to a jurisdiction")

        events = pd.DataFrame({
            "event_id": detail["EVENT_ID"].astype("int64"),
            "episode_id": detail["EPISODE_ID"].astype("int64"),
            "event_type_id": detail["event_type_id"].astype("int64"),
            "jurisdiction_id": detail["jurisdiction_id"].astype("int64"),
            "source_id": detail["source_id"].fillna(source_map.iloc[0]["source_id"]).astype("int64"),
            "begin_datetime": detail["BEGIN_DATE_TIME"],
            "end_datetime": detail["END_DATE_TIME"],
            "magnitude": pd.to_numeric(detail["MAGNITUDE"], errors="coerce"),
            "magnitude_type": detail["MAGNITUDE_TYPE"],
            "injuries_direct": number(detail["INJURIES_DIRECT"]).astype("int64"),
            "injuries_indirect": number(detail["INJURIES_INDIRECT"]).astype("int64"),
            "deaths_direct": number(detail["DEATHS_DIRECT"]).astype("int64"),
            "deaths_indirect": number(detail["DEATHS_INDIRECT"]).astype("int64"),
            "property_damage_usd": detail["DAMAGE_PROPERTY"].map(damage_to_usd),
            "crop_damage_usd": detail["DAMAGE_CROPS"].map(damage_to_usd),
            "source_year": detail["SOURCE_YEAR"].astype("int64"),
        })
        load_frame(connection, "storm_events", events)

        locations["EVENT_ID"] = pd.to_numeric(locations["EVENT_ID"], errors="coerce")
        locations = locations.dropna(subset=["EVENT_ID", "LOCATION_INDEX", "LOCATION"])
        locations = locations.rename(columns={
            "EVENT_ID": "event_id", "LOCATION_INDEX": "location_index", "LOCATION": "location_text",
            "LATITUDE": "latitude", "LONGITUDE": "longitude",
        })[["event_id", "location_index", "location_text", "latitude", "longitude"]]
        locations["location_index"] = pd.to_numeric(locations["location_index"], errors="coerce").fillna(0).astype(int)
        load_frame(connection, "event_locations", locations.drop_duplicates(["event_id", "location_index"]))

        fatalities["EVENT_ID"] = pd.to_numeric(fatalities["EVENT_ID"], errors="coerce")
        fatalities = fatalities.dropna(subset=["FATALITY_ID", "EVENT_ID", "FATALITY_TYPE"])
        fatalities["FATALITY_DATE"] = pd.to_datetime(
            fatalities["FATALITY_DATE"], errors="coerce", format="mixed"
        ).dt.date
        fatalities["FATALITY_AGE"] = pd.to_numeric(
            fatalities["FATALITY_AGE"], errors="coerce"
        ).round().astype("Int64")
        fatality_types = fatalities[["FATALITY_TYPE"]].drop_duplicates().rename(columns={"FATALITY_TYPE": "fatality_type_name"})
        load_frame(connection, "fatality_types", fatality_types)
        fatality_type_map = pd.read_sql(text("SELECT fatality_type_id, fatality_type_name FROM fatality_types"), connection)
        fatalities = fatalities.merge(fatality_type_map, left_on="FATALITY_TYPE", right_on="fatality_type_name")
        fatality_frame = fatalities.rename(columns={
            "FATALITY_ID": "fatality_id", "EVENT_ID": "event_id", "FATALITY_DATE": "fatality_date",
            "FATALITY_AGE": "age", "FATALITY_SEX": "sex", "FATALITY_LOCATION": "location",
        })[["fatality_id", "event_id", "fatality_type_id", "fatality_date", "age", "sex", "location"]]
        load_frame(connection, "fatalities", fatality_frame.drop_duplicates("fatality_id"))

    print(f"Loaded {len(events):,} storm events, {len(locations):,} locations, and {len(fatality_frame):,} fatalities.")


if __name__ == "__main__":
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--replace", action="store_true", help="Clear project tables before loading")
    args = parser.parse_args()
    load_database(replace=args.replace)

