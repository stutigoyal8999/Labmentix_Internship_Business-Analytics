"""Create the database schema from sql/01_schema.sql and sql/02_indexes.sql.

Usage:
    python -m src.load.schema             create tables and indexes (safe to repeat)
    python -m src.load.schema --rebuild   drop the data tables first, then create them
"""
import argparse
import logging

from sqlalchemy import text

from src.config import ROOT
from src.load.db import get_engine

log = logging.getLogger("schema")

SQL_DIR = ROOT / "sql"
SQL_FILES = ["01_schema.sql", "02_indexes.sql"]

# Data tables in drop order (children before parents). The run log and the
# data-quality results are kept on a rebuild, so the history of runs survives.
DATA_TABLES = ["fact_air_daily", "fact_air_hourly", "fact_weather_daily",
               "dim_date", "dim_city"]


def run_sql_file(engine, path):
    """Run one SQL file in a single transaction."""
    with engine.begin() as connection:
        connection.exec_driver_sql(path.read_text(encoding="utf-8"))


def create_schema(engine, rebuild=False):
    """Create all tables and indexes. With rebuild=True the data tables are dropped first."""
    if rebuild:
        with engine.begin() as connection:
            for table in DATA_TABLES:
                connection.exec_driver_sql(f"DROP TABLE IF EXISTS {table} CASCADE")
        log.info("Dropped data tables: %s", ", ".join(DATA_TABLES))
    for name in SQL_FILES:
        run_sql_file(engine, SQL_DIR / name)
        log.info("Ran %s", name)


def describe_schema(engine):
    """Return (table names, index names) that exist in the public schema."""
    with engine.connect() as connection:
        tables = connection.execute(text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' "
            "ORDER BY table_name")).scalars().all()
        indexes = connection.execute(text(
            "SELECT indexname FROM pg_indexes WHERE schemaname = 'public' "
            "ORDER BY indexname")).scalars().all()
    return tables, indexes


def main():
    """Command line entry point."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Create the database schema.")
    parser.add_argument("--rebuild", action="store_true",
                        help="Drop the data tables first (the run log is kept)")
    args = parser.parse_args()
    engine = get_engine()
    create_schema(engine, rebuild=args.rebuild)
    tables, indexes = describe_schema(engine)
    print(f"\nTables ({len(tables)}):")
    for name in tables:
        print(f"  {name}")
    print(f"Indexes ({len(indexes)}): primary keys, unique keys and the extra indexes")


if __name__ == "__main__":
    main()
