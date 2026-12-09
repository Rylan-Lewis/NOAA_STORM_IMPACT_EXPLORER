"""Inspect downloaded NOAA compressed CSV files before transformation."""

from __future__ import annotations

import csv
import gzip
from pathlib import Path


RAW_DIR = Path("data/raw")


def inspect_file(path: Path) -> tuple[int, list[str]]:
    with gzip.open(path, mode="rt", encoding="latin-1", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader)
        rows = sum(1 for _ in reader)
    return rows, header


def main() -> None:
    files = sorted(RAW_DIR.glob("*.csv.gz"))
    if not files:
        raise FileNotFoundError(f"No compressed CSV files found in {RAW_DIR.resolve()}")

    output = RAW_DIR / "raw_file_summary.tsv"
    with output.open("w", encoding="utf-8") as report:
        report.write("filename\trows\tcolumns\n")
        for path in files:
            rows, header = inspect_file(path)
            report.write(f"{path.name}\t{rows}\t{len(header)}\n")
            print(f"{path.name}: {rows:,} rows, {len(header)} columns")
            print("  " + ", ".join(header))
    print(f"Summary written to {output}")


if __name__ == "__main__":
    main()

