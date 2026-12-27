"""One command for the whole project.

    python -m src.pipeline                      # incremental mode (default)
    python -m src.pipeline --mode full          # rebuild everything from the raw files
    python -m src.pipeline --mode full --refresh-raw    # also download every raw file again
    python -m src.pipeline --skip-extract       # work offline with the files already in data/raw/

Stages, always in this order (a failed stage stops the run, later stages are not touched):

    schema     create tables, views and indexes if they do not exist
    extract    download raw JSON from OpenLigaDB into data/raw/ (cached, 1 second between calls)
    load       parse the raw files and upsert dimensions, matches and goals
    validate   compare the rebuilt tables with the official tables (table_validation)
    dq_core    core data-quality rules. A failing ERROR rule CLOSES THE GATE: no model table is touched
    elo        fit the Elo model, rate every match, load elo_rating, match_prediction, elo_params
    dq_marts   rules on the model tables
    simulate   10,000 Monte Carlo seasons per league-season and matchday -> sim_results
    dq_marts   rules again, now including sim_results

Modes
    full         every raw file is used and every row is upserted; Elo and simulation are recomputed.
    incremental  only the newest season is downloaded again; only matches updated after the stored
                 watermark (etl_run_log.watermark of the last load_fact_match) are upserted; Elo and
                 simulation are recomputed only when something changed.

Every stage is retried (3 attempts, waiting 2 s and then 4 s). A failed quality gate is never retried,
because running the same check again cannot fix the data.

Exit codes: 0 success, 1 a stage failed, 2 the data-quality gate is closed.
"""
import argparse
import functools
import json
import logging
import sys
import time
from dataclasses import dataclass
from typing import Callable, Optional

import pandas as pd
from sqlalchemy import text

from src.extract.fetch_raw import LEAGUES, RAW_DIR, SEASONS, get_data
from src.load.load_raw import load_all
from src.load.load_validation import load_validation
from src.load.run_log import logged_step
from src.load.schema import create_schema, get_engine
from src.models.run_elo import run as run_elo
from src.models.run_sim import simulate_all
from src.quality.runner import DataQualityError, run_quality_checks

log = logging.getLogger("pipeline")

ENDPOINT_FILES = [("getmatchdata", "{league}_{season}.json"), ("getbltable", "table_{league}_{season}.json")]


# --------------------------------------------------------------------------- errors and retry
class PermanentError(Exception):
    """An error that trying again cannot fix (for example a missing raw file in offline mode)."""


def retry(attempts=3, delay=2.0, backoff=2.0, give_up_on=(PermanentError, DataQualityError), sleep=time.sleep):
    """Decorator: call the function again after a failure, waiting `delay`, then `delay * backoff`, ...

    Errors listed in `give_up_on` are raised at once. After the last attempt the original error is raised.
    """
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            wait = delay
            for attempt in range(1, attempts + 1):
                try:
                    return func(*args, **kwargs)
                except give_up_on:
                    raise
                except Exception as error:
                    if attempt == attempts:
                        raise
                    log.warning("%s failed (attempt %d of %d): %s. Trying again in %.0f s.",
                                func.__name__, attempt, attempts, error, wait)
                    sleep(wait)
                    wait *= backoff
        return wrapper
    return decorator


# --------------------------------------------------------------------------- run context
@dataclass
class Options:
    mode: str = "incremental"
    skip_extract: bool = False
    refresh_raw: bool = False
    force_models: bool = False
    n_sims: int = 10000
    seed: int = 42
    sim_step: int = 1
    retries: int = 3
    retry_delay: float = 2.0


@dataclass
class Context:
    engine: object
    options: Options
    changed_matches: Optional[int] = None      # set by the load stage
    rows_loaded: int = 0


@dataclass
class Stage:
    name: str
    func: Callable
    skip_reason: Callable = lambda ctx: None   # returns a text when the stage should be skipped


@dataclass
class StageResult:
    name: str
    status: str                                # OK, SKIPPED, FAILED, GATE CLOSED, NOT RUN
    seconds: float = 0.0
    detail: str = ""


# --------------------------------------------------------------------------- stage: extract
def expected_files():
    return [(endpoint, name.format(league=league, season=season), league, season)
            for league in LEAGUES for season in SEASONS for endpoint, name in ENDPOINT_FILES]


