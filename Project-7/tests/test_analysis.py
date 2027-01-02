"""Tests for the SQL analysis tasks. Every expected number is calculated by hand."""
import datetime as dt

import pandas as pd
from sqlalchemy import text

from src.analysis.queries import load_queries
from src.load.upsert import upsert
from src.transform.parse import build_dim_date

QUERIES = load_queries()


def _run(engine, task):
    """Run one task of 03_analysis_queries.sql and return its rows."""
    with engine.connect() as conn:
        return conn.execute(text(QUERIES[task][1])).all()


def _load(engine, city_id, rows, first="2024-07-01", last="2024-07-31"):
    """rows: (date, tmax, tmin, tmean, rain). Loads dim_date and fact_weather_daily."""
    frame = pd.DataFrame(rows, columns=["date_key", "temp_max_c", "temp_min_c",
                                        "temp_mean_c", "precipitation_mm"])
    frame["date_key"] = pd.to_datetime(frame["date_key"]).dt.date
    frame.insert(0, "city_id", city_id)
    frame["wind_max_kmh"], frame["sunshine_hours"] = 10.0, 5.0
    with engine.begin() as conn:
        upsert(conn, build_dim_date(first, last), "dim_date", ["date_key"])
        upsert(conn, frame, "fact_weather_daily", ["city_id", "date_key"])


FIVE_DAYS = [("2024-07-01", 30.0, 10.0, 15.0, 1.0),    # hot (30 counts), summer, range 20
             ("2024-07-02", 29.9, 12.0, 16.0, 2.0),    # summer only, range 17.9
             ("2024-07-03", 25.0, -0.5, 17.0, 3.0),    # summer (25 counts), frost, range 25.5
             ("2024-07-04", 24.99, 0.0, 18.0, 4.0),    # not summer, 0.0 is not frost, range 24.99
             ("2024-07-05", None, None, None, None)]   # missing day: ignored everywhere


def test_task1_counts_use_the_thresholds_exactly_and_ignore_missing_days(db):
    engine, city_id = db
    _load(engine, city_id, FIVE_DAYS)
    (row,) = _run(engine, 1)
    assert (row.city_name, row.year) == ("Testburg", 2024)
    assert float(row.avg_temp_c) == 16.50            # (15 + 16 + 17 + 18) / 4
    assert (row.hot_days, row.summer_days, row.frost_days) == (1, 3, 1)
    assert float(row.total_rain_mm) == 10.0          # 1 + 2 + 3 + 4


def test_task2_lists_hottest_days_first_and_skips_missing_values(db):
    engine, city_id = db
    _load(engine, city_id, FIVE_DAYS)
    rows = _run(engine, 2)
    assert [float(r.temp_max_c) for r in rows] == [30.0, 29.9, 25.0, 24.99]
    assert rows[0].date_key == dt.date(2024, 7, 1)


def test_task3_and_task4_halves_and_hot_summer_days(db):
    engine, city_id = db
    _load(engine, city_id, [
        ("2015-06-10", 31.0, 15.0, 10.0, 0.0), ("2015-06-11", 32.0, 16.0, 12.0, 0.0),
        ("2020-07-10", 33.0, 17.0, 14.0, 0.0),
        ("2020-12-10", 35.0, 5.0, 16.0, 0.0)],      # a hot winter day must not count in task 4
        first="2015-01-01", last="2020-12-31")
    (row,) = _run(engine, 3)
    assert float(row.avg_2015_2019_c) == 11.00       # (10 + 12) / 2
    assert float(row.avg_2020_2025_c) == 15.00       # (14 + 16) / 2
    assert float(row.difference_c) == 4.00
    rows = _run(engine, 4)
    assert [(r.year, r.hot_days_all_cities) for r in rows] == [(2015, 2), (2020, 1)]
    assert rows[0].rank == 1                          # 2015 had the most hot summer days


def test_task5_monthly_table_uses_only_the_chosen_city(db):
    engine, city_id = db
    with engine.begin() as conn:
        berlin = conn.execute(text(
            "INSERT INTO dim_city (city_name, state_name, latitude, longitude, elevation_m) "
            "VALUES ('Berlin', 'Berlin', 52.5, 13.4, 38) RETURNING city_id")).scalar_one()
    _load(engine, berlin, [("2015-07-01", 20.0, 10.0, 15.0, 4.0),
                           ("2016-07-01", 30.0, 14.0, 22.0, 6.0)],
          first="2015-01-01", last="2016-12-31")
    _load(engine, city_id, [("2015-07-01", 99.0, 90.0, 95.0, 50.0)],   # other city: ignored
          first="2015-01-01", last="2016-12-31")
    (row,) = _run(engine, 5)
    assert row.month == 7
    assert (float(row.avg_max_c), float(row.avg_min_c)) == (25.0, 12.0)   # (20+30)/2, (10+14)/2
    assert float(row.avg_daily_rain_mm) == 5.00                           # (4 + 6) / 2
    assert float(row.avg_monthly_rain_mm) == 5.0                          # 10 mm over 2 years


def test_task6_average_daily_range(db):
    engine, city_id = db
    _load(engine, city_id, FIVE_DAYS)
    (row,) = _run(engine, 6)
    # (20 + 17.9 + 25.5 + 24.99) / 4 = 88.39 / 4 = 22.0975 -> 22.10
    assert float(row.avg_daily_range_c) == 22.10 and row.rank == 1
