from pathlib import Path
from time import perf_counter
import os
import re
import statistics

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
import plotly.express as px


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

st.set_page_config(
    page_title="NOAA Storm Events Explorer",
    page_icon="🌩️",
    layout="wide",
)


@st.cache_resource
def get_engine():
    return create_engine(
        URL.create(
            "mysql+mysqlconnector",
            username=os.environ["MYSQL_USER"],
            password=os.environ["MYSQL_PASSWORD"],
            host=os.getenv("MYSQL_HOST", "127.0.0.1"),
            port=int(os.getenv("MYSQL_PORT", "3306")),
            database=os.getenv("MYSQL_DATABASE", "noaa_storms"),
        ),
        pool_pre_ping=True,
    )


def load_queries():
    """Read the Workbench file using its numbered query headings."""
    content = (ROOT / "sql" / "queries.sql").read_text(
        encoding="utf-8-sig"
    )

    headings = list(re.finditer(
        r"(?mi)^\s*(?:#|--)\s*(?:Query\s*)?([1-7])\s*[:.]",
        content,
    ))
    covering_heading = re.search(
        r"(?mi)^\s*(?:#|--)\s*Covering\s+vs", content
    )

    if (
        len(headings) != 7
        or [int(m.group(1)) for m in headings] != list(range(1, 8))
        or covering_heading is None
    ):
        raise ValueError(
            "Keep the numbered Q1–Q7 headings and "
            "'# Covering vs non covering index' heading "
            "in queries.sql."
        )

    def selects_in(block):
        block = re.sub(r"(?m)^\s*(?:#|--).*$", "", block)
        output = []
        for statement in block.split(";"):
            statement = re.sub(
                r"^\s*EXPLAIN\s+ANALYZE\s+",
                "",
                statement,
                flags=re.IGNORECASE,
            ).strip()
            if statement.upper().startswith("SELECT"):
                output.append(statement)
        return output

    queries = {}
    for position, match in enumerate(headings):
        end = (
            headings[position + 1].start()
            if position < 6
            else covering_heading.start()
        )
        selects = selects_in(content[match.start():end])
        expected = 2 if match.group(1) in ("4", "6") else 1

        if len(selects) != expected:
            raise ValueError(
                f"Q{match.group(1)}: expected {expected} SELECT(s)."
            )

        if expected == 2:
            normalized = [
                re.sub(r"\s+", " ", sql).strip()
                for sql in selects
            ]
            if normalized[0] != normalized[1]:
                raise ValueError(
                    f"Q{match.group(1)} before/after queries differ."
                )

        queries[f"Q{match.group(1)}"] = selects[0]

    covering_selects = selects_in(
        content[covering_heading.start():]
    )

    # Exclude the event-type ID lookup.
    covering_selects = [
        sql for sql in covering_selects
        if not re.match(
            r"SELECT\s+event_type_id\s+FROM\s+event_types\b",
            sql,
            flags=re.IGNORECASE,
        )
    ]

    if len(covering_selects) != 2:
        raise ValueError(
            "Expected two SELECTs in the covering section, "
            "apart from the event-type ID lookup."
        )

    queries["covering"] = covering_selects[0]
    queries["noncovering"] = covering_selects[1]
    return queries


def run_query(connection, sql):
    started = perf_counter()
    result = connection.execute(text(sql))
    columns = list(result.keys())
    rows = result.fetchall()
    duration = (perf_counter() - started) * 1000
    return pd.DataFrame(rows, columns=columns), duration


def explain(connection, sql):
    result = connection.execute(
        text("EXPLAIN ANALYZE " + sql)
    )
    return "\n".join(str(row[0]) for row in result.fetchall())


def measure(connection, sql):
    run_query(connection, sql)  # Warm-up excluded.
    durations = []
    frame = None
    for _ in range(5):
        frame, duration = run_query(connection, sql)
        durations.append(duration)
    return frame, durations


def index_info(connection, name):
    return connection.execute(text("""
        SELECT COLUMN_NAME, NON_UNIQUE, IS_VISIBLE
        FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = 'storm_events'
          AND INDEX_NAME = :name
        ORDER BY SEQ_IN_INDEX
    """), {"name": name}).fetchall()