def files_to_refresh(options):
    """Names of the raw files that must be downloaded again even though they are cached."""
    if options.mode == "incremental":
        latest = max(SEASONS)                         # only the newest season can still change
        return {name for _, name, _, season in expected_files() if season == latest}
    if options.refresh_raw:
        return {name for _, name, _, _ in expected_files()}
    return set()


def stage_extract(ctx):
    options = ctx.options
    files = expected_files()
    if options.skip_extract:
        missing = [name for _, name, _, _ in files if not (RAW_DIR / name).exists()]
        if missing:
            raise PermanentError(f"--skip-extract was given but {len(missing)} raw files are missing, "
                                 f"for example {missing[0]}")
        return f"offline: {len(files)} cached files"
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    refresh = files_to_refresh(options)
    downloaded = cached = stale = 0
    missing = []
    with logged_step(ctx.engine, "extract") as stats:
        for endpoint, name, league, season in files:
            target = RAW_DIR / name
            if target.exists() and name not in refresh:
                cached += 1
                continue
            payload = get_data(f"{endpoint}/{league}/{season}")
            if payload:
                temp = target.with_suffix(".tmp")      # write to a temporary file first: no half-written JSON
                temp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                temp.replace(target)
                downloaded += 1
            elif target.exists():
                stale += 1
                log.warning("%s could not be refreshed, the cached copy is used", name)
            else:
                missing.append(name)
        stats["rows_extracted"] = len(files)
        stats["rows_loaded"] = downloaded
        if missing:
            raise RuntimeError(f"{len(missing)} raw files could not be downloaded, for example {missing[0]}")
    ctx.rows_loaded += downloaded
    return f"{downloaded} downloaded, {cached} cached, {stale} refresh failed (cache used)"


# --------------------------------------------------------------------------- stage: load, validate
def get_watermark(engine):
    """Newest last_update_utc that was loaded successfully, or None when nothing was loaded yet."""
    with engine.connect() as conn:
        value = conn.execute(text(
            "SELECT watermark FROM etl_run_log WHERE pipeline_step = 'load_fact_match' "
            "AND status = 'SUCCESS' AND watermark IS NOT NULL ORDER BY run_id DESC LIMIT 1")).scalar()
    if not value:
        return None
    stamp = pd.Timestamp(value)
    if pd.isna(stamp):
        return None
    return stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")


def stage_load(ctx):
    since = get_watermark(ctx.engine) if ctx.options.mode == "incremental" else None
    ctx.changed_matches = load_all(ctx.engine, RAW_DIR, since=since)
    ctx.rows_loaded += ctx.changed_matches
    if since is None:
        return f"{ctx.changed_matches} matches loaded (everything)"
    return f"{ctx.changed_matches} matches changed since {since:%Y-%m-%d %H:%M}"


def stage_validate(ctx):
    merged = load_validation(ctx.engine, RAW_DIR)
    return f"{len(merged)} team-seasons, {int((merged['points_diff'] != 0).sum())} with points_diff <> 0"


# --------------------------------------------------------------------------- stages: quality, models
def stage_dq_core(ctx):
    results = run_quality_checks(ctx.engine, "core", enforce=True)
    return f"{sum(r.passed for r in results)} of {len(results)} rules passed, gate open"


def stage_dq_marts(ctx):
    results = run_quality_checks(ctx.engine, "marts", enforce=True)
    return f"{sum(r.passed for r in results)} of {len(results)} rules passed"


def models_are_current(ctx):
    """True when nothing changed in incremental mode and the model tables already hold data."""
    options = ctx.options
    if options.force_models or options.mode != "incremental" or ctx.changed_matches != 0:
        return False
    with ctx.engine.connect() as conn:
        n_elo = conn.execute(text("SELECT COUNT(*) FROM elo_rating")).scalar()
        n_sim = conn.execute(text("SELECT COUNT(*) FROM sim_results")).scalar()
    return n_elo > 0 and n_sim > 0


def skip_when_current(ctx):
    return "no new or changed matches" if models_are_current(ctx) else None


