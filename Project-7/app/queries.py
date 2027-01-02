"""SQL used by the app pages. Only values from the sidebar widgets are passed as parameters;
the pollutant column comes from a fixed dictionary in common.py, never from free text."""

CITIES = "SELECT city_name FROM dim_city ORDER BY city_name"
YEAR_RANGE = "SELECT MIN(year) AS first_year, MAX(year) AS last_year FROM dim_date"

# ---- Overview ------------------------------------------------------------------
HOTTEST_DAY = """
SELECT c.city_name, w.date_key, w.temp_max_c
FROM fact_weather_daily w
JOIN dim_city c USING (city_id)
JOIN dim_date d USING (date_key)
WHERE d.year BETWEEN :year_from AND :year_to AND w.temp_max_c IS NOT NULL
ORDER BY w.temp_max_c DESC, w.date_key, c.city_name
LIMIT 1
"""

# Heatwave = at least 3 consecutive days with temp_max_c >= 30 (gaps and islands, task 7).
HEATWAVES = """
WITH hot AS (
    SELECT city_id, date_key, temp_max_c,
           date_key - (ROW_NUMBER() OVER (PARTITION BY city_id ORDER BY date_key))::int AS island
    FROM fact_weather_daily
    WHERE temp_max_c >= 30
)
SELECT c.city_name, MIN(h.date_key) AS start_date, MAX(h.date_key) AS end_date,
       COUNT(*) AS length_days, MAX(h.temp_max_c) AS peak_temp_c
FROM hot h
JOIN dim_city c USING (city_id)
GROUP BY c.city_name, h.city_id, h.island
HAVING COUNT(*) >= 3
ORDER BY c.city_name, start_date
"""

HOT_DAYS_PER_YEAR = """
SELECT d.year, COUNT(*) FILTER (WHERE w.temp_max_c >= 30) AS hot_days
FROM fact_weather_daily w
JOIN dim_date d USING (date_key)
WHERE d.year BETWEEN :year_from AND :year_to
GROUP BY d.year
ORDER BY d.year
"""


def pollutant_by_city(column):
    """Average of one daily pollutant value per city in the chosen years."""
    return f"""
    SELECT c.city_name, ROUND(AVG(a.{column}), 2) AS avg_value
    FROM fact_air_daily a
    JOIN dim_city c USING (city_id)
    JOIN dim_date d USING (date_key)
    WHERE d.year BETWEEN :year_from AND :year_to AND a.{column} IS NOT NULL
    GROUP BY c.city_name
    ORDER BY avg_value, c.city_name
    """


# ---- Warming stripes ------------------------------------------------------------
ANNUAL_MEANS = """
SELECT c.city_name, d.year, AVG(w.temp_mean_c)::float8 AS annual_mean_c
FROM fact_weather_daily w
JOIN dim_city c USING (city_id)
JOIN dim_date d USING (date_key)
GROUP BY c.city_name, d.year
ORDER BY c.city_name, d.year
"""

# Same method as SQL task 9: REGR_SLOPE of the annual mean against year + 0.5.
TREND = """
WITH annual AS (
    SELECT c.city_name, d.year, AVG(w.temp_mean_c)::float8 AS annual_mean_c
    FROM fact_weather_daily w
    JOIN dim_city c USING (city_id)
    JOIN dim_date d USING (date_key)
    GROUP BY c.city_name, d.year
)
SELECT city_name, COUNT(*) AS years,
       REGR_SLOPE(annual_mean_c, year + 0.5) * 10 AS slope_c_per_decade,
       REGR_R2(annual_mean_c, year + 0.5)         AS r_squared
FROM annual
GROUP BY city_name
ORDER BY slope_c_per_decade DESC
"""

# ---- City comparison ------------------------------------------------------------
CITY_COMPARISON = """
SELECT
    c.city_name,
    ROUND(COUNT(*) FILTER (WHERE w.temp_max_c >= 30)::numeric
          / COUNT(DISTINCT d.year), 1)                           AS hot_days_per_year,
    ROUND(COUNT(*) FILTER (WHERE w.temp_min_c < 0)::numeric
          / COUNT(DISTINCT d.year), 1)                           AS frost_days_per_year,
    ROUND(SUM(w.precipitation_mm) / COUNT(DISTINCT d.year), 0)   AS rain_mm_per_year,
    ROUND(SUM(w.sunshine_hours) / COUNT(DISTINCT d.year), 0)     AS sunshine_hours_per_year,
    ROUND(AVG(a.pm25_mean), 2)                                   AS avg_pm25
FROM fact_weather_daily w
JOIN dim_city c USING (city_id)
JOIN dim_date d USING (date_key)
LEFT JOIN fact_air_daily a USING (city_id, date_key)
WHERE d.year BETWEEN :year_from AND :year_to
GROUP BY c.city_name
ORDER BY c.city_name
"""


