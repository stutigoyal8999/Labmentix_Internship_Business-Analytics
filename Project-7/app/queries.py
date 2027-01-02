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
