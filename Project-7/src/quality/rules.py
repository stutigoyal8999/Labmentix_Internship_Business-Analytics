"""Data quality rules. Each rule is one SQL query that returns the number of failing rows.

A rule passes when that number is 0. Severity decides what a failure means:
    ERROR - the data is not fit for the marts and the pipeline must stop.
    WARN  - unusual but plausible data; it is recorded and reported, the pipeline goes on.
"""
from typing import NamedTuple


class Rule(NamedTuple):
    """One data quality rule: name, table, severity, SQL, description and stage."""

    name: str
    table: str
    severity: str
    sql: str
    description: str
    stage: str = "staging"   # 'staging' runs before fact_air_daily is built, 'mart' after


# Expected days come from dim_date, so the rules follow the period that was loaded.
RULES = [
    # ---- completeness ----
    Rule("dim_city_has_16_cities", "dim_city", "ERROR",
         "SELECT abs(count(*) - 16) FROM dim_city",
         "All 16 state capitals are present."),
    Rule("dim_date_has_no_gaps", "dim_date", "ERROR",
         "SELECT (max(date_key) - min(date_key) + 1) - count(*) FROM dim_date",
         "dim_date holds every calendar day between its first and last date."),
    Rule("weather_has_one_row_per_city_and_day", "fact_weather_daily", "ERROR",
         "SELECT abs((SELECT count(*) FROM dim_city) * (SELECT count(*) FROM dim_date)"
         " - (SELECT count(*) FROM fact_weather_daily))",
         "fact_weather_daily has 16 cities x every day in dim_date."),
    Rule("air_hourly_has_24_rows_per_city_and_day", "fact_air_hourly", "ERROR",
         "SELECT abs((SELECT count(*) FROM dim_city) * (SELECT count(*) FROM dim_date) * 24"
         " - (SELECT count(*) FROM fact_air_hourly))",
         "fact_air_hourly has 24 rows per city and day."),
    Rule("air_daily_matches_hourly_days", "fact_air_daily", "ERROR",
         "SELECT abs((SELECT count(*) FROM (SELECT DISTINCT city_id,"
         " (ts_utc AT TIME ZONE 'UTC')::date FROM fact_air_hourly) d)"
         " - (SELECT count(*) FROM fact_air_daily))",
         "fact_air_daily has one row for every city-day present in fact_air_hourly."),
    # ---- plausible ranges ----
    Rule("temperature_max_not_below_min", "fact_weather_daily", "ERROR",
         "SELECT count(*) FROM fact_weather_daily WHERE temp_max_c < temp_min_c",
         "The daily maximum temperature is never below the daily minimum."),
    Rule("temperature_in_range_for_germany", "fact_weather_daily", "ERROR",
         "SELECT count(*) FROM fact_weather_daily"
         " WHERE temp_max_c NOT BETWEEN -40 AND 45 OR temp_min_c NOT BETWEEN -40 AND 45",
         "Daily temperatures lie between -40 and 45 degrees C."),
    Rule("precipitation_in_range", "fact_weather_daily", "ERROR",
         "SELECT count(*) FROM fact_weather_daily"
         " WHERE precipitation_mm < 0 OR precipitation_mm > 300",
         "Daily precipitation is between 0 and 300 mm."),
    Rule("wind_in_range", "fact_weather_daily", "ERROR",
         "SELECT count(*) FROM fact_weather_daily"
         " WHERE wind_max_kmh < 0 OR wind_max_kmh > 200",
         "Daily maximum wind is between 0 and 200 km/h."),
    Rule("sunshine_hours_within_a_day", "fact_weather_daily", "ERROR",
         "SELECT count(*) FROM fact_weather_daily"
         " WHERE sunshine_hours < 0 OR sunshine_hours > 24",
         "Sunshine duration is between 0 and 24 hours."),
    Rule("pollutants_not_negative", "fact_air_hourly", "ERROR",
         "SELECT count(*) FROM fact_air_hourly WHERE pm10_ugm3 < 0 OR pm25_ugm3 < 0"
         " OR no2_ugm3 < 0 OR o3_ugm3 < 0",
         "No pollutant concentration is negative."),
    Rule("pollutants_below_sanity_limit", "fact_air_hourly", "ERROR",
         "SELECT count(*) FROM fact_air_hourly WHERE pm10_ugm3 > 1000 OR pm25_ugm3 > 1000"
         " OR no2_ugm3 > 1000 OR o3_ugm3 > 1000",
         "No hourly concentration is above 1000 ug/m3 (a sensor or unit error)."),
    # ---- consistency between tables ----
    Rule("o3_max8h_not_above_hourly_max", "fact_air_daily", "ERROR",
         "SELECT count(*) FROM fact_air_daily d WHERE d.o3_max8h > ("
         " SELECT max(h.o3_ugm3) FROM fact_air_hourly h WHERE h.city_id = d.city_id"
         " AND h.ts_utc >= (d.date_key::timestamp AT TIME ZONE 'UTC') - interval '7 hours'"
         " AND h.ts_utc < ((d.date_key + 1)::timestamp AT TIME ZONE 'UTC'))",
         "An 8-hour ozone mean never exceeds the highest hourly value in its window "
         "(the day plus the 7 hours before it, because a window ending early in the "
         "day reaches into the previous evening)."),
    # ---- warnings: unusual but not impossible ----
    Rule("temp_mean_between_min_and_max", "fact_weather_daily", "WARN",
         "SELECT count(*) FROM fact_weather_daily"
         " WHERE temp_mean_c < temp_min_c OR temp_mean_c > temp_max_c",
         "The daily mean temperature lies between the daily minimum and maximum."),
    Rule("pm25_not_above_pm10", "fact_air_hourly", "WARN",
         "SELECT count(*) FROM fact_air_hourly WHERE pm25_ugm3 > pm10_ugm3",
         "PM2.5 is a part of PM10, so it should not exceed it."),
    Rule("weather_temperature_missing_share", "fact_weather_daily", "WARN",
         "SELECT count(*) FROM fact_weather_daily WHERE temp_max_c IS NULL",
         "No day is missing its maximum temperature."),
    Rule("air_daily_days_with_low_coverage", "fact_air_daily", "WARN",
         "SELECT count(*) FROM fact_air_daily WHERE hours_present < 18",
         "Every day has at least 18 of 24 hours with a pollutant value."),
]

# Rules on the derived table can only run after it has been built.
RULES = [rule._replace(stage="mart") if rule.table == "fact_air_daily" else rule
         for rule in RULES]
