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

-- TASK 7: Heatwaves: runs of at least 3 consecutive days with temp_max_c >= 30, per city
-- Gaps and islands: after keeping only hot days, date minus a running row number is
-- constant inside one run of consecutive days. A missing (NULL) day is not hot, so it
-- ends a run like any cooler day does.
WITH hot_days AS (
    SELECT
        city_id,
        date_key,
        temp_max_c,
        date_key - (ROW_NUMBER() OVER (PARTITION BY city_id ORDER BY date_key))::int AS island
    FROM fact_weather_daily
    WHERE temp_max_c >= 30
)
SELECT
    c.city_name,
    MIN(h.date_key)   AS start_date,
    MAX(h.date_key)   AS end_date,
    COUNT(*)          AS length_days,
    MAX(h.temp_max_c) AS peak_temp_c
FROM hot_days h
JOIN dim_city c USING (city_id)
GROUP BY c.city_name, h.city_id, h.island
HAVING COUNT(*) >= 3
ORDER BY c.city_name, start_date;

-- TASK 8: The longest heatwave in each year across all cities; which cities appear most often?
-- A heatwave belongs to the year in which it starts. If several heatwaves tie for the longest
-- one of a year, all of them are listed (different cities, or even the same city twice).
-- years_as_longest counts in how many DIFFERENT years the city holds (or shares) the longest
-- heatwave, so the highest values answer the second question.
WITH hot_days AS (
    SELECT
        city_id,
        date_key,
        temp_max_c,
        date_key - (ROW_NUMBER() OVER (PARTITION BY city_id ORDER BY date_key))::int AS island
    FROM fact_weather_daily
    WHERE temp_max_c >= 30
),
heatwaves AS (
    SELECT
        city_id,
        MIN(date_key)   AS start_date,
        MAX(date_key)   AS end_date,
        COUNT(*)        AS length_days,
        MAX(temp_max_c) AS peak_temp_c
    FROM hot_days
    GROUP BY city_id, island
    HAVING COUNT(*) >= 3
),
ranked AS (
    SELECT
        h.*,
        EXTRACT(YEAR FROM h.start_date)::int AS year,
        RANK() OVER (PARTITION BY EXTRACT(YEAR FROM h.start_date)
                     ORDER BY h.length_days DESC) AS rank_in_year
    FROM heatwaves h
),
winners AS (
    SELECT * FROM ranked WHERE rank_in_year = 1
),
city_years AS (
    SELECT city_id, COUNT(DISTINCT year) AS years_as_longest
    FROM winners
    GROUP BY city_id
)
SELECT
    w.year,
    c.city_name,
    w.start_date,
    w.end_date,
    w.length_days,
    w.peak_temp_c,
    y.years_as_longest
FROM winners w
JOIN dim_city c USING (city_id)
JOIN city_years y USING (city_id)
ORDER BY w.year, c.city_name, w.start_date;

-- TASK 9: Warming trend per city: REGR_SLOPE of the annual mean temperature, per decade
-- x is year_fraction = year + 0.5 (the middle of the year), y is the annual mean of the
-- daily mean temperature. The slope is in degrees C per year; times 10 it is per decade.
-- r_squared shows how much of the year-to-year change a straight line explains.
--
-- Why 11 years is too short for a climate claim (two sentences):
-- Eleven annual values cannot separate a long-term trend from natural year-to-year
-- variability, so one hot year such as 2018 or 2019 at either end can change the slope a lot.
-- Climate trends are normally judged over 30 years or more, so this slope describes
-- 2015 to 2025 only and must not be read as a climate trend.
WITH annual AS (
    SELECT
        c.city_name,
        d.year,
        AVG(w.temp_mean_c) AS annual_mean_c
    FROM fact_weather_daily w
    JOIN dim_city c USING (city_id)
    JOIN dim_date d USING (date_key)
    GROUP BY c.city_name, d.year
),
trend AS (
    SELECT
        city_name,
        COUNT(*)                                        AS years,
        REGR_SLOPE(annual_mean_c, year + 0.5)           AS slope_per_year,
        REGR_R2(annual_mean_c, year + 0.5)              AS r_squared
    FROM annual
    GROUP BY city_name
)
SELECT
    RANK() OVER (ORDER BY slope_per_year DESC)          AS rank,
    city_name,
    years,
    ROUND(slope_per_year::numeric, 4)                   AS slope_c_per_year,
    ROUND((slope_per_year * 10)::numeric, 2)            AS trend_c_per_decade,
    ROUND(r_squared::numeric, 3)                        AS r_squared
