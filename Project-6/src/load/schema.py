"""Create (or reset) the database schema by running the SQL files in sql/."""
import argparse
import logging
import os
from pathlib import Path

from dotenv import find_dotenv, load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError

SQL_DIR = Path("sql")
SQL_FILES = ["schema.sql", "indexes.sql"]
# Drop order: children before parents.
ALL_TABLES = [
    "dq_results", "etl_run_log", "sim_results", "elo_rating",
    "table_validation", "fact_goal", "fact_match",
    "dim_venue", "dim_team", "dim_league",
]

log = logging.getLogger("schema")


def get_engine():
    """Build a SQLAlchemy engine from DATABASE_URL in .env."""
    load_dotenv(find_dotenv(usecwd=True))
    return create_engine(os.environ["DATABASE_URL"])


def create_schema(engine, reset=False):
    """Run every SQL file in one transaction; optionally drop all tables first."""
    try:
        with engine.begin() as conn:
            if reset:
                for table in ALL_TABLES:
                    conn.exec_driver_sql(f"DROP TABLE IF EXISTS {table} CASCADE")
                log.warning("Dropped all project tables")
            for name in SQL_FILES:
                conn.exec_driver_sql((SQL_DIR / name).read_text(encoding="utf-8"))
                log.info("Applied %s", name)
    except SQLAlchemyError as error:
        log.error("Schema creation failed: %s", error)
        raise


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="drop all tables first")
    args = parser.parse_args()
    create_schema(get_engine(), reset=args.reset)