"""Validate the loaded NOAA Storm Events MySQL database."""

from __future__ import annotations

import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from urllib.parse import quote_plus


TABLES = (
    "episodes", "states", "event_types", "event_sources", "jurisdictions",
    "storm_events", "event_locations", "fatality_types", "fatalities",
)


def engine():
    user = quote_plus(os.environ["MYSQL_USER"])
    password = quote_plus(os.environ["MYSQL_PASSWORD"])
    return create_engine(
        f"mysql+mysqlconnector://{user}:{password}@{os.environ['MYSQL_HOST']}"
        f":{os.environ.get('MYSQL_PORT', '3306')}/{os.environ['MYSQL_DATABASE']}",
        pool_pre_ping=True,
    )


def scalar(connection, query: str):
    return connection.execute(text(query)).scalar()


def main() -> None:
    load_dotenv()
    with engine().connect() as connection:
        print("TABLE COUNTS")
        for table in TABLES:
            print(f"{table}: {scalar(connection, f'SELECT COUNT(*) FROM {table}'):,}")

        print("\nKEY AND FOREIGN-KEY CHECKS")
        checks = {
            "duplicate event IDs": "SELECT COUNT(*) - COUNT(DISTINCT event_id) FROM storm_events",
            "events missing episodes": "SELECT COUNT(*) FROM storm_events e LEFT JOIN episodes p ON p.episode_id=e.episode_id WHERE p.episode_id IS NULL",
            "events missing jurisdictions": "SELECT COUNT(*) FROM storm_events e LEFT JOIN jurisdictions j ON j.jurisdiction_id=e.jurisdiction_id WHERE j.jurisdiction_id IS NULL",
            "events missing event types": "SELECT COUNT(*) FROM storm_events e LEFT JOIN event_types t ON t.event_type_id=e.event_type_id WHERE t.event_type_id IS NULL",
            "locations missing events": "SELECT COUNT(*) FROM event_locations l LEFT JOIN storm_events e ON e.event_id=l.event_id WHERE e.event_id IS NULL",
            "fatalities missing events": "SELECT COUNT(*) FROM fatalities f LEFT JOIN storm_events e ON e.event_id=f.event_id WHERE e.event_id IS NULL",
            "fatalities missing types": "SELECT COUNT(*) FROM fatalities f LEFT JOIN fatality_types t ON t.fatality_type_id=f.fatality_type_id WHERE t.fatality_type_id IS NULL",
        }
        for label, query in checks.items():
            value = scalar(connection, query)
            status = "PASS" if value == 0 else "FAIL"
            print(f"{status}: {label}: {value}")

        print("\nVALUE CHECKS")
        value_checks = {
            "events with negative damage": "SELECT COUNT(*) FROM storm_events WHERE property_damage_usd < 0 OR crop_damage_usd < 0",
            "events with negative casualties": "SELECT COUNT(*) FROM storm_events WHERE injuries_direct < 0 OR injuries_indirect < 0 OR deaths_direct < 0 OR deaths_indirect < 0",
            "events with invalid dates": "SELECT COUNT(*) FROM storm_events WHERE begin_datetime IS NULL",
            "event date minimum": "SELECT MIN(begin_datetime) FROM storm_events",
            "event date maximum": "SELECT MAX(begin_datetime) FROM storm_events",
            "total property damage": "SELECT COALESCE(SUM(property_damage_usd), 0) FROM storm_events",
            "total crop damage": "SELECT COALESCE(SUM(crop_damage_usd), 0) FROM storm_events",
        }
        for label, query in value_checks.items():
            print(f"{label}: {scalar(connection, query)}")


if __name__ == "__main__":
    main()

