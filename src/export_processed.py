from pathlib import Path
import csv
import json
import os

from dotenv import load_dotenv
import mysql.connector

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

OUTPUT = ROOT / "data" / "processed"
OUTPUT.mkdir(parents=True, exist_ok=True)

TABLES = {
    "episodes": "episode_id",
    "states": "state_id",
    "event_types": "event_type_id",
    "event_sources": "source_id",
    "jurisdictions": "jurisdiction_id",
    "storm_events": "event_id",
    "event_locations": "event_id, location_index",
    "fatality_types": "fatality_type_id",
    "fatalities": "fatality_id",
}

connection = mysql.connector.connect(
    host=os.getenv("MYSQL_HOST", "127.0.0.1"),
    port=int(os.getenv("MYSQL_PORT", "3306")),
    user=os.environ["MYSQL_USER"],
    password=os.environ["MYSQL_PASSWORD"],
    database=os.environ["MYSQL_DATABASE"],
)

manifest = {}

try:
    # Consistent snapshot across all exported InnoDB tables.
    connection.start_transaction(
        isolation_level="REPEATABLE READ",
        consistent_snapshot=True,
        readonly=True,
    )

    for table, ordering in TABLES.items():
        destination = OUTPUT / f"{table}.csv"
        temporary = OUTPUT / f"{table}.csv.part"
        cursor = connection.cursor()
        count = 0

        try:
            cursor.execute(
                f"SELECT * FROM `{table}` ORDER BY {ordering}"
            )
            columns = [column[0] for column in cursor.description]

            with temporary.open(
                "w", encoding="utf-8", newline=""
            ) as stream:
                writer = csv.writer(stream)
                writer.writerow(columns)

                while True:
                    rows = cursor.fetchmany(5000)
                    if not rows:
                        break

                    # Explicit NULL representation, documented below.
                    writer.writerows(
                        [
                            r"\N" if value is None else value
                            for value in row
                        ]
                        for row in rows
                    )
                    count += len(rows)

            temporary.replace(destination)
            manifest[table] = {
                "file": destination.name,
                "rows": count,
                "columns": columns,
            }
            print(f"Saved {destination.name}: {count:,} rows")
        finally:
            cursor.close()

    connection.commit()

    manifest_path = OUTPUT / "export_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "source": "Cleaned normalized MySQL tables",
                "encoding": "UTF-8",
                "null_representation": r"\N",
                "tables": manifest,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"\nFinished. Files saved in: {OUTPUT}")

except Exception:
    connection.rollback()
    raise

finally:
    connection.close()