def stage_elo(ctx):
    params, metrics = run_elo(ctx.engine, gates=False)
    ctx.rows_loaded += 1
    return (f"K={params['k']:.0f}, home bonus={params['home_bonus']:.1f}, "
            f"test Brier {metrics['brier_test']:.4f} (baseline {metrics['brier_baseline_test']:.4f})")


def stage_simulate(ctx):
    options = ctx.options
    rows = simulate_all(ctx.engine, options.n_sims, options.seed, step=options.sim_step)
    ctx.rows_loaded += rows
    return f"{rows} rows, {options.n_sims} simulations each"


def build_stages():
    return [
        Stage("extract", stage_extract),
        Stage("load", stage_load),
        Stage("validate", stage_validate),
        Stage("dq_core", stage_dq_core),
        Stage("elo", stage_elo, skip_when_current),
        Stage("dq_marts (elo)", stage_dq_marts, skip_when_current),
        Stage("simulate", stage_simulate, skip_when_current),
        Stage("dq_marts (final)", stage_dq_marts),
    ]


# --------------------------------------------------------------------------- runner
def run_pipeline(engine, options, stages=None, sleep=time.sleep):
    """Run all stages. Returns (list of StageResult, the error that stopped the run or None)."""
    stages = build_stages() if stages is None else stages
    retrying = retry(options.retries, options.retry_delay, 2.0, sleep=sleep)
    results = []

    started = time.time()
    try:
        retrying(create_schema)(engine)                  # before the first log row: etl_run_log may not exist yet
        results.append(StageResult("schema", "OK", time.time() - started, "tables, views and indexes in place"))
    except Exception as error:
        results.append(StageResult("schema", "FAILED", time.time() - started, str(error)[:200]))
        results += [StageResult(s.name, "NOT RUN") for s in stages]
        return results, error

    ctx = Context(engine, options)
    failure = None
    try:
        with logged_step(engine, f"pipeline_{options.mode}") as stats:
            for position, stage in enumerate(stages):
                reason = stage.skip_reason(ctx)
                if reason:
                    log.info("Stage %s skipped: %s", stage.name, reason)
                    results.append(StageResult(stage.name, "SKIPPED", 0.0, reason))
                    continue
                log.info("=== Stage %s ===", stage.name)
                started = time.time()
                try:
                    detail = retrying(stage.func)(ctx)
                except Exception as error:
                    status = "GATE CLOSED" if isinstance(error, DataQualityError) else "FAILED"
                    results.append(StageResult(stage.name, status, time.time() - started, str(error)[:200]))
                    results += [StageResult(s.name, "NOT RUN") for s in stages[position + 1:]]
                    raise
                results.append(StageResult(stage.name, "OK", time.time() - started, detail or ""))
            stats["rows_loaded"] = ctx.rows_loaded
    except Exception as error:
        failure = error
    return results, failure


def print_summary(results):
    print(f"\n{'stage':<20}{'status':<13}{'seconds':>8}  detail")
    for r in results:
        print(f"{r.name:<20}{r.status:<13}{r.seconds:>8.1f}  {r.detail}")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Bundesliga pipeline: extract, load, check, model, simulate.")
    parser.add_argument("--mode", choices=["incremental", "full"], default="incremental")
    parser.add_argument("--skip-extract", action="store_true", help="do not call the API, use data/raw/ as it is")
    parser.add_argument("--refresh-raw", action="store_true", help="full mode: download every raw file again")
    parser.add_argument("--force-models", action="store_true", help="incremental mode: refit Elo and simulate anyway")
    parser.add_argument("--n-sims", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--sim-step", type=int, default=1, help="simulate every n-th matchday")
    parser.add_argument("--retries", type=int, default=3)
    return parser.parse_args(argv)


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args(argv)
    options = Options(mode=args.mode, skip_extract=args.skip_extract, refresh_raw=args.refresh_raw,
                      force_models=args.force_models, n_sims=args.n_sims, seed=args.seed,
                      sim_step=args.sim_step, retries=args.retries)
    results, error = run_pipeline(get_engine(), options)
    print_summary(results)
    if error is None:
        print(f"\nPipeline finished ({options.mode} mode).")
        return 0
    if isinstance(error, DataQualityError):
        print(f"\nGATE CLOSED: {error}\nThe model tables were not touched. Fix the data, then run the pipeline again.")
        return 2
    print(f"\nPipeline stopped: {error}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