# ---- Air quality ----------------------------------------------------------------
def air_series(column):
    """Daily values of one pollutant for one city."""
    return f"""
    SELECT a.date_key, a.{column} AS value
    FROM fact_air_daily a
    JOIN dim_city c USING (city_id)
    JOIN dim_date d USING (date_key)
    WHERE c.city_name = :city AND d.year BETWEEN :year_from AND :year_to
    ORDER BY a.date_key
    """


def days_above_by_year(column):
    """Days above the guideline per year for one city."""
    return f"""
    SELECT d.year, COUNT(*) FILTER (WHERE a.{column} > :guideline) AS days_above,
           COUNT(a.{column}) AS days_with_data
    FROM fact_air_daily a
    JOIN dim_city c USING (city_id)
    JOIN dim_date d USING (date_key)
    WHERE c.city_name = :city AND d.year BETWEEN :year_from AND :year_to
    GROUP BY d.year
    ORDER BY d.year
    """


def days_above_by_city(column):
    """Days above the guideline per city over the chosen years."""
    return f"""
    SELECT c.city_name, COUNT(*) FILTER (WHERE a.{column} > :guideline) AS days_above,
           COUNT(a.{column}) AS days_with_data
    FROM fact_air_daily a
    JOIN dim_city c USING (city_id)
    JOIN dim_date d USING (date_key)
    WHERE d.year BETWEEN :year_from AND :year_to
    GROUP BY c.city_name
    ORDER BY days_above DESC, c.city_name
    """


# ---- Weather against pollution --------------------------------------------------
# Fixed choices for the widgets. Only these fragments are ever put into the SQL text.
WEATHER_VARIABLES = {
    "Maximum wind (km/h)": "wind_max_kmh",
    "Rain (mm)": "precipitation_mm",
    "Maximum temperature (°C)": "temp_max_c",
    "Sunshine (hours)": "sunshine_hours",
}
DAY_TYPES = {
    "All days": "",
    "Rain days (more than 1 mm)": "AND w.precipitation_mm > 1",
    "Dry days (1 mm or less)": "AND w.precipitation_mm <= 1",
}


def _scatter_base(x_column, y_column, day_clause):
    return f"""
    SELECT w.date_key, w.{x_column}::float8 AS x, a.{y_column}::float8 AS y
    FROM fact_weather_daily w
    JOIN fact_air_daily a USING (city_id, date_key)
    JOIN dim_city c USING (city_id)
    JOIN dim_date d USING (date_key)
    WHERE c.city_name = :city AND d.year BETWEEN :year_from AND :year_to
      AND w.{x_column} IS NOT NULL AND a.{y_column} IS NOT NULL
      AND w.wind_max_kmh BETWEEN :wind_min AND :wind_max
      {day_clause}
    """


def scatter_points(x_column, y_column, day_clause):
    """SQL for the scatter plot points, ordered by date."""
    return _scatter_base(x_column, y_column, day_clause) + " ORDER BY w.date_key"


def scatter_stats(x_column, y_column, day_clause):
    """Regression line and correlation calculated in SQL (same functions as SQL task 12)."""
    return f"""
    WITH base AS ({_scatter_base(x_column, y_column, day_clause)})
    SELECT COUNT(*) AS n, REGR_SLOPE(y, x) AS slope, REGR_INTERCEPT(y, x) AS intercept,
           CORR(y, x) AS correlation, REGR_R2(y, x) AS r_squared
    FROM base
    """


# ---- Data health ----------------------------------------------------------------
RUN_LOG = """
SELECT run_id, pipeline_step, started_at, finished_at, status,
       rows_extracted, rows_loaded, watermark, error_message
FROM etl_run_log
ORDER BY run_id DESC
LIMIT 200
"""

DQ_LATEST = """
SELECT DISTINCT ON (rule_name) rule_name, table_name, severity, passed, failed_rows, checked_at
FROM dq_results
ORDER BY rule_name, checked_at DESC
"""

# ---- Heatwave Calendar ---------------------------------------------------------
CITY_DAILY_MAX = """
SELECT w.date_key, w.temp_max_c
FROM fact_weather_daily w
JOIN dim_city c USING (city_id)
JOIN dim_date d USING (date_key)
WHERE c.city_name = :city AND d.year = :year
ORDER BY w.date_key
"""