FROM trend
ORDER BY rank, city_name;

-- TASK 10: Days with a daily PM2.5 mean above 15 ug/m3 (WHO guideline), per city and year
-- days_with_data counts the days that have a daily mean (at least 18 of 24 hours), so the
-- share of days above the guideline can be read next to the count.
SELECT
    c.city_name,
    d.year,
    COUNT(*) FILTER (WHERE a.pm25_mean > 15) AS days_above_15,
    COUNT(a.pm25_mean)                       AS days_with_data
FROM fact_air_daily a
JOIN dim_city c USING (city_id)
JOIN dim_date d USING (date_key)
GROUP BY c.city_name, d.year
ORDER BY c.city_name, d.year;

-- TASK 11: Rolling 8-hour ozone mean per city, then the daily maximum (this builds o3_max8h)
-- The window is the current hour and the 7 hours before it (ROWS BETWEEN 7 PRECEDING AND
-- CURRENT ROW). A window counts only when at least 6 of its 8 hours have a value, and it is
-- assigned to the UTC day in which it ends. sql/04_build_fact_air_daily.sql uses the same
-- window to fill fact_air_daily.o3_max8h; this query is the readable version of it.
WITH rolling AS (
    SELECT
        city_id,
        ts_utc,
        CASE WHEN COUNT(o3_ugm3) OVER w >= 6 THEN AVG(o3_ugm3) OVER w END AS o3_8h_mean
    FROM fact_air_hourly
    WINDOW w AS (PARTITION BY city_id ORDER BY ts_utc
                 ROWS BETWEEN 7 PRECEDING AND CURRENT ROW)
)
SELECT
    c.city_name,
    (r.ts_utc AT TIME ZONE 'UTC')::date AS date_key,
    ROUND(MAX(r.o3_8h_mean), 2)         AS o3_max8h
FROM rolling r
JOIN dim_city c USING (city_id)
GROUP BY c.city_name, (r.ts_utc AT TIME ZONE 'UTC')::date
ORDER BY c.city_name, date_key;

-- TASK 12: Wind and rain against PM10, per city
-- corr_wind_pm10 is the correlation between the daily maximum wind and the daily mean PM10
-- (-1 to +1; a negative value means windier days are cleaner). A rain day has more than 1 mm
-- of precipitation; a dry day has 1 mm or less, so every day with data is in one group.
-- Days without a PM10 mean (fewer than 18 hours) are left out.
SELECT
    c.city_name,
    COUNT(*)                                                AS days_used,
    ROUND(CORR(w.wind_max_kmh, a.pm10_mean)::numeric, 3)    AS corr_wind_pm10,
    ROUND(AVG(a.pm10_mean) FILTER (WHERE w.precipitation_mm > 1), 2)  AS avg_pm10_rain_days,
    ROUND(AVG(a.pm10_mean) FILTER (WHERE w.precipitation_mm <= 1), 2) AS avg_pm10_dry_days,
    ROUND(AVG(a.pm10_mean) FILTER (WHERE w.precipitation_mm > 1)
        - AVG(a.pm10_mean) FILTER (WHERE w.precipitation_mm <= 1), 2) AS rain_minus_dry
FROM fact_weather_daily w
JOIN fact_air_daily a USING (city_id, date_key)
JOIN dim_city c USING (city_id)
WHERE a.pm10_mean IS NOT NULL
  AND w.wind_max_kmh IS NOT NULL
  AND w.precipitation_mm IS NOT NULL
GROUP BY c.city_name
ORDER BY corr_wind_pm10, c.city_name;

-- TASK 13: Do hot days have more ozone? Average o3_max8h on days with a maximum of at least
-- 30 degrees C against days with a maximum below 25, per city
-- Days from 25 up to (but not including) 30 belong to neither group. Days without an
-- o3_max8h value are not counted.
SELECT
    c.city_name,
    COUNT(a.o3_max8h) FILTER (WHERE w.temp_max_c >= 30)              AS hot_days_used,
    ROUND(AVG(a.o3_max8h) FILTER (WHERE w.temp_max_c >= 30), 2)      AS avg_o3_hot_days,
    COUNT(a.o3_max8h) FILTER (WHERE w.temp_max_c < 25)               AS cool_days_used,
    ROUND(AVG(a.o3_max8h) FILTER (WHERE w.temp_max_c < 25), 2)       AS avg_o3_cool_days,
    ROUND(AVG(a.o3_max8h) FILTER (WHERE w.temp_max_c >= 30)
        - AVG(a.o3_max8h) FILTER (WHERE w.temp_max_c < 25), 2)       AS hot_minus_cool
