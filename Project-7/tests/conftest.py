"""Shared fixtures. Database tests run in a temporary schema that is dropped afterwards,
so they never touch the real tables. They are skipped if PostgreSQL is not reachable."""
import os
import uuid

import pytest
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from src.config import ROOT


@pytest.fixture(scope="session")
def test_engine():
    """Engine whose search_path points to a fresh schema that holds the project schema."""
    load_dotenv(ROOT / ".env")
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL is not set")
    schema = f"test_{uuid.uuid4().hex[:8]}"
    admin = create_engine(url)
    try:
        with admin.begin() as conn:
            conn.execute(text(f"CREATE SCHEMA {schema}"))
    except OperationalError:
        pytest.skip("PostgreSQL is not reachable")
    engine = create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
    with engine.begin() as conn:
        conn.exec_driver_sql((ROOT / "sql" / "01_schema.sql").read_text(encoding="utf-8"))
    yield engine
    engine.dispose()
    with admin.begin() as conn:
        conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    admin.dispose()


@pytest.fixture()
def db(test_engine):
    """Empty tables plus one city. Returns (engine, city_id)."""
    with test_engine.begin() as conn:
        conn.execute(text(
            "TRUNCATE fact_air_daily, fact_air_hourly, fact_weather_daily, dim_date, "
            "dim_city, dq_results, etl_run_log RESTART IDENTITY CASCADE"))
        city_id = conn.execute(text(
            "INSERT INTO dim_city (city_name, state_name, latitude, longitude, elevation_m) "
            "VALUES ('Testburg', 'Testland', 50.0, 10.0, 100) RETURNING city_id")).scalar_one()
    return test_engine, city_id