EXPERIMENTS = {
    "Q4": {
        "index": "idx_events_begin_datetime",
        "columns": ["begin_datetime"],
        "create": """
            CREATE INDEX idx_events_begin_datetime
            ON storm_events (begin_datetime)
        """,
        "drop": """
            DROP INDEX idx_events_begin_datetime
            ON storm_events
        """,
        "purpose": (
            "Compare full-table/date filtering with a "
            "date-index range scan and index-provided ordering."
        ),
    },
    "Q6": {
        "index": "idx_events_type_magnitude",
        "columns": ["event_type_id", "magnitude"],
        "create": """
            CREATE INDEX idx_events_type_magnitude
            ON storm_events (event_type_id, magnitude)
        """,
        "drop": """
            DROP INDEX idx_events_type_magnitude
            ON storm_events
        """,
        "purpose": (
            "Compare type-based retrieval and sorting with "
            "a reverse composite-index range scan and early LIMIT."
        ),
    },
}


def analyze(connection):
    connection.execute(
        text("ANALYZE TABLE storm_events")
    ).fetchall()


def perform_experiment(sql, config):
    # DDL is not transactional. Use a dedicated autocommit connection.
    with get_engine().connect().execution_options(
        isolation_level="AUTOCOMMIT"
    ) as connection:
        existing = index_info(connection, config["index"])
        if existing and (
            [row[0] for row in existing] != config["columns"]
            or any(row[1] != 1 for row in existing)
            or any(row[2] != "YES" for row in existing)
        ):
            raise ValueError(
                "The named index differs from the expected "
                "visible, nonunique experimental index."
            )

        try:
            if existing:
                connection.execute(text(config["drop"]))

            analyze(connection)
            before_plan = explain(connection, sql)
            before_rows, before_times = measure(connection, sql)

            connection.execute(text(config["create"]))
            analyze(connection)
            after_plan = explain(connection, sql)
            after_rows, after_times = measure(connection, sql)

            return {
                "before_plan": before_plan,
                "after_plan": after_plan,
                "Before": before_times,
                "After": after_times,
                "same_results": before_rows.equals(after_rows),
                "row_count": len(after_rows),
            }
        finally:
            # Restore the intended final design after an error too.
            if not index_info(connection, config["index"]):
                connection.execute(text(config["create"]))


def display_measurements(measurements, key):
    summary = pd.DataFrame({
        "Condition": list(measurements),
        "Median duration (ms)": [
            statistics.median(values)
            for values in measurements.values()
        ],
    })
    st.dataframe(summary, hide_index=True)

    fig = px.bar(
        summary,
        x="Condition",
        y="Median duration (ms)",
        category_orders={"Condition": list(measurements.keys())},
        text_auto=".2f",
    )
    st.plotly_chart(fig, use_container_width=True)

    runs = pd.DataFrame(measurements)
    runs.index = range(1, len(runs) + 1)
    runs.index.name = "Run"
    st.caption("One warm-up excluded; five measured runs.")
    st.dataframe(runs)
    st.download_button(
        "Download timings",
        runs.to_csv().encode("utf-8"),
        file_name=f"{key}_timings.csv",
        mime="text/csv",
        key=f"download_{key}",
    )


TITLES = {
    "Q1": "Damage by event type",
    "Q2": "High-impact events by state",
    "Q3": "Human impact by season",
    "Q4": "Events beginning on May 1, 2024",
    "Q5": "Above-average damage events",
    "Q6": "Largest reported hail-event magnitudes",
    "Q7": "Fatality circumstances",
}

st.title("🌩️ NOAA Storm Events Impact Explorer")
st.caption("2020–2025 · Live MySQL queries and physical-design experiments")

page = st.sidebar.radio(
    "Demonstration",
    ["Application queries", "Before / after indexing",
     "Covering / non-covering"],
)

