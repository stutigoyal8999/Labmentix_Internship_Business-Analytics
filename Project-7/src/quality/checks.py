"""Run the data quality rules, store every result in dq_results and apply the ERROR gate.

Usage:
    python -m src.quality.checks
"""
import argparse
import logging
import sys

from sqlalchemy import text

from src.load.db import get_engine
from src.load.run_log import logged_step
from src.quality.rules import RULES

log = logging.getLogger("quality")


class DataQualityError(Exception):
    """Raised when at least one ERROR rule fails. The mart load must not run."""


def run_rules(engine, run_id, rules=RULES):
    """Run every rule, write one dq_results row per rule, return the list of results."""
    results = []
    with engine.begin() as conn:
        for rule in rules:
            failed = int(conn.execute(text(rule.sql)).scalar_one() or 0)
            conn.execute(
                text("INSERT INTO dq_results (run_id, rule_name, table_name, severity,"
                     " passed, failed_rows) VALUES (:run_id, :name, :table, :severity,"
                     " :passed, :failed)"),
                {"run_id": run_id, "name": rule.name, "table": rule.table,
                 "severity": rule.severity, "passed": failed == 0, "failed": failed})
            results.append((rule, failed))
    return results


def run_quality_checks(engine, stage=None, rules=RULES):
    """Logged step 'data_quality_checks' (plus '_<stage>' when a stage is chosen).

    stage 'staging' runs the rules on the loaded facts, stage 'mart' the rules on the
    derived fact_air_daily, None runs all of them. Raises DataQualityError if an
    ERROR rule fails.

    The results are saved first, so they stay in dq_results even when the gate stops
    the pipeline. The step is then logged as FAILED with the names of the failed rules.
    """
    if stage is not None:
        rules = [rule for rule in rules if rule.stage == stage]
    step_name = "data_quality_checks" + (f"_{stage}" if stage else "")
    with logged_step(engine, step_name) as step:
        results = run_rules(engine, step.run_id, rules)
        step.rows_extracted = len(results)
        step.rows_loaded = sum(1 for _, failed in results if failed == 0)
        blocking = [rule.name for rule, failed in results
                    if failed and rule.severity == "ERROR"]
        if blocking:
            raise DataQualityError("ERROR rules failed: " + ", ".join(blocking))
    return results


def print_results(results):
    """Print one line per rule."""
    print(f"{'rule':45s} {'table':20s} {'sev':5s} {'result':6s} failed_rows")
    for rule, failed in results:
        print(f"{rule.name:45s} {rule.table:20s} {rule.severity:5s} "
              f"{'PASS' if failed == 0 else 'FAIL':6s} {failed}")
    passed = sum(1 for _, failed in results if failed == 0)
    print(f"\n{passed} of {len(results)} rules passed")


def main():
    """Command line entry point: run all rules and print the results."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Run the data quality rules.")
    parser.add_argument("--stage", choices=["staging", "mart"], help="Only this stage")
    args = parser.parse_args()
    engine = get_engine()
    try:
        results = run_quality_checks(engine, args.stage)
    except DataQualityError as error:
        print(f"\nQUALITY GATE STOPPED THE PIPELINE: {error}")
        with engine.connect() as conn:
            rows = conn.execute(text(
                "SELECT rule_name, table_name, severity, passed, failed_rows FROM dq_results"
                " WHERE run_id = (SELECT max(run_id) FROM dq_results) ORDER BY check_id")).all()
        for r in rows:
            print(f"{r.rule_name:45s} {r.table_name:20s} {r.severity:5s} "
                  f"{'PASS' if r.passed else 'FAIL':6s} {r.failed_rows}")
        sys.exit(1)
    print_results(results)


if __name__ == "__main__":
    main()
