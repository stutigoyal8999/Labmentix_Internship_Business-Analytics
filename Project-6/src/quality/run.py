"""Run the data-quality rules from the command line.

    python -m src.quality.run --stage core
    python -m src.quality.run --stage marts

Exit code 1 when an ERROR rule fails.
"""
import argparse
import logging
import sys

from src.load.schema import get_engine
from src.quality.runner import DataQualityError, run_quality_checks


def main():
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["core", "marts"], default="core")
    args = parser.parse_args()
    try:
        results = run_quality_checks(get_engine(), args.stage, enforce=False)
    except Exception as error:
        print("Quality checks could not run:", error)
        return 2
    print(f"{'rule':44} {'severity':8} {'result':6} {'failed':>7} {'of':>7}")
    for r in results:
        print(f"{r.rule.name:44} {r.rule.severity:8} {'PASS' if r.passed else 'FAIL':6} "
              f"{r.failed_rows:>7} {r.total_rows:>7}")
    try:
        from src.quality.runner import enforce_gate
        enforce_gate(results)
    except DataQualityError as error:
        print("GATE CLOSED:", error)
        return 1
    print("GATE OPEN: no ERROR rule failed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
