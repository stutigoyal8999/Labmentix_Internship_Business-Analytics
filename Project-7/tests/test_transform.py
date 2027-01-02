"""Tests for parsing raw responses and for the raw file naming and load order."""
import pandas as pd
import pytest

from src.load.load_raw import _split_name, raw_files
from src.transform.parse import build_dim_date, meteorological_season, parse_air, parse_weather


def test_parse_weather_converts_sunshine_seconds_to_hours_and_keeps_nulls():
    data = {"daily": {"time": ["2024-07-01", "2024-07-02"],
                      "temperature_2m_max": [31.0, None], "temperature_2m_min": [15.0, 14.0],
                      "temperature_2m_mean": [23.0, 20.0], "precipitation_sum": [0.0, 2.5],
                      "wind_speed_10m_max": [20.0, 25.0],
                      "sunshine_duration": [18426.32, 3600.0]}}
    frame = parse_weather(data)
    assert frame.loc[0, "sunshine_hours"] == 5.12           # 18426.32 s / 3600, 2 decimals
    assert frame.loc[1, "sunshine_hours"] == 1.0
    assert pd.isna(frame.loc[1, "temp_max_c"])              # a missing value stays missing


def test_parse_air_timestamps_are_utc_and_columns_are_renamed():
    data = {"hourly": {"time": ["2022-08-01T00:00", "2022-08-01T01:00"],
                       "pm10": [10.0, 11.0], "pm2_5": [5.0, 6.0],
                       "nitrogen_dioxide": [20.0, 21.0], "ozone": [60.0, 61.0]}}
    frame = parse_air(data)
    assert str(frame["ts_utc"].dt.tz) == "UTC"
    assert list(frame.columns) == ["ts_utc", "pm10_ugm3", "pm25_ugm3", "no2_ugm3", "o3_ugm3"]


@pytest.mark.parametrize("month, season", [(12, "winter"), (1, "winter"), (3, "spring"),
                                           (7, "summer"), (9, "autumn"), (11, "autumn")])
def test_meteorological_seasons(month, season):
    assert meteorological_season(month) == season


def test_dim_date_has_one_row_per_day_including_leap_day():
    frame = build_dim_date("2024-01-01", "2024-12-31")
    assert len(frame) == 366
    assert frame["day_of_year"].max() == 366


def test_raw_file_names_and_load_order(tmp_path):
    for name in ["weather_Berlin_2016.json", "weather_Berlin_2015.json",
                 "weather_Berlin_2016-12-30_2016-12-31.json"]:
        (tmp_path / name).write_text("{}")
    assert _split_name(tmp_path / "weather_Berlin_2016-12-30_2016-12-31.json") == (
        "weather", "Berlin", "2016-12-30_2016-12-31")
    order = [p.name for p in raw_files("weather", tmp_path)]
    # full-year files first, so a later incremental file can revise an earlier value
    assert order == ["weather_Berlin_2015.json", "weather_Berlin_2016.json",
                     "weather_Berlin_2016-12-30_2016-12-31.json"]
