"""Run the SQL analysis tasks, print a preview and save each full result as a CSV file.

Usage:
    python -m src.analysis.run_queries              (all tasks)
    python -m src.analysis.run_queries --task 7     (one task)
"""
import argparse

import pandas as pd
from sqlalchemy import text

from src.analysis.queries import load_queries
from src.config import ROOT
from src.load.db import get_engine

RESULT_DIR = ROOT / "docs" / "query_results"
PREVIEW_ROWS = 12


def run_task(engine, number, title, sql):
    """Run one task, save its CSV and return the DataFrame."""
    with engine.connect() as conn:
        frame = pd.read_sql(text(sql), conn)
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    frame.to_csv(RESULT_DIR / f"task_{number:02d}.csv", index=False)
    print(f"\n=== Task {number}: {title}")
    print(f"{len(frame)} rows, saved to docs/query_results/task_{number:02d}.csv")
    print(frame.head(PREVIEW_ROWS).to_string(index=False))
    return frame


def main():
    """Command line entry point: run all SQL tasks, or only the one given by --task."""
    parser = argparse.ArgumentParser(description="Run the SQL analysis tasks.")
    parser.add_argument("--task", type=int, help="Only this task number")
    args = parser.parse_args()
    tasks = load_queries()
    engine = get_engine()
    for number in sorted(tasks):
        if args.task in (None, number):
            title, sql = tasks[number]
            if not any(line.strip() and not line.strip().startswith("--")
                       for line in sql.splitlines()):
                print(f"\n=== Task {number}: {title}\nNo single query: see the comments "
                      f"in sql/03_analysis_queries.sql for the command to run.")
                continue
            run_task(engine, number, title, sql)


if __name__ == "__main__":
    main()
