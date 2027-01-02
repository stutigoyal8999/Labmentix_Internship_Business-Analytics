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


def _second_city(engine, name="Otherburg"):
    with engine.begin() as conn:
        return conn.execute(text(
            "INSERT INTO dim_city (city_name, state_name, latitude, longitude, elevation_m) "
            "VALUES (:n, 'Otherland', 51.0, 11.0, 50) RETURNING city_id"), {"n": name}).scalar_one()


def _hot(day, temp):
    return (f"2024-07-{day:02d}", temp, 10.0, 20.0, 0.0)


def test_task7_heatwaves_need_3_consecutive_days_and_a_gap_ends_a_run(db):
    engine, city_id = db
    rows = [_hot(1, 30.0), _hot(2, 31.0), _hot(3, 33.0),          # run of 3, 30.0 counts
            _hot(4, 29.9),                                        # breaks the run
            _hot(5, 30.0), _hot(6, 30.0),                         # run of 2: too short
            _hot(7, None),                                        # missing day
            _hot(8, 30.0), _hot(9, 35.0), _hot(10, 31.0), _hot(11, 30.0),   # run of 4
            _hot(12, 29.0),                                       # breaks the run
            _hot(13, 30.0), _hot(14, None), _hot(15, 30.0), _hot(16, 30.0)]  # NULL splits 1 + 2
    _load(engine, city_id, rows)
    result = [(r.start_date, r.end_date, r.length_days, float(r.peak_temp_c))
              for r in _run(engine, 7)]
    assert result == [(dt.date(2024, 7, 1), dt.date(2024, 7, 3), 3, 33.0),
                      (dt.date(2024, 7, 8), dt.date(2024, 7, 11), 4, 35.0)]


def test_task8_longest_heatwave_per_year_keeps_ties_and_counts_years_not_rows(db):
    engine, city_a = db
    city_b = _second_city(engine)

    def wave(start, length):
        return [(f"{start[:8]}{int(start[8:]) + i:02d}", 31.0, 10.0, 20.0, 0.0)
                for i in range(length)]
    # Testburg has TWO 4-day heatwaves in 2016 (July and September): both tie for the longest.
    _load(engine, city_a,
          wave("2015-07-01", 3) + wave("2016-07-01", 4) + wave("2016-09-01", 4),
          first="2015-01-01", last="2016-12-31")
    _load(engine, city_b, wave("2015-07-01", 5) + wave("2016-07-01", 4),
          first="2015-01-01", last="2016-12-31")
    result = [(r.year, r.city_name, r.start_date.month, r.length_days, r.years_as_longest)
              for r in _run(engine, 8)]
    # 2015: Otherburg 5 days beats Testburg 3.
    # 2016: all three 4-day heatwaves are listed, but Testburg counts as ONE year, not two.
    assert result == [(2015, "Otherburg", 7, 5, 2), (2016, "Otherburg", 7, 4, 2),
                      (2016, "Testburg", 7, 4, 1), (2016, "Testburg", 9, 4, 1)]


def test_task9_trend_is_the_slope_of_the_annual_means_per_decade(db):
    engine, city_id = db
    flat = _second_city(engine)
    years = ("2015-06-01", "2016-06-01", "2017-06-01")
    _load(engine, city_id, [(d, 20.0, 10.0, m, 0.0) for d, m in zip(years, (10.0, 11.0, 12.0))],
          first="2015-01-01", last="2017-12-31")
    _load(engine, flat, [(d, 20.0, 10.0, 9.0, 0.0) for d in years],
          first="2015-01-01", last="2017-12-31")
    first, second = _run(engine, 9)
    # Annual means 10, 11, 12 rise by 1.0 per year, which is 10.00 per decade, a perfect line
    assert (first.rank, first.city_name, float(first.trend_c_per_decade),
            float(first.r_squared)) == (1, "Testburg", 10.00, 1.0)
    assert (second.city_name, float(second.trend_c_per_decade)) == ("Otherburg", 0.0)


def test_task10_counts_days_strictly_above_15_and_ignores_missing_means(db):
    engine, city_id = db
    values = [("2024-07-01", 15.0), ("2024-07-02", 15.01), ("2024-07-03", 20.0),
              ("2024-07-04", None), ("2025-07-01", 20.0)]
    with engine.begin() as conn:
        upsert(conn, build_dim_date("2024-01-01", "2025-12-31"), "dim_date", ["date_key"])
        for day, pm25 in values:
            conn.execute(text(
                "INSERT INTO fact_air_daily (city_id, date_key, pm25_mean, hours_present) "
                "VALUES (:c, :d, :p, 24)"), {"c": city_id, "d": day, "p": pm25})
    result = [(r.year, r.days_above_15, r.days_with_data) for r in _run(engine, 10)]
    # 2024: 15.01 and 20.0 are above 15 (15.0 is not); the NULL day has no mean
    assert result == [(2024, 2, 3), (2025, 1, 1)]


