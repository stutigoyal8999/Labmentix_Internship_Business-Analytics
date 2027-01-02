"""Task 16: EXPLAIN ANALYZE on query 11 before and after a materialized view.

Usage:
    python -m src.analysis.task16

Two queries are timed, each three times (the middle value is reported, so one slow run
does not decide the result):
  full      the whole task 11 result (every city and day)
  one year  one city (Berlin) and one year (2024), read from the task 11 result

'Before' runs them on the raw hourly table. 'After' runs the same queries on the
materialized view mv_o3_max8h with its unique index. The plans are saved as text files.
"""
import re

import pandas as pd
from sqlalchemy import text

from src.analysis.queries import load_queries
from src.config import ROOT
from src.load.db import get_engine

RESULT_DIR = ROOT / "docs" / "query_results"
MV_FILE = ROOT / "sql" / "05_task16_mv_o3_max8h.sql"
RUNS = 3
CITY, YEAR = "Berlin", 2024
FILTER = f"city_name = '{CITY}' AND date_key >= '{YEAR}-01-01' AND date_key < '{YEAR + 1}-01-01'"


def explain(conn, sql):
    """Run EXPLAIN (ANALYZE, BUFFERS) and return (execution time in ms, plan text)."""
    lines = conn.execute(text("EXPLAIN (ANALYZE, BUFFERS) " + sql)).scalars().all()
    plan = "\n".join(lines)
    milliseconds = float(re.search(r"Execution Time: ([\d.]+) ms", plan).group(1))
    return milliseconds, plan


def timed(engine, label, stage, sql):
    """Time a query RUNS times. Returns (median ms, plan of the median run)."""
    results = []
    with engine.connect() as conn:
        for _ in range(RUNS):
            results.append(explain(conn, sql))
    results.sort(key=lambda item: item[0])
    median_ms, plan = results[len(results) // 2]
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    name = f"task_16_{stage}_{label.replace(' ', '_')}.txt"
    (RESULT_DIR / name).write_text(plan, encoding="utf-8")
    print(f"  {stage:<7}{label:<10}{median_ms:>10.1f} ms   (runs: "
          f"{', '.join(f'{ms:.1f}' for ms, _ in sorted(results))})")
    return median_ms


def main():
    """Time task 11 before and after the materialized view and save the plans."""
    engine = get_engine()
    query_11 = load_queries()[11][1].strip().rstrip(";")
    with engine.begin() as conn:
        conn.execute(text("DROP MATERIALIZED VIEW IF EXISTS mv_o3_max8h"))
    before_queries = {"full": query_11,
                      "one year": f"SELECT * FROM ({query_11}) q WHERE {FILTER}"}
    print("BEFORE: task 11 on fact_air_hourly (window over all hourly rows)")
    before = {label: timed(engine, label, "before", sql)
              for label, sql in before_queries.items()}

    with engine.begin() as conn:
        conn.exec_driver_sql(MV_FILE.read_text(encoding="utf-8"))
        conn.execute(text("ANALYZE mv_o3_max8h"))
    after_queries = {
        "full": "SELECT city_name, date_key, o3_max8h FROM mv_o3_max8h "
                "ORDER BY city_name, date_key",
        "one year": f"SELECT * FROM mv_o3_max8h WHERE {FILTER}"}
    print("\nAFTER: the same queries on the materialized view with its unique index")
    after = {label: timed(engine, label, "after", sql)
             for label, sql in after_queries.items()}

    table = pd.DataFrame({"query": list(before),
                          "before_ms": [round(before[k], 1) for k in before],
                          "after_ms": [round(after[k], 1) for k in before]})
    table["speedup_x"] = (table["before_ms"] / table["after_ms"]).round(1)
    table.to_csv(RESULT_DIR / "task_16_timings.csv", index=False)
    print("\nSummary (median of", RUNS, "runs):")
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