FROM fact_weather_daily w
JOIN fact_air_daily a USING (city_id, date_key)
JOIN dim_city c USING (city_id)
GROUP BY c.city_name
ORDER BY hot_minus_cool DESC NULLS LAST, c.city_name;

-- TASK 14: Rank the cities by combined burden: z-scores of hot days and PM2.5, averaged
-- Per city: hot_days = days with a maximum of at least 30 degrees C over the whole period,
-- avg_pm25 = mean of the daily PM2.5 means. Each measure is turned into a z-score across the
-- 16 cities, (value - mean of all cities) / standard deviation of all cities (population form),
-- so both are on the same scale. combined_burden is the average of the two z-scores: above 0
-- means a heavier burden than the average city. Rank 1 = heaviest burden.
WITH per_city AS (
    SELECT
        c.city_name,
        COUNT(*) FILTER (WHERE w.temp_max_c >= 30) AS hot_days,
        AVG(a.pm25_mean)                           AS avg_pm25
    FROM fact_weather_daily w
    JOIN dim_city c USING (city_id)
    LEFT JOIN fact_air_daily a USING (city_id, date_key)
    GROUP BY c.city_name
),
scored AS (
    SELECT
        city_name,
        hot_days,
        avg_pm25,
        (hot_days - AVG(hot_days) OVER ()) / NULLIF(STDDEV_POP(hot_days) OVER (), 0) AS z_hot_days,
        (avg_pm25 - AVG(avg_pm25) OVER ()) / NULLIF(STDDEV_POP(avg_pm25) OVER (), 0) AS z_pm25
    FROM per_city
)
SELECT
    RANK() OVER (ORDER BY (z_hot_days + z_pm25) / 2 DESC) AS rank,
    city_name,
    hot_days,
    ROUND(avg_pm25, 2)                    AS avg_pm25,
    ROUND(z_hot_days, 3)                  AS z_hot_days,
    ROUND(z_pm25, 3)                      AS z_pm25,
    ROUND((z_hot_days + z_pm25) / 2, 3)   AS combined_burden
FROM scored
ORDER BY rank, city_name;

-- TASK 15: Air quality data completeness: percentage of hours present per city and month
-- expected_hours is the number of days of the month in dim_date times 24. An hour is present
-- when it has a value for at least one pollutant. A city-month with no rows at all shows
-- 0 present hours and 0.00 percent.
WITH months AS (
    SELECT year, month, COUNT(*) * 24 AS expected_hours
    FROM dim_date
    GROUP BY year, month
),
present AS (
    SELECT
        city_id,
        EXTRACT(YEAR FROM ts_utc AT TIME ZONE 'UTC')::int  AS year,
        EXTRACT(MONTH FROM ts_utc AT TIME ZONE 'UTC')::int AS month,
        COUNT(*) FILTER (WHERE pm10_ugm3 IS NOT NULL OR pm25_ugm3 IS NOT NULL
                            OR no2_ugm3 IS NOT NULL OR o3_ugm3 IS NOT NULL) AS hours_present
    FROM fact_air_hourly
    GROUP BY city_id, 2, 3
)
SELECT
    c.city_name,
    m.year,
    m.month,
    COALESCE(p.hours_present, 0)  AS hours_present,
    m.expected_hours,
    ROUND(100.0 * COALESCE(p.hours_present, 0) / m.expected_hours, 2) AS pct_present
FROM months m
CROSS JOIN dim_city c
LEFT JOIN present p ON p.city_id = c.city_id AND p.year = m.year AND p.month = m.month
ORDER BY c.city_name, m.year, m.month;

-- TASK 16: EXPLAIN ANALYZE on query 11, then an index / materialized view, and both timings
-- This task needs several statements and a timing comparison, so it has its own runner:
--     python -m src.analysis.task16
-- It runs EXPLAIN (ANALYZE, BUFFERS) on task 11 before and after creating the materialized
-- view mv_o3_max8h (sql/05_task16_mv_o3_max8h.sql, with a unique index on city and date),
-- for two queries: the full task 11 result, and one city for one year. Results are saved in
-- docs/query_results/task_16_timings.csv and the plans in docs/query_results/task_16_*.txt.