def _daily_air(engine, city_id, rows):
    """rows: (date, pm10_mean, o3_max8h). Fills fact_air_daily (dim_date must exist)."""
    with engine.begin() as conn:
        for day, pm10, o3 in rows:
            conn.execute(text(
                "INSERT INTO fact_air_daily (city_id, date_key, pm10_mean, o3_max8h, "
                "hours_present) VALUES (:c, :d, :p, :o, 24)"),
                {"c": city_id, "d": day, "p": pm10, "o": o3})


def test_task11_rolling_ozone_matches_the_hand_value_and_the_daily_table(db):
    from tests.test_database import _build_daily, _hourly
    engine, city_id = db
    daily = _build_daily(engine, _hourly(city_id, days=2))   # ozone = hour x 10
    rows = _run(engine, 11)
    # Best window ends at 23:00 and holds hours 16 to 23: (160 + ... + 230) / 8 = 195.00
    assert [(r.date_key, float(r.o3_max8h)) for r in rows] == [
        (dt.date(2024, 7, 1), 195.00), (dt.date(2024, 7, 2), 195.00)]
    # The readable query and the table built by the pipeline give the same numbers
    assert all(float(daily[r.date_key].o3_max8h) == float(r.o3_max8h) for r in rows)


def test_task12_correlation_and_rain_against_dry_days(db):
    engine, city_id = db
    #        wind  rain  pm10
    data = [(10.0, 0.0, 40.0), (20.0, 2.0, 30.0), (30.0, 0.5, 20.0), (40.0, 1.0, 10.0)]
    days = pd.date_range("2024-07-01", periods=4).strftime("%Y-%m-%d")
    weather = [(d, 20.0, 10.0, 15.0, rain) for d, (_, rain, _) in zip(days, data)]
    _load(engine, city_id, weather)
    with engine.begin() as conn:
        for d, (wind, _, _) in zip(days, data):
            conn.execute(text("UPDATE fact_weather_daily SET wind_max_kmh = :w "
                              "WHERE city_id = :c AND date_key = :d"),
                         {"w": wind, "c": city_id, "d": d})
    _daily_air(engine, city_id, [(d, pm10, None) for d, (_, _, pm10) in zip(days, data)])
    (row,) = _run(engine, 12)
    assert row.days_used == 4
    assert float(row.corr_wind_pm10) == -1.0           # pm10 falls by 10 for every +10 of wind
    assert float(row.avg_pm10_rain_days) == 30.00      # only day 2 has more than 1 mm
    assert float(row.avg_pm10_dry_days) == 23.33       # (40 + 20 + 10) / 3; exactly 1.0 mm is dry
    assert float(row.rain_minus_dry) == 6.67           # 30 - 23.33


def test_task13_ozone_on_hot_days_against_cool_days(db):
    engine, city_id = db
    #        tmax   o3_max8h
    data = [(30.0, 120.0),    # hot (30 counts)
            (35.0, 140.0),    # hot
            (24.9, 80.0),     # cool (below 25)
            (20.0, 60.0),     # cool
            (27.0, 500.0),    # between 25 and 30: in neither group
            (33.0, None)]     # hot, but no ozone value: not counted
    days = pd.date_range("2024-07-01", periods=6).strftime("%Y-%m-%d")
    _load(engine, city_id, [(d, t, 10.0, 15.0, 0.0) for d, (t, _) in zip(days, data)])
    _daily_air(engine, city_id, [(d, 20.0, o3) for d, (_, o3) in zip(days, data)])
    (row,) = _run(engine, 13)
    assert (row.hot_days_used, float(row.avg_o3_hot_days)) == (2, 130.00)    # (120 + 140) / 2
    assert (row.cool_days_used, float(row.avg_o3_cool_days)) == (2, 70.00)   # (80 + 60) / 2
    assert float(row.hot_minus_cool) == 60.00


