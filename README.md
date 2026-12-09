# NOAA Storm Events Impact Explorer

A solo DSCI 551 project that manages NOAA Storm Events records for
2020–2025 using MySQL and Python. A Streamlit interface displays query
results, execution plans, and indexing experiments.

## Data

Source: [NOAA/NCEI Storm Events bulk downloads](https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/)

The project uses annual Details, Locations, and Fatalities files in
gzip-compressed CSV format. The evaluated dataset contains:

- 411,457 storm events
- 295,952 event locations
- 6,934 fatality records
- Nine relational tables

Cleaning includes parsing dates, converting K/M/B damage values into
dollars, handling missing values, removing duplicate identifiers, and
building lookup tables. The ETL loads the cleaned records into MySQL;
the export script saves the nine tables as processed CSVs.

## Project structure

- `src/` — acquisition, ETL, validation, and export scripts
- `sql/schema.sql` — tables, constraints, and baseline indexes
- `sql/queries.sql` — seven queries and indexing experiments
- `app/app.py` — Streamlit application
- `data/raw/` — original NOAA files and download manifest
- `data/processed/` — exported tables and export manifest
- `docs/` — report, ER diagram, and supporting results
- `requirements.txt` — Python dependencies
- `.env.example` — connection-setting template

## Setup

Requirements: Python, MySQL 8.0.18 or later, and optionally MySQL Workbench.
The project was evaluated using MySQL 8.0.45.

Run commands from the project’s main folder. Windows PowerShell example:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` with your MySQL host, port, database, username, and password.
The MySQL user must already exist and have the permissions needed for
setup, loading, and index experiments. Do not upload `.env`.

Start MySQL, then open `sql/schema.sql` in Workbench and execute it once
on a fresh database.

## Download, load, and validate

```powershell
python .\src\download_noaa.py
python .\src\etl.py
python .\src\validate.py
python .\src\export_processed.py
```

If the original files are already available in `data/raw/`, downloading
can be skipped.

To intentionally replace an existing load:

```powershell
python .\src\etl.py --replace
```

**Warning:** `--replace` clears the project tables before loading.

NOAA may revise historical files, so later downloads may produce
different counts or results.

## Run the application

```powershell
python -m streamlit run .\app\app.py
```

The application connects directly to MySQL. Workbench does not need to
remain open. Once loaded, the database persists between sessions.

## Queries and experiments

The workload covers damage by event type, high-impact events by state,
seasonal casualties, date-based searches, above-average damage, large
hail events, and fatality circumstances.

Physical-design experiments examine:

- Q4: table scan versus date-index range access
- Q6: composite indexing, ordered retrieval, and early stopping
- Covering versus non-covering index access

Execute `sql/queries.sql` section by section in Workbench:

- Skip a DROP statement if its index does not exist.
- Skip CREATE INDEX if that index already exists.
- Run SELECT without EXPLAIN ANALYZE to display result rows.
- Verify Thunderstorm Wind’s event-type ID before the covering comparison.

The recorded Q6 baseline already had `idx_events_type_date` available.
On a fresh database, create that index before Q6 if reproducing the
recorded indexing conditions.

Streamlit’s experiment controls temporarily remove and recreate the
relevant experimental index. Run experiments without concurrent
Workbench queries or other app sessions.

## Performance measurements

Workbench results are individual EXPLAIN ANALYZE server measurements.
Streamlit reports the median of five execution-plus-fetch measurements
after one excluded warm-up per condition. Index-build time is excluded.

These are separate timing methods. Plans and timings may vary with
available indexes, statistics, caching, and system load.