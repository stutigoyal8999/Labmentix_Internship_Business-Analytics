"""Transform step: flatten raw Open-Meteo JSON into tidy DataFrames.

The parsers only reshape and convert. They never replace a missing value with a
number: a value that is null in the API response stays NULL in the database.
"""
import pandas as pd

# API field name -> database column name
WEATHER_COLUMNS = {
    "temperature_2m_max": "temp_max_c",
    "temperature_2m_min": "temp_min_c",
    "temperature_2m_mean": "temp_mean_c",
    "precipitation_sum": "precipitation_mm",
    "wind_speed_10m_max": "wind_max_kmh",
    "sunshine_duration": "sunshine_hours",
}
AIR_COLUMNS = {
    "pm10": "pm10_ugm3",
    "pm2_5": "pm25_ugm3",
    "nitrogen_dioxide": "no2_ugm3",
    "ozone": "o3_ugm3",
}
SECONDS_PER_HOUR = 3600

_SEASON_BY_MONTH = {12: "winter", 1: "winter", 2: "winter",
                    3: "spring", 4: "spring", 5: "spring",
                    6: "summer", 7: "summer", 8: "summer",
                    9: "autumn", 10: "autumn", 11: "autumn"}


def meteorological_season(month):
    """Return the meteorological season name for a month number (1 to 12)."""
    return _SEASON_BY_MONTH[month]


def parse_weather(data):
    """Flatten the 'daily' block of an archive response into one row per day.

    Sunshine arrives in seconds and is converted to hours. Temperatures, rain and
    wind keep the units the API returns (degrees C, mm, km/h).
    """
    block = data["daily"]
    frame = pd.DataFrame(
        {"date_key": pd.to_datetime(pd.Series(block["time"])).dt.date})
    for api_name, column in WEATHER_COLUMNS.items():
        frame[column] = pd.to_numeric(pd.Series(block[api_name]))
    frame["sunshine_hours"] = (frame["sunshine_hours"] / SECONDS_PER_HOUR).round(2)
    return frame


def parse_air(data):
    """Flatten the 'hourly' block of an air quality response into one row per hour.

    Timestamps arrive as 'YYYY-MM-DDTHH:MM' in UTC and become timezone-aware UTC.
    """
    block = data["hourly"]
    frame = pd.DataFrame(
        {"ts_utc": pd.to_datetime(pd.Series(block["time"]), utc=True)})
    for api_name, column in AIR_COLUMNS.items():
        frame[column] = pd.to_numeric(pd.Series(block[api_name]))
    return frame


def build_dim_date(first_day, last_day):
    """Return one row per calendar day from first_day to last_day, both included."""
    days = pd.date_range(first_day, last_day, freq="D")
    return pd.DataFrame({
        "date_key": days.date,
        "year": days.year.astype("int16"),
        "month": days.month.astype("int16"),
        "day_of_year": days.dayofyear.astype("int16"),
        "meteorological_season": [meteorological_season(m) for m in days.month],
    })
