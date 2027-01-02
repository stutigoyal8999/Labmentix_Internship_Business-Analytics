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
-- A heatwave belongs to the year in which it starts. If several cities tie for the longest
-- one of a year, all of them are listed. years_as_longest counts in how many years the city
-- holds (or shares) the longest heatwave, so the highest values answer the second question.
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
)
SELECT
    r.year,
    c.city_name,
    r.start_date,
    r.end_date,
    r.length_days,
    r.peak_temp_c,
    COUNT(*) OVER (PARTITION BY c.city_name) AS years_as_longest
FROM ranked r
JOIN dim_city c USING (city_id)
WHERE r.rank_in_year = 1
ORDER BY r.year, c.city_name;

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
