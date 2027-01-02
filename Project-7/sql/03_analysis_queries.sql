-- Project 7: SQL analysis queries (the 16 tasks of the brief).
-- Each task starts with a line "-- TASK n: ..." and holds exactly one statement, so
-- src/analysis/run_queries.py can run any task on its own.
--
-- Conventions used in every query
--   * Hot day    = temp_max_c >= 30.   Summer day = temp_max_c >= 25 (so every hot day
--     is also a summer day).   Frost day = temp_min_c < 0.
--   * A NULL value never passes a comparison and is ignored by AVG and SUM. Missing
--     data is never turned into zero.
--   * Dates are UTC days. The study period is 2015 to 2025.

-- TASK 1: Per city and year: average temperature, hot days, summer days, frost days, total rain
SELECT
    c.city_name,
    d.year,
    ROUND(AVG(w.temp_mean_c), 2)                      AS avg_temp_c,
    COUNT(*) FILTER (WHERE w.temp_max_c >= 30)        AS hot_days,
    COUNT(*) FILTER (WHERE w.temp_max_c >= 25)        AS summer_days,
    COUNT(*) FILTER (WHERE w.temp_min_c < 0)          AS frost_days,
    ROUND(SUM(w.precipitation_mm), 1)                 AS total_rain_mm
FROM fact_weather_daily w
JOIN dim_city c USING (city_id)
JOIN dim_date d USING (date_key)
GROUP BY c.city_name, d.year
ORDER BY c.city_name, d.year;

-- TASK 2: The 20 hottest days in the data, with city and date
-- Ties on the temperature are ordered by date, then city name, so the result is stable.
SELECT
    c.city_name,
    w.date_key,
    w.temp_max_c
FROM fact_weather_daily w
JOIN dim_city c USING (city_id)
WHERE w.temp_max_c IS NOT NULL
ORDER BY w.temp_max_c DESC, w.date_key, c.city_name
LIMIT 20;

-- TASK 3: Average temperature 2015-2019 vs 2020-2025 per city, and the difference
WITH halves AS (
    SELECT
        c.city_name,
        AVG(w.temp_mean_c) FILTER (WHERE d.year BETWEEN 2015 AND 2019) AS avg_2015_2019,
        AVG(w.temp_mean_c) FILTER (WHERE d.year BETWEEN 2020 AND 2025) AS avg_2020_2025
    FROM fact_weather_daily w
    JOIN dim_city c USING (city_id)
    JOIN dim_date d USING (date_key)
    GROUP BY c.city_name
)
SELECT
    city_name,
    ROUND(avg_2015_2019, 2)                  AS avg_2015_2019_c,
    ROUND(avg_2020_2025, 2)                  AS avg_2020_2025_c,
    ROUND(avg_2020_2025 - avg_2015_2019, 2)  AS difference_c
FROM halves
ORDER BY avg_2020_2025 - avg_2015_2019 DESC, city_name;

-- TASK 4: Hot days per summer (June to August): which year had the most hot days in total?
-- The first row is the answer. The total adds up all 16 cities.
SELECT
    d.year,
    COUNT(*) FILTER (WHERE w.temp_max_c >= 30)                        AS hot_days_all_cities,
    RANK() OVER (ORDER BY COUNT(*) FILTER (WHERE w.temp_max_c >= 30) DESC) AS rank
FROM fact_weather_daily w
JOIN dim_date d USING (date_key)
WHERE d.meteorological_season = 'summer'
GROUP BY d.year
ORDER BY hot_days_all_cities DESC, d.year;

-- TASK 5: Monthly climate table for one city (Berlin): average max, average min, rain
-- avg_monthly_rain_mm is the total rain of a month averaged over the years.
SELECT
    d.month,
    ROUND(AVG(w.temp_max_c), 1)                              AS avg_max_c,
    ROUND(AVG(w.temp_min_c), 1)                              AS avg_min_c,
    ROUND(AVG(w.precipitation_mm), 2)                        AS avg_daily_rain_mm,
    ROUND(SUM(w.precipitation_mm) / COUNT(DISTINCT d.year), 1) AS avg_monthly_rain_mm
FROM fact_weather_daily w
JOIN dim_city c USING (city_id)
JOIN dim_date d USING (date_key)
WHERE c.city_name = 'Berlin'
GROUP BY d.month
ORDER BY d.month;

-- TASK 6: Which city has the largest daily temperature range (max minus min) on average?
-- The first row is the answer.
SELECT
    c.city_name,
    ROUND(AVG(w.temp_max_c - w.temp_min_c), 2) AS avg_daily_range_c,
    RANK() OVER (ORDER BY AVG(w.temp_max_c - w.temp_min_c) DESC) AS rank
FROM fact_weather_daily w
JOIN dim_city c USING (city_id)
GROUP BY c.city_name
ORDER BY avg_daily_range_c DESC, c.city_name;
