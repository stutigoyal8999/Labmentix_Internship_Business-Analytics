"""Load step: read the raw files and upsert dimensions and facts into PostgreSQL.

The database can be rebuilt from data/raw/ alone, without calling any API.

Usage:
    python -m src.load.load_raw
"""
import argparse
import io
import json
import logging
from datetime import date

import pandas as pd
from sqlalchemy import text

from src.config import CITIES, RAW_DIR, ROOT
from src.load.db import get_engine
from src.load.run_log import logged_step
from src.load.upsert import upsert
from src.transform.parse import build_dim_date, parse_air, parse_weather

log = logging.getLogger("load")

CITY_BY_SLUG = {city.slug: city for city in CITIES}
BUILD_AIR_DAILY_SQL = ROOT / "sql" / "04_build_fact_air_daily.sql"


def _split_name(path):
    """Return (source, city slug, period) from a raw file name.

    weather_Berlin_2015.json                 -> ('weather', 'Berlin', '2015')
    weather_Berlin_2026-12-23_2027-01-01.json -> ('weather', 'Berlin', '2026-12-23_2027-01-01')
    City slugs contain no underscore, so the first two underscores are the separators.
    """
    source, slug, period = path.stem.split("_", 2)
    return source, slug, period


def raw_files(source, raw_dir=RAW_DIR):
    """Return the raw files of a source, full-year files first, then incremental files.

    Loading in this order lets a later, revised value replace an earlier one.
    """
    def order(path):
        """Sort key: full-year files first, then incremental files, then by period."""
        period = _split_name(path)[2]
        return (len(period) != 4, period, path.name)

    return sorted(raw_dir.glob(f"{source}_*.json"), key=order)


def weather_files(raw_dir=RAW_DIR):
    """Return the raw weather files in load order."""
    return raw_files("weather", raw_dir)


def city_frame(raw_dir=RAW_DIR):
    """Build the dim_city rows. Elevation is the one the API returned for the city."""
    rows = []
    for city in CITIES:
        elevation = None
        for path in sorted(raw_dir.glob(f"weather_{city.slug}_*.json")):
            elevation = json.loads(path.read_text(encoding="utf-8")).get("elevation")
            break
        rows.append({"city_name": city.name, "state_name": city.state,
                     "latitude": city.latitude, "longitude": city.longitude,
                     "elevation_m": elevation})
    frame = pd.DataFrame(rows)
    # Force a numeric column even when no elevation is known, so the staging
    # table gets a numeric type and not text.
    frame["elevation_m"] = pd.to_numeric(frame["elevation_m"])
    return frame


def city_ids(conn):
    """Return {city_name: city_id} from dim_city."""
    rows = conn.execute(text("SELECT city_name, city_id FROM dim_city")).all()
    return {name: city_id for name, city_id in rows}


def read_weather(raw_dir=RAW_DIR):
    """Parse every raw weather file into one DataFrame (city_name plus the fact columns)."""
    frames = []
    for path in weather_files(raw_dir):
        _, slug, _ = _split_name(path)
        frame = parse_weather(json.loads(path.read_text(encoding="utf-8")))
        frame.insert(0, "city_name", CITY_BY_SLUG[slug].name)
        frames.append(frame)
    if not frames:
        raise FileNotFoundError(f"No weather files found in {raw_dir}")
    combined = pd.concat(frames, ignore_index=True)
    # A later file (a revision) replaces an earlier value for the same city and day.
    return combined.drop_duplicates(["city_name", "date_key"], keep="last")


def load_dim_city(engine, raw_dir=RAW_DIR):
    """Upsert the 16 cities."""
    with logged_step(engine, "load_dim_city") as step:
        frame = city_frame(raw_dir)
        step.rows_extracted = len(frame)
        with engine.begin() as conn:
            inserted, updated, unchanged = upsert(conn, frame, "dim_city", ["city_name"])
        step.rows_loaded = inserted + updated
    return inserted, updated, unchanged


def load_dim_date(engine, days):
    """Upsert one dim_date row for every day from the first to the last of `days`."""
    with logged_step(engine, "load_dim_date") as step:
        frame = build_dim_date(min(days), max(days))
        step.rows_extracted = len(frame)
        with engine.begin() as conn:
            inserted, updated, unchanged = upsert(conn, frame, "dim_date", ["date_key"])
        step.rows_loaded = inserted + updated
    return inserted, updated, unchanged