try:
    queries = load_queries()

    if page == "Application queries":
        selected = st.sidebar.radio(
            "Query",
            list(TITLES),
            format_func=lambda key: f"{key}: {TITLES[key]}",
        )
        sql = queries[selected]
        st.subheader(f"{selected}: {TITLES[selected]}")
        st.code(sql + ";", language="sql")

        result_key = f"result_{selected}"
        plan_key = f"plan_{selected}"
        left, right = st.columns(2)

        with left:
            if st.button("Run query", use_container_width=True):
                with get_engine().connect() as connection:
                    result = run_query(connection, sql)
                st.session_state[result_key] = result

        with right:
            if st.button(
                "Run EXPLAIN ANALYZE",
                use_container_width=True,
            ):
                with get_engine().connect() as connection:
                    plan = explain(connection, sql)
                st.session_state[plan_key] = plan

        if result_key in st.session_state:
            frame, duration = st.session_state[result_key]
            st.metric("Returned rows", len(frame))
            st.caption(
                f"Execution plus full fetch: {duration:,.2f} ms"
            )
            st.dataframe(frame, use_container_width=True)

        if plan_key in st.session_state:
            st.subheader("Last captured execution plan")
            st.code(
                st.session_state[plan_key], language="text"
            )
            st.caption("Rerun to refresh after schema changes.")

    elif page == "Before / after indexing":
        selected = st.sidebar.radio(
            "Experiment",
            ["Q4", "Q6"],
            format_func=lambda key: f"{key}: {TITLES[key]}",
        )
        config = EXPERIMENTS[selected]
        sql = queries[selected]
        saved_key = f"experiment_{selected}"

        st.subheader(f"{selected}: {TITLES[selected]}")
        st.write(config["purpose"])
        st.code(sql + ";", language="sql")
        st.write("Experimental index:")
        st.code(config["create"].strip() + ";", language="sql")

        consent = st.checkbox(
            f"Allow dropping and recreating {config['index']}.",
            key=f"consent_{selected}",
        )

        if st.button(
            "Run BEFORE → create index → AFTER",
            disabled=not consent,
            key=f"run_{selected}",
        ):
            st.session_state.pop(saved_key, None)
            with st.spinner("Running plans and repeated timings…"):
                st.session_state[saved_key] = perform_experiment(
                    sql, config
                )

        if saved_key in st.session_state:
            saved = st.session_state[saved_key]
            st.metric("Returned rows", saved["row_count"])
            st.write(
                "Identical before/after results:",
                saved["same_results"],
            )

            left, right = st.columns(2)
            with left:
                st.subheader("Before")
                st.code(saved["before_plan"], language="text")
            with right:
                st.subheader("After")
                st.code(saved["after_plan"], language="text")

            display_measurements(
                {
                    "Before": saved["Before"],
                    "After": saved["After"],
                },
                selected,
            )
            st.info(
                "Interpret the actual chosen index, rows processed, "
                "and Sort operation. No access method is forced. "
                "These baselines retain all other existing indexes."
            )

    else:
        st.subheader("Covering versus non-covering access")
        st.write(
            "Both queries use the same filters. The second "
            "also requests property damage outside "
            "idx_events_type_date."
        )
        for label, key in [
            ("Covering candidate", "covering"),
            ("Non-covering candidate", "noncovering"),
        ]:
            st.write(label)
            st.code(queries[key] + ";", language="sql")

        if st.button("Run plans and repeated timings"):
            st.session_state.pop("cover_results", None)
            with st.spinner("Running comparison…"):
                with get_engine().connect() as connection:
                    definition = index_info(
                        connection, "idx_events_type_date"
                    )
                    if (
                        [row[0] for row in definition]
                        != ["event_type_id", "begin_datetime"]
                        or any(row[2] != "YES" for row in definition)
                    ):
                        raise ValueError(
                            "Expected visible idx_events_type_date "
                            "(event_type_id, begin_datetime)."
                        )

                    plans, times, frames = {}, {}, {}
                    for label, key in [
                        ("Covering", "covering"),
                        ("Non-covering", "noncovering"),
                    ]:
                        plans[label] = explain(
                            connection, queries[key]
                        )
                        frames[label], times[label] = measure(
                            connection, queries[key]
                        )

                    same_events = (
                        sorted(frames["Covering"]["event_id"].tolist())
                        == sorted(
                            frames["Non-covering"]["event_id"].tolist()
                        )
                    )
                    st.session_state["cover_results"] = {
                        "plans": plans,
                        "times": times,
                        "counts": {
                            label: len(frame)
                            for label, frame in frames.items()
                        },
                        "same_events": same_events,
                    }

        if "cover_results" in st.session_state:
            saved = st.session_state["cover_results"]
            st.write(
                "Same event IDs returned:", saved["same_events"]
            )
            for label, plan in saved["plans"].items():
                st.subheader(label)
                st.write("Returned rows:", saved["counts"][label])
                st.code(plan, language="text")

            display_measurements(
                saved["times"], "covering_comparison"
            )
            st.info(
                "Confirm covering versus non-covering access in "
                "the actual plans. Client timings also include "
                "fetching the extra damage column."
            )


except Exception as exc:
    st.error(f"{type(exc).__name__}: operation failed.")
    if isinstance(exc, (ValueError, FileNotFoundError)):
        st.write(str(exc))
    else:
        st.write(
            "Check your local MySQL connection and SQL file. "
            "Database error details are hidden to protect credentials."
        )