def test_task14_combined_burden_from_z_scores(db):
    engine, city_a = db
    city_b, city_c = _second_city(engine), _add_city_named(engine, "Cville")
    days = pd.date_range("2024-07-01", periods=3).strftime("%Y-%m-%d")
    # hot days (max >= 30): A 1, B 2, C 3.  PM2.5 means: A 10, B 20, C 30.
    plan = {city_a: ([30.0, 20.0, 20.0], 10.0), city_b: ([30.0, 31.0, 20.0], 20.0),
            city_c: ([30.0, 31.0, 32.0], 30.0)}
    for city, (tmax, pm25) in plan.items():
        _load(engine, city, [(d, t, 10.0, 15.0, 0.0) for d, t in zip(days, tmax)])
        with engine.begin() as conn:
            for d in days:
                conn.execute(text(
                    "INSERT INTO fact_air_daily (city_id, date_key, pm25_mean, hours_present) "
                    "VALUES (:c, :d, :p, 24)"), {"c": city, "d": d, "p": pm25})
    rows = _run(engine, 14)
    # Hot days 1, 2, 3: mean 2, population std sqrt(2/3) = 0.8165, z = -1.225, 0, +1.225
    # PM2.5 10, 20, 30: mean 20, std 8.165, z = -1.225, 0, +1.225
    # Combined (average of the two z-scores): C +1.225, B 0.000, A -1.225
    assert [(r.rank, r.city_name, float(r.z_hot_days), float(r.z_pm25), float(r.combined_burden))
            for r in rows] == [(1, "Cville", 1.225, 1.225, 1.225),
                               (2, "Otherburg", 0.0, 0.0, 0.0),
                               (3, "Testburg", -1.225, -1.225, -1.225)]


def _add_city_named(engine, name):
    with engine.begin() as conn:
        return conn.execute(text(
            "INSERT INTO dim_city (city_name, state_name, latitude, longitude, elevation_m) "
            "VALUES (:n, 'X', 50.0, 10.0, 100) RETURNING city_id"), {"n": name}).scalar_one()


def test_task15_completeness_counts_hours_with_a_value_and_keeps_empty_cities(db):
    from tests.test_database import _hourly
    engine, city_id = db
    _second_city(engine)                                   # a city with no air rows
    with engine.begin() as conn:
        upsert(conn, build_dim_date("2024-07-01", "2024-07-31"), "dim_date", ["date_key"])
    frame = _hourly(city_id, days=2)                       # 48 hours, all with values
    day2_first_12 = (frame.ts_utc.dt.day == 2) & (frame.ts_utc.dt.hour < 12)
    frame.loc[day2_first_12, ["pm10_ugm3", "pm25_ugm3", "no2_ugm3", "o3_ugm3"]] = None
    with engine.begin() as conn:
        upsert(conn, frame, "fact_air_hourly", ["city_id", "ts_utc"])
    rows = {r.city_name: r for r in _run(engine, 15)}
    # July has 31 days = 744 expected hours. Present: 24 + 12 = 36. 36 / 744 = 4.8387 -> 4.84
    assert (rows["Testburg"].hours_present, rows["Testburg"].expected_hours,
            float(rows["Testburg"].pct_present)) == (36, 744, 4.84)
    assert (rows["Otherburg"].hours_present, float(rows["Otherburg"].pct_present)) == (0, 0.0)


def test_task16_materialized_view_equals_task_11_and_is_refreshed_by_the_build(db):
    from src.config import ROOT
    from src.load.load_raw import build_fact_air_daily
    from tests.test_database import _build_daily, _hourly
    engine, city_id = db
    _build_daily(engine, _hourly(city_id, days=2))
    with engine.begin() as conn:
        conn.exec_driver_sql(
            (ROOT / "sql" / "05_task16_mv_o3_max8h.sql").read_text(encoding="utf-8"))
    with engine.connect() as conn:
        view = [(r.city_name, r.date_key, float(r.o3_max8h)) for r in conn.execute(text(
            "SELECT * FROM mv_o3_max8h ORDER BY date_key"))]
    assert view == [(r.city_name, r.date_key, float(r.o3_max8h)) for r in _run(engine, 11)]
    # New hourly data arrives; the build step must refresh the view as well
    with engine.begin() as conn:
        upsert(conn, build_dim_date("2024-07-03", "2024-07-03"), "dim_date", ["date_key"])
    from tests.test_database import _hourly as hourly
    more = hourly(city_id, days=3)
    with engine.begin() as conn:
        upsert(conn, more, "fact_air_hourly", ["city_id", "ts_utc"])
    build_fact_air_daily(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM mv_o3_max8h")).scalar_one() == 3
