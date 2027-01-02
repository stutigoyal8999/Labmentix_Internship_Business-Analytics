"""Tests for the data quality rules and the ERROR gate."""
import pandas as pd
import pytest
from sqlalchemy import text

from src.load.upsert import upsert
from src.quality.checks import DataQualityError, run_quality_checks
from src.quality.rules import RULES
from tests.test_database import BUILD_DAILY, _add_dates, _hourly, _load_weather_dates, _weather


def _rules(*names):
    return [rule for rule in RULES if rule.name in names]


def test_rule_catalogue_is_complete_and_well_formed():
    assert len(RULES) >= 12
    assert len({rule.name for rule in RULES}) == len(RULES)          # unique names
    assert {rule.severity for rule in RULES} <= {"ERROR", "WARN"}
    assert {rule.stage for rule in RULES} == {"staging", "mart"}
    assert all(rule.table == "fact_air_daily" for rule in RULES if rule.stage == "mart")


def test_error_rule_failure_stops_the_pipeline_but_keeps_the_results(db):
    engine, city_id = db
    frame = _weather(city_id)
    frame.loc[1, ["temp_max_c", "temp_min_c"]] = [5.0, 9.0]          # maximum below minimum
    _load_weather_dates(engine, frame)
    with engine.begin() as conn:
        upsert(conn, frame, "fact_weather_daily", ["city_id", "date_key"])
    rules = _rules("temperature_max_not_below_min", "precipitation_in_range")
    with pytest.raises(DataQualityError, match="temperature_max_not_below_min"):
        run_quality_checks(engine, rules=rules)
    with engine.connect() as conn:
        results = {r.rule_name: r for r in conn.execute(text(
            "SELECT rule_name, passed, failed_rows FROM dq_results"))}
        step = conn.execute(text(
            "SELECT status FROM etl_run_log WHERE pipeline_step = 'data_quality_checks'")).scalar_one()
    assert results["temperature_max_not_below_min"].failed_rows == 1
    assert results["precipitation_in_range"].passed is True
    assert step == "FAILED"


def test_clean_data_passes_the_gate(db):
    engine, city_id = db
    frame = _weather(city_id)
    _load_weather_dates(engine, frame)
    with engine.begin() as conn:
        upsert(conn, frame, "fact_weather_daily", ["city_id", "date_key"])
    results = run_quality_checks(
        engine, rules=_rules("temperature_max_not_below_min", "wind_in_range"))
    assert all(failed == 0 for _, failed in results)


def test_warn_rule_failure_does_not_stop_the_pipeline(db):
    engine, city_id = db
    frame = _hourly(city_id, days=1)
    frame.loc[0, "pm25_ugm3"] = 50.0                                 # PM2.5 above PM10
    with engine.begin() as conn:
        upsert(conn, frame, "fact_air_hourly", ["city_id", "ts_utc"])
    results = run_quality_checks(engine, rules=_rules("pm25_not_above_pm10"))
    assert results[0][1] == 1                                        # recorded, not raised


def test_ozone_rule_allows_a_window_that_reaches_into_the_previous_evening(db):
    """Regression test: a high evening followed by a low day gives an 8-hour mean above
    the low day's own hourly maximum. That is correct and must not fail the rule."""
    engine, city_id = db
    frame = _hourly(city_id, days=2)
    frame.loc[frame.ts_utc.dt.hour.between(20, 23) & (frame.ts_utc.dt.day == 1),
              "o3_ugm3"] = 200.0
    frame.loc[frame.ts_utc.dt.day == 2, "o3_ugm3"] = 10.0
    _add_dates(engine)
    with engine.begin() as conn:
        upsert(conn, frame, "fact_air_hourly", ["city_id", "ts_utc"])
        conn.exec_driver_sql(BUILD_DAILY)
    results = run_quality_checks(engine, rules=_rules("o3_max8h_not_above_hourly_max"))
    assert results[0][1] == 0
