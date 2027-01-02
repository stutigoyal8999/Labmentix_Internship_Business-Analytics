-- Rebuild fact_air_daily from fact_air_hourly. The pipeline runs this after every
-- air quality load, in the same transaction as the hourly upsert. It is also brief
-- task 11 (rolling 8-hour ozone mean, then the daily maximum).
--
-- Rules
--   * A daily mean needs at least 18 of the 24 hourly values, otherwise it is NULL.
--   * o3_max8h is the highest 8-hour rolling mean of the day. The window is the
--     current hour and the 7 hours before it (ROWS BETWEEN 7 PRECEDING AND CURRENT
--     ROW), and it counts only when at least 6 of its 8 hours have a value. The
--     window is assigned to the UTC day in which it ends.
--   * hours_present is the number of hours of the day with at least one value.

DELETE FROM fact_air_daily;

INSERT INTO fact_air_daily
    (city_id, date_key, pm10_mean, pm25_mean, no2_mean, o3_max8h, hours_present)
WITH hourly AS (
    SELECT
        city_id,
        (ts_utc AT TIME ZONE 'UTC')::date AS date_key,
        pm10_ugm3, pm25_ugm3, no2_ugm3, o3_ugm3,
        CASE WHEN COUNT(o3_ugm3) OVER w >= 6
             THEN AVG(o3_ugm3) OVER w END AS o3_8h_mean
    FROM fact_air_hourly
    WINDOW w AS (PARTITION BY city_id ORDER BY ts_utc
                 ROWS BETWEEN 7 PRECEDING AND CURRENT ROW)
)
SELECT
    city_id,
    date_key,
    CASE WHEN COUNT(pm10_ugm3) >= 18 THEN ROUND(AVG(pm10_ugm3), 2) END,
    CASE WHEN COUNT(pm25_ugm3) >= 18 THEN ROUND(AVG(pm25_ugm3), 2) END,
    CASE WHEN COUNT(no2_ugm3)  >= 18 THEN ROUND(AVG(no2_ugm3), 2) END,
    ROUND(MAX(o3_8h_mean), 2),
    COUNT(*) FILTER (WHERE pm10_ugm3 IS NOT NULL OR pm25_ugm3 IS NOT NULL
                        OR no2_ugm3 IS NOT NULL OR o3_ugm3 IS NOT NULL)::smallint
FROM hourly
GROUP BY city_id, date_key;
