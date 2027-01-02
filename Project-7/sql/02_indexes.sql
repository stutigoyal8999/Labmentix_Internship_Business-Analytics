-- Indexes. The primary keys already index (city_id, date_key) and (city_id, ts_utc).
-- These extra indexes serve queries that filter or group by date across all cities.
-- Safe to run more than once.

CREATE INDEX IF NOT EXISTS idx_weather_date   ON fact_weather_daily (date_key);
CREATE INDEX IF NOT EXISTS idx_air_hourly_ts  ON fact_air_hourly (ts_utc);
CREATE INDEX IF NOT EXISTS idx_air_daily_date ON fact_air_daily (date_key);
CREATE INDEX IF NOT EXISTS idx_dim_date_year  ON dim_date (year, month);
CREATE INDEX IF NOT EXISTS idx_dq_results_run ON dq_results (run_id);
CREATE INDEX IF NOT EXISTS idx_run_log_step   ON etl_run_log (pipeline_step, started_at);

-- The index or materialized view for the EXPLAIN ANALYZE comparison (task 16)
-- is added later in this file, after the "before" timing has been recorded.
