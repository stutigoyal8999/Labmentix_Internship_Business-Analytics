"""Load step: read the raw files and upsert dimensions and facts into PostgreSQL.

The database can be rebuilt from data/raw/ alone, without calling any API.

Usage:
    python -m src.load.load_raw
"""
import json
import logging

import pandas as pd
from sqlalchemy import text

from src.config import CITIES, RAW_DIR
from src.load.db import get_engine
from src.load.run_log import logged_step
from src.load.upsert import upsert
from src.transform.parse import build_dim_date, parse_weather

log = logging.getLogger("load")

CITY_BY_SLUG = {city.slug: city for city in CITIES}


def _split_name(path):
    """Return (source, city slug, period) from a raw file name.

    weather_Berlin_2015.json                 -> ('weather', 'Berlin', '2015')
    weather_Berlin_2026-12-23_2027-01-01.json -> ('weather', 'Berlin', '2026-12-23_2027-01-01')
    City slugs contain no underscore, so the first two underscores are the separators.
    """
    source, slug, period = path.stem.split("_", 2)
    return source, slug, period


def weather_files(raw_dir=RAW_DIR):
    """Return weather files, full-year files first, then incremental files by date.

    Loading in this order lets a later, revised value replace an earlier one.
    """
    def order(path):
        period = _split_name(path)[2]
        return (len(period) != 4, period, path.name)

    return sorted(raw_dir.glob("weather_*.json"), key=order)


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


def load_all(engine, raw_dir=RAW_DIR):
    """Run the weather load: parse the raw files, then cities, dates and weather facts."""
    with logged_step(engine, "parse_raw_weather") as step:
        weather = read_weather(raw_dir)
        step.rows_extracted = len(weather)
        step.watermark = str(weather["date_key"].max())
    return {
        "dim_city": load_dim_city(engine, raw_dir),
        "dim_date": load_dim_date(engine, weather["date_key"]),
        "fact_weather_daily": load_weather(engine, weather),
    }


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
    engine = get_engine()
    results = load_all(engine)
    print(f"\n{'table':<22}{'inserted':>10}{'updated':>10}{'unchanged':>11}")
    for table, (inserted, updated, unchanged) in results.items():
        print(f"{table:<22}{inserted:>10}{updated:>10}{unchanged:>11}")
    print("\nRows in the database:")
    for table, count in table_counts(engine).items():
        print(f"  {table:<22}{count:>10}")


if __name__ == "__main__":
    main()
