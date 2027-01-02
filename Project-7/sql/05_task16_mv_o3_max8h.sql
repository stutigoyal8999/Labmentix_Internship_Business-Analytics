-- Task 16: materialized view that stores the result of task 11 (rolling 8-hour ozone mean,
-- then the daily maximum per city). The window query reads all 1.5 million hourly rows every
-- time it runs; the view keeps the 64,288 finished rows, and the unique index makes a lookup
-- of one city and a date range fast. The pipeline refreshes the view after it rebuilds
-- fact_air_daily (see build_fact_air_daily in src/load/load_raw.py).

CREATE MATERIALIZED VIEW mv_o3_max8h AS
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
GROUP BY c.city_name, (r.ts_utc AT TIME ZONE 'UTC')::date;

CREATE UNIQUE INDEX idx_mv_o3_max8h_city_date ON mv_o3_max8h (city_name, date_key);
