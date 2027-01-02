"""Pipeline: extract -> load -> quality gate -> build fact_air_daily -> mart checks.

Run everything with:
    python -m src.pipeline                                  (full mode)
    python -m src.pipeline --mode incremental               (last 10 days)
    python -m src.pipeline --mode incremental --as-of 2026-01-01
    python -m src.pipeline --skip-extract                   (rebuild from data/raw, no API)

The extract step is a Prefect flow with one task per city and source (32 tasks). At most
2 tasks run at the same time and every task is retried up to 3 times. Every step writes a
row to etl_run_log. If an ERROR data quality rule fails, the pipeline stops before
fact_air_daily is built.
"""
import argparse
import logging
import sys
from collections import Counter
from datetime import date

from prefect import flow, task
from prefect.task_runners import ThreadPoolTaskRunner

from src.extract.fetch_raw import ExtractionError, LOG_DIR, fetch_one
from src.extract.plan import plan_requests, print_plan
from src.load.db import get_engine
from src.load.load_raw import build_fact_air_daily, load_all, table_counts
from src.load.run_log import logged_step
from src.quality.checks import DataQualityError, print_results, run_quality_checks

log = logging.getLogger("pipeline")

MAX_PARALLEL_TASKS = 2
TASK_RETRIES = 3
RETRY_DELAY_SECONDS = 30


def _as_of(text_value):
    """Turn the --as-of text into a date (None means today)."""
    return date.fromisoformat(text_value) if text_value else None


@task(name="extract", retries=TASK_RETRIES, retry_delay_seconds=RETRY_DELAY_SECONDS,
      task_run_name="extract-{source}-{city}")
def extract_city_source(city, source, mode, as_of):
    """Download (or find on disk) every raw file of one city and one source.

    A failed or rejected file raises an error, so Prefect retries the task. Files that
    are already valid on disk are not downloaded again, so a retry only repeats the
    missing requests.
    """
    requests_ = [r for r in plan_requests(mode, today=_as_of(as_of))
                 if r.city == city and r.source == source]
    engine = get_engine()
    with logged_step(engine, f"extract_{source}_{city}") as step:
        results = [fetch_one(request) for request in requests_]
        step.rows_extracted = sum(r["received_rows"] for r in results)
        step.watermark = max(r.end_date for r in requests_)
        bad = [r for r in results if r["status"] in ("FAILED", "REJECTED")]
        if bad:
            raise ExtractionError(
                f"{len(bad)} of {len(results)} requests for {city}/{source} "
                f"failed: {bad[0]['period']}: {bad[0]['note']}")
    return dict(Counter(r["status"] for r in results)), step.rows_extracted


@task(name="load")
def load_task(sources):
    """Parse the raw files and upsert dimensions and facts (no daily build yet)."""
    results, _ = load_all(get_engine(), sources=sources, build_daily=False)
    return results


@task(name="quality-gate")
def quality_task(stage):
    """Run the rules of one stage. An ERROR failure raises and stops the pipeline."""
    return run_quality_checks(get_engine(), stage)


@task(name="build-mart")
def build_task():
    """Rebuild fact_air_daily with SQL in one transaction."""
    return build_fact_air_daily(get_engine())


@flow(name="climate-pipeline",
      task_runner=ThreadPoolTaskRunner(max_workers=MAX_PARALLEL_TASKS))
def climate_pipeline(mode="full", as_of=None, skip_extract=False):
    """The whole pipeline. Raises if extraction fails or an ERROR rule fails."""
    engine = get_engine()
    plan = plan_requests(mode, today=_as_of(as_of))
    print_plan(plan)                      # the plan is shown before any request is sent
    with logged_step(engine, f"pipeline_{mode}") as run:
        if not skip_extract:
            pairs = list(dict.fromkeys((r.city, r.source) for r in plan))
            futures = [extract_city_source.submit(city, source, mode, as_of)
                       for city, source in pairs]
            statuses, failures, rows = Counter(), [], 0
            for (city, source), future in zip(pairs, futures):
                try:
                    counts, received = future.result()
                    statuses.update(counts)
                    rows += received
                except Exception as error:        # failed after all retries
                    failures.append(f"{city}/{source}: {error}")
            log.info("Extract finished: %s", dict(statuses))
            run.rows_extracted = rows
            if failures:
                raise ExtractionError(f"{len(failures)} extract tasks failed: "
                                      + " | ".join(failures[:3]))
        results = load_task(("weather", "air"))
        run.rows_loaded = sum(inserted + updated for inserted, updated, _ in results.values())
        quality_task("staging")               # stops here if an ERROR rule fails
        build_task()
        quality_task("mart")
        run.watermark = f"{mode} run finished"
    return results


def main(argv=None):
    """Command line entry point. Returns the process exit code."""
    parser = argparse.ArgumentParser(description="Run the climate pipeline.")
    parser.add_argument("--mode", choices=["full", "incremental"], default="full")
    parser.add_argument("--as-of", help="Pretend today is this date (YYYY-MM-DD); "
                                        "incremental mode fetches the 10 days before it")
    parser.add_argument("--skip-extract", action="store_true",
                        help="Do not call the API; load what is in data/raw")
    args = parser.parse_args(argv)
    LOG_DIR.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout),
                                  logging.FileHandler(LOG_DIR / "pipeline.log",
                                                      encoding="utf-8")])
    try:
        results = climate_pipeline(args.mode, args.as_of, args.skip_extract)
    except (DataQualityError, ExtractionError) as error:
        print(f"\nPIPELINE STOPPED: {error}")
        return 1
    print(f"\n{'table':<22}{'inserted':>10}{'updated':>10}{'unchanged':>11}")
    for table, (inserted, updated, unchanged) in results.items():
        print(f"{table:<22}{inserted:>10}{updated:>10}{unchanged:>11}")
    print("\nRows in the database:")
    for table, count in table_counts(get_engine()).items():
        print(f"  {table:<22}{count:>10}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