def load_weather(engine, weather):
    """Upsert daily weather. `weather` is the DataFrame returned by read_weather()."""
    with logged_step(engine, "load_fact_weather_daily") as step:
        step.rows_extracted = len(weather)
        step.watermark = str(weather["date_key"].max())
        with engine.begin() as conn:
            frame = weather.assign(city_id=weather["city_name"].map(city_ids(conn)))
            frame = frame.drop(columns="city_name")
            frame = frame[["city_id"] + [c for c in frame.columns if c != "city_id"]]
            inserted, updated, unchanged = upsert(
                conn, frame, "fact_weather_daily", ["city_id", "date_key"])
        step.rows_loaded = inserted + updated
    return inserted, updated, unchanged


STAGE_AIR_DDL = """
CREATE TEMP TABLE stg_fact_air_hourly (
    city_id SMALLINT, ts_utc TIMESTAMPTZ,
    pm10_ugm3 NUMERIC, pm25_ugm3 NUMERIC, no2_ugm3 NUMERIC, o3_ugm3 NUMERIC,
    load_seq INTEGER
) ON COMMIT DROP
"""

COPY_AIR_SQL = (
    "COPY stg_fact_air_hourly (city_id, ts_utc, pm10_ugm3, pm25_ugm3, no2_ugm3, "
    "o3_ugm3, load_seq) FROM STDIN WITH (FORMAT csv, NULL '')"
)

# Rows of a later file (load_seq) win over rows of an earlier file for the same hour.
UPSERT_AIR_SQL = """
WITH changed AS (
    INSERT INTO fact_air_hourly (city_id, ts_utc, pm10_ugm3, pm25_ugm3, no2_ugm3, o3_ugm3)
    SELECT DISTINCT ON (city_id, ts_utc)
           city_id, ts_utc, pm10_ugm3::numeric(7,2), pm25_ugm3::numeric(7,2),
           no2_ugm3::numeric(7,2), o3_ugm3::numeric(7,2)
    FROM stg_fact_air_hourly
    ORDER BY city_id, ts_utc, load_seq DESC
    ON CONFLICT (city_id, ts_utc) DO UPDATE SET
        pm10_ugm3 = EXCLUDED.pm10_ugm3, pm25_ugm3 = EXCLUDED.pm25_ugm3,
        no2_ugm3 = EXCLUDED.no2_ugm3, o3_ugm3 = EXCLUDED.o3_ugm3
    WHERE (fact_air_hourly.pm10_ugm3, fact_air_hourly.pm25_ugm3,
           fact_air_hourly.no2_ugm3, fact_air_hourly.o3_ugm3)
          IS DISTINCT FROM
          (EXCLUDED.pm10_ugm3, EXCLUDED.pm25_ugm3, EXCLUDED.no2_ugm3, EXCLUDED.o3_ugm3)
    RETURNING (xmax = 0) AS inserted
)
SELECT count(*) FILTER (WHERE inserted), count(*) FILTER (WHERE NOT inserted)
FROM changed
"""


def copy_air_frame(conn, frame):
    """Bulk-load one DataFrame into the staging table with PostgreSQL COPY."""
    buffer = io.StringIO()
    frame.to_csv(buffer, index=False, header=False, na_rep="")
    buffer.seek(0)
    conn.connection.cursor().copy_expert(COPY_AIR_SQL, buffer)


def air_date_range(files):
    """Return (first day, last day) covered by the air files, read from their time lists."""
    first = last = None
    for path in files:
        times = json.loads(path.read_text(encoding="utf-8"))["hourly"]["time"]
        if times:
            low, high = date.fromisoformat(times[0][:10]), date.fromisoformat(times[-1][:10])
            first = low if first is None else min(first, low)
            last = high if last is None else max(last, high)
    return first, last


def rebuild_air_daily(conn):
    """Rebuild fact_air_daily from fact_air_hourly with SQL. Returns the new row count."""
    conn.exec_driver_sql(BUILD_AIR_DAILY_SQL.read_text(encoding="utf-8"))
    return conn.execute(text("SELECT count(*) FROM fact_air_daily")).scalar_one()


def build_fact_air_daily(engine):
    """Rebuild fact_air_daily from fact_air_hourly in ONE transaction, as a logged step.

    Used by the pipeline after the quality gate. If the task 16 materialized view
    mv_o3_max8h exists, it is refreshed in the same transaction so it never goes stale.
    Returns the new row count.
    """
    with logged_step(engine, "build_fact_air_daily") as step:
        with engine.begin() as conn:
            rows = rebuild_air_daily(conn)
            if conn.execute(text("SELECT to_regclass('mv_o3_max8h') IS NOT NULL")).scalar_one():
                conn.execute(text("REFRESH MATERIALIZED VIEW mv_o3_max8h"))
            step.watermark = str(conn.execute(
                text("SELECT max(date_key) FROM fact_air_daily")).scalar_one())
        step.rows_loaded = rows
    return rows


