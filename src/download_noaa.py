"""Download and preserve NOAA Storm Events bulk files.

The NOAA directory contains versioned files whose publication suffix changes as
records are updated. This script reads the official directory listing, selects
the newest file for each requested year/file type, and saves the compressed raw
file without modifying it.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv


BASE_URL = "https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/"
FILE_TYPES = ("details", "locations", "fatalities")
PATTERN = re.compile(
    r"StormEvents_(details|locations|fatalities)-ftp_v1\.0_d(\d{4})_c(\d{8})\.csv\.gz$",
    re.IGNORECASE,
)


def requested_years() -> range:
    start = int(os.getenv("NOAA_START_YEAR", "2020"))
    end = int(os.getenv("NOAA_END_YEAR", "2025"))
    if end < start:
        raise ValueError("NOAA_END_YEAR must be greater than or equal to NOAA_START_YEAR")
    return range(start, end + 1)


def directory_files() -> list[str]:
    response = requests.get(BASE_URL, timeout=60)
    response.raise_for_status()
    return re.findall(r'href="([^"]+\.csv\.gz)"', response.text, flags=re.IGNORECASE)


def newest_files(names: list[str], years: range) -> dict[tuple[int, str], str]:
    selected: dict[tuple[int, str], tuple[str, str]] = {}
    for name in names:
        match = PATTERN.match(name)
        if not match:
            continue
        file_type, year_text, created_text = match.groups()
        year = int(year_text)
        file_type = file_type.lower()
        if year not in years or file_type not in FILE_TYPES:
            continue
        key = (year, file_type)
        old = selected.get(key)
        if old is None or created_text > old[1]:
            selected[key] = (name, created_text)
    return {key: value[0] for key, value in selected.items()}


def download(url: str, destination: Path) -> int:
    with requests.get(url, stream=True, timeout=120) as response:
        response.raise_for_status()
        with destination.open("wb") as output:
            total = 0
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    output.write(chunk)
                    total += len(chunk)
    return total


def main() -> None:
    load_dotenv()
    raw_dir = Path(os.getenv("RAW_DATA_DIR", "data/raw"))
    raw_dir.mkdir(parents=True, exist_ok=True)
    years = requested_years()
    selected = newest_files(directory_files(), years)

    missing = [(year, kind) for year in years for kind in FILE_TYPES if (year, kind) not in selected]
    if missing:
        raise RuntimeError(f"Could not find official NOAA files for: {missing}")

    manifest = raw_dir / "download_manifest.tsv"
    with manifest.open("w", encoding="utf-8") as log:
        log.write("downloaded_utc\tyear\tfile_type\tfilename\tbytes\turl\n")
        for year in years:
            for file_type in FILE_TYPES:
                filename = selected[(year, file_type)]
                destination = raw_dir / filename
                if destination.exists() and destination.stat().st_size > 0:
                    size = destination.stat().st_size
                    print(f"Exists: {destination} ({size:,} bytes)")
                else:
                    print(f"Downloading: {filename}")
                    size = download(BASE_URL + filename, destination)
                    print(f"Saved: {destination} ({size:,} bytes)")
                log.write(
                    f"{datetime.now(timezone.utc).isoformat()}\t{year}\t{file_type}\t"
                    f"{filename}\t{size}\t{BASE_URL + filename}\n"
                )

    print(f"Manifest written to {manifest}")


if __name__ == "__main__":
    main()

