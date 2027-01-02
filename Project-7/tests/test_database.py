"""Database tests: upsert, run log, and the SQL that builds fact_air_daily.

The expected numbers in the daily-build test are calculated by hand (see comments).
"""
import datetime as dt

import pandas as pd
import pytest
from sqlalchemy import text

from src.config import ROOT
from src.load.run_log import logged_step
from src.load.upsert import upsert

BUILD_DAILY = (ROOT / "sql" / "04_build_fact_air_daily.sql").read_text(encoding="utf-8")


def _weather(city_id, tmax=(20.0, 21.0, 22.0)):
    days = pd.date_range("2024-07-01", periods=len(tmax)).date
    return pd.DataFrame({"city_id": city_id, "date_key": days, "temp_max_c": list(tmax),
                         "temp_min_c": 10.0, "temp_mean_c": 15.0, "precipitation_mm": 0.0,
                         "wind_max_kmh": 10.0, "sunshine_hours": 5.0})


def _load_weather_dates(engine, frame):
    with engine.begin() as conn:
        for day in frame["date_key"]:
            conn.execute(text(
                "INSERT INTO dim_date VALUES (:d, 2024, 7, 183, 'summer') "
                "ON CONFLICT DO NOTHING"), {"d": day})


def test_upsert_is_idempotent_and_counts_real_changes(db):
    engine, city_id = db
    frame = _weather(city_id)
    _load_weather_dates(engine, frame)
    keys = ["city_id", "date_key"]
    with engine.begin() as conn:
        assert upsert(conn, frame, "fact_weather_daily", keys) == (3, 0, 0)
    with engine.begin() as conn:                       # same data again
        assert upsert(conn, frame, "fact_weather_daily", keys) == (0, 0, 3)
    with engine.begin() as conn:                       # one revised value
        assert upsert(conn, _weather(city_id, (20.0, 99.0, 22.0)),
                      "fact_weather_daily", keys) == (0, 1, 2)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM fact_weather_daily")).scalar_one() == 3


def test_upsert_keeps_missing_values_as_null(db):
    engine, city_id = db
    frame = _weather(city_id, (20.0, None, 22.0))
    _load_weather_dates(engine, frame)
    with engine.begin() as conn:
        upsert(conn, frame, "fact_weather_daily", ["city_id", "date_key"])
        missing = conn.execute(text(
            "SELECT count(*) FROM fact_weather_daily WHERE temp_max_c IS NULL")).scalar_one()
    assert missing == 1                                # stored as NULL, not as 0


def test_logged_step_records_success_and_failure(db):
    engine, _ = db
    with logged_step(engine, "step_ok") as step:
        step.rows_loaded = 7
    with pytest.raises(ValueError):
        with logged_step(engine, "step_bad"):
            raise ValueError("boom")
    with engine.connect() as conn:
        rows = {r.pipeline_step: r for r in conn.execute(text(
            "SELECT pipeline_step, status, rows_loaded, error_message FROM etl_run_log"))}
    assert rows["step_ok"].status == "SUCCESS" and rows["step_ok"].rows_loaded == 7
    assert rows["step_bad"].status == "FAILED" and rows["step_bad"].error_message == "boom"


def _hourly(city_id, days, pm10_missing_hours=()):
    """Hourly rows for whole days. Ozone = hour x 10, PM10 = 10 + (hour mod 2)."""
    times = pd.date_range(f"2024-07-01", periods=24 * days, freq="h", tz="UTC")
    frame = pd.DataFrame({"city_id": city_id, "ts_utc": times})
    frame["pm10_ugm3"] = [10.0 + t.hour % 2 for t in times]
    frame["pm25_ugm3"], frame["no2_ugm3"] = 5.0, 20.0
    frame["o3_ugm3"] = [t.hour * 10.0 for t in times]
    for day, hours in pm10_missing_hours:
        for hour in hours:
            frame.loc[(frame.ts_utc.dt.day == day) & (frame.ts_utc.dt.hour == hour),
                      "pm10_ugm3"] = None
    return frame


def _add_dates(engine, first="2024-07-01", days=2):
    """dim_date rows that fact_air_daily points to."""
    frame = pd.DataFrame({"date_key": pd.date_range(first, periods=days).date,
                          "year": 2024, "month": 7, "day_of_year": 183,
                          "meteorological_season": "summer"})
    with engine.begin() as conn:
        upsert(conn, frame, "dim_date", ["date_key"])


def _build_daily(engine, frame):
    _add_dates(engine)
    with engine.begin() as conn:
        upsert(conn, frame, "fact_air_hourly", ["city_id", "ts_utc"])
        conn.exec_driver_sql(BUILD_DAILY)
        return {r.date_key: r for r in conn.execute(text(
            "SELECT date_key, pm10_mean, pm25_mean, o3_max8h, hours_present "
            "FROM fact_air_daily ORDER BY date_key"))}


def test_daily_air_build_matches_hand_calculation(db):
    engine, city_id = db
    daily = _build_daily(engine, _hourly(city_id, days=2))
    day = daily[dt.date(2024, 7, 1)]
    # PM10 alternates 10, 11 over 24 hours: (12 x 10 + 12 x 11) / 24 = 252 / 24 = 10.50
    assert float(day.pm10_mean) == 10.50
    assert float(day.pm25_mean) == 5.00
    # Ozone is hour x 10. The best 8-hour window ends at 23:00 and holds hours 16 to 23:
    # (160 + 170 + ... + 230) / 8 = 1560 / 8 = 195.00
    assert float(day.o3_max8h) == 195.00
    assert day.hours_present == 24
    # Day 2: the window ending at 00:00 reaches into day 1 but is lower (175), so the
    # maximum is the same 195.00
    assert float(daily[dt.date(2024, 7, 2)].o3_max8h) == 195.00


def test_daily_mean_needs_at_least_18_of_24_hours(db):
    engine, city_id = db
    frame = _hourly(city_id, days=2, pm10_missing_hours=[
        (1, range(0, 7)),    # day 1: 7 hours missing -> 17 present -> NULL
        (2, range(0, 6))])   # day 2: 6 hours missing -> 18 present -> mean is calculated
    daily = _build_daily(engine, frame)
    assert daily[dt.date(2024, 7, 1)].pm10_mean is None
    # Day 2 hours 6 to 23: 9 even hours x 10 + 9 odd hours x 11 = 189; 189 / 18 = 10.50
    assert float(daily[dt.date(2024, 7, 2)].pm10_mean) == 10.50
    assert daily[dt.date(2024, 7, 1)].hours_present == 24   # other pollutants are present
