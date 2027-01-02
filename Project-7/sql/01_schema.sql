-- Climate and Air Quality Germany: star schema (PostgreSQL)
-- Safe to run more than once: every statement uses IF NOT EXISTS.

-- ---------------------------------------------------------------
-- Dimensions
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_city (
    city_id      SMALLINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    city_name    VARCHAR(60)  NOT NULL UNIQUE,
    state_name   VARCHAR(60)  NOT NULL,
    latitude     NUMERIC(8,5) NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude    NUMERIC(8,5) NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    elevation_m  NUMERIC(6,1)
);

CREATE TABLE IF NOT EXISTS dim_date (
    date_key               DATE PRIMARY KEY,
    year                   SMALLINT    NOT NULL,
    month                  SMALLINT    NOT NULL CHECK (month BETWEEN 1 AND 12),
    day_of_year            SMALLINT    NOT NULL CHECK (day_of_year BETWEEN 1 AND 366),
    meteorological_season  VARCHAR(10) NOT NULL
        CHECK (meteorological_season IN ('winter', 'spring', 'summer', 'autumn'))
);

-- ---------------------------------------------------------------
-- Facts
-- ---------------------------------------------------------------
-- Daily weather, one row per city and UTC day (source: archive API).
CREATE TABLE IF NOT EXISTS fact_weather_daily (
    city_id         SMALLINT NOT NULL REFERENCES dim_city (city_id),
    date_key        DATE     NOT NULL REFERENCES dim_date (date_key),
    temp_max_c      NUMERIC(5,2),
    temp_min_c      NUMERIC(5,2),
    temp_mean_c     NUMERIC(5,2),
    precipitation_mm NUMERIC(6,2),
    wind_max_kmh    NUMERIC(5,1),
    sunshine_hours  NUMERIC(5,2),
    PRIMARY KEY (city_id, date_key)
);

-- Hourly air quality, one row per city and UTC hour (source: air quality API).
CREATE TABLE IF NOT EXISTS fact_air_hourly (
    city_id     SMALLINT    NOT NULL REFERENCES dim_city (city_id),
    ts_utc      TIMESTAMPTZ NOT NULL,
    pm10_ugm3   NUMERIC(7,2),
    pm25_ugm3   NUMERIC(7,2),
    no2_ugm3    NUMERIC(7,2),
    o3_ugm3     NUMERIC(7,2),
    PRIMARY KEY (city_id, ts_utc)
);

-- Daily air quality, derived from fact_air_hourly by SQL after every load.
CREATE TABLE IF NOT EXISTS fact_air_daily (
    city_id        SMALLINT NOT NULL REFERENCES dim_city (city_id),
    date_key       DATE     NOT NULL REFERENCES dim_date (date_key),
    pm10_mean      NUMERIC(7,2),
    pm25_mean      NUMERIC(7,2),
    no2_mean       NUMERIC(7,2),
    o3_max8h       NUMERIC(7,2),
    hours_present  SMALLINT NOT NULL CHECK (hours_present BETWEEN 0 AND 24),
    PRIMARY KEY (city_id, date_key)
);

-- ---------------------------------------------------------------
-- Shared tables (pipeline run log and data-quality results)
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS etl_run_log (
    run_id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pipeline_step   VARCHAR(100) NOT NULL,
    started_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    finished_at     TIMESTAMPTZ,
    status          VARCHAR(20)  NOT NULL CHECK (status IN ('RUNNING', 'SUCCESS', 'FAILED')),
    rows_extracted  INT,
    rows_loaded     INT,
    watermark       TEXT,
    error_message   TEXT
);

CREATE TABLE IF NOT EXISTS dq_results (
    check_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id       BIGINT REFERENCES etl_run_log (run_id),
    rule_name    VARCHAR(150) NOT NULL,
    table_name   VARCHAR(100) NOT NULL,
    severity     VARCHAR(10)  NOT NULL CHECK (severity IN ('ERROR', 'WARN')),
    passed       BOOLEAN      NOT NULL,
    failed_rows  INT          NOT NULL DEFAULT 0,
    checked_at   TIMESTAMPTZ  NOT NULL DEFAULT now()
);
