import csv
import gzip
from pathlib import Path

raw_dir = Path("data/raw")
found = set()

for path in sorted(raw_dir.glob("StormEvents_details*.csv.gz")):
    with gzip.open(
        path, "rt", encoding="latin-1", newline=""
    ) as stream:
        for row in csv.DictReader(stream):
            value = row["DAMAGE_PROPERTY"].strip().upper()

            for suffix in ("K", "M", "B"):
                if suffix not in found and value.endswith(suffix):
                    print({
                        "event_id": row["EVENT_ID"],
                        "raw_begin": row["BEGIN_DATE_TIME"],
                        "raw_end": row["END_DATE_TIME"],
                        "raw_property_damage": row["DAMAGE_PROPERTY"],
                        "raw_crop_damage": row["DAMAGE_CROPS"],
                    })
                    found.add(suffix)

            if len(found) == 3:
                break

    if len(found) == 3:
        break

print("Damage suffixes sampled:", sorted(found))