def load_air(engine, raw_dir=RAW_DIR, build_daily=True):
    """Load hourly air quality with COPY into staging and upsert it.

    With build_daily=True (the default) the upsert and the rebuild of fact_air_daily run
    in ONE transaction: either both happen or neither does. The pipeline passes
    build_daily=False and builds the daily table itself after the quality gate.
    Returns ((inserted, updated, unchanged), daily_rows or None).
    """
    files = raw_files("air", raw_dir)
    if not files:
        raise FileNotFoundError(f"No air quality files found in {raw_dir}")
    with logged_step(engine, "load_air_hourly_and_build_daily" if build_daily
                     else "load_air_hourly") as step:
        with engine.begin() as conn:
            ids = city_ids(conn)
            conn.exec_driver_sql(STAGE_AIR_DDL)
            staged = 0
            for sequence, path in enumerate(files):
                _, slug, _ = _split_name(path)
                frame = parse_air(json.loads(path.read_text(encoding="utf-8")))
                frame.insert(0, "city_id", ids[CITY_BY_SLUG[slug].name])
                frame["load_seq"] = sequence
                copy_air_frame(conn, frame)
                staged += len(frame)
            step.rows_extracted = staged
            distinct = conn.execute(text(
                "SELECT count(*) FROM (SELECT DISTINCT city_id, ts_utc "
                "FROM stg_fact_air_hourly) d")).scalar_one()
            inserted, updated = conn.execute(text(UPSERT_AIR_SQL)).one()
            daily_rows = rebuild_air_daily(conn) if build_daily else None
            step.watermark = conn.execute(text(
                "SELECT to_char(max(ts_utc) AT TIME ZONE 'UTC', "
                "'YYYY-MM-DD\"T\"HH24:MI\"Z\"') FROM fact_air_hourly")).scalar_one()
        step.rows_loaded = inserted + updated
    return (inserted, updated, distinct - inserted - updated), daily_rows


def load_all(engine, raw_dir=RAW_DIR, sources=("weather", "air"), build_daily=True):
    """Load the chosen sources: parse, then cities, dates and facts.

    Returns ({table: (inserted, updated, unchanged)}, rows of the rebuilt fact_air_daily).
    """
    weather = None
    first_days, last_days = [], []
    if "weather" in sources:
        with logged_step(engine, "parse_raw_weather") as step:
            weather = read_weather(raw_dir)
            step.rows_extracted = len(weather)
            step.watermark = str(weather["date_key"].max())
        first_days.append(weather["date_key"].min())
        last_days.append(weather["date_key"].max())
    if "air" in sources:
        first, last = air_date_range(raw_files("air", raw_dir))
        if first is None:
            raise FileNotFoundError(f"No air quality files found in {raw_dir}")
        first_days.append(first)
        last_days.append(last)

    results = {"dim_city": load_dim_city(engine, raw_dir),
               "dim_date": load_dim_date(engine, [min(first_days), max(last_days)])}
    daily_rows = None
    if weather is not None:
        results["fact_weather_daily"] = load_weather(engine, weather)
    if "air" in sources:
        results["fact_air_hourly"], daily_rows = load_air(
            engine, raw_dir, build_daily)
    return results, daily_rows


def table_counts(engine):
    """Return {table: row count} for the star schema tables."""
    tables = ["dim_city", "dim_date", "fact_weather_daily",
              "fact_air_hourly", "fact_air_daily"]
    with engine.connect() as conn:
        return {t: conn.execute(text(f"SELECT count(*) FROM {t}")).scalar_one()
                for t in tables}


def main():
    """Command line entry point."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Load raw files into PostgreSQL.")
    parser.add_argument("--source", choices=["weather", "air", "both"], default="both")
    args = parser.parse_args()
    sources = ("weather", "air") if args.source == "both" else (args.source,)
    engine = get_engine()
    results, daily_rows = load_all(engine, sources=sources)
    print(f"\n{'table':<22}{'inserted':>10}{'updated':>10}{'unchanged':>11}")
    for table, (inserted, updated, unchanged) in results.items():
        print(f"{table:<22}{inserted:>10}{updated:>10}{unchanged:>11}")
    if daily_rows is not None:
        print(f"\nfact_air_daily rebuilt from fact_air_hourly: {daily_rows} rows")
    print("\nRows in the database:")
    for table, count in table_counts(engine).items():
        print(f"  {table:<22}{count:>10}")


if __name__ == "__main__":
    main()
