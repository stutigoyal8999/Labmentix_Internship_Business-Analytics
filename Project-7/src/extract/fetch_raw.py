"""Extract step: download Open-Meteo responses and save them unchanged to data/raw/.

Every response is checked before it counts as downloaded: the number of rows must
match the requested period and every requested variable must be present. Valid
files already on disk are skipped, so running the extractor twice makes no API
calls the second time.

Usage:
    python -m src.extract.fetch_raw --source weather
    python -m src.extract.fetch_raw --source air --city Berlin
    python -m src.extract.fetch_raw --mode incremental
"""
import argparse
import csv
import json
import logging
import sys
import time
from datetime import date

import requests

from src.config import (AIR_HOURLY, AIR_URL, ARCHIVE_URL, CITIES, PAUSE_SECONDS,
                        RAW_DIR, ROOT, WEATHER_DAILY)
from src.extract.plan import plan_requests, print_plan

log = logging.getLogger("extract")

LOG_DIR = ROOT / "logs"
REJECTED_DIR = RAW_DIR.parent / "rejected"
MAX_RETRIES = 5

CITY_BY_NAME = {city.name: city for city in CITIES}
VARIABLES = {"weather": WEATHER_DAILY.split(","), "air": AIR_HOURLY.split(",")}
BLOCK = {"weather": "daily", "air": "hourly"}
MANIFEST_FIELDS = ["city", "source", "period", "file", "status", "expected_rows",
                   "received_rows", "total_nulls", "null_counts", "note"]


class ExtractionError(Exception):
    """A request failed after all retries."""


class PermanentError(ExtractionError):
    """A request that must not be retried, for example HTTP 400."""


class RateLimitError(ExtractionError):
    """The API kept answering HTTP 429 after all back-offs."""


def _reason(response):
    """Return the API's error text, or the HTTP status if there is none."""
    try:
        return response.json().get("reason", response.reason)
    except ValueError:
        return response.reason


def get_json(url, params, retries=MAX_RETRIES):
    """GET with retries. Backs off on HTTP 429 and never retries other 4xx errors."""
    last_error = "unknown error"
    rate_limited = False
    for attempt in range(retries):
        try:
            response = requests.get(url, params=params, timeout=60)
            if response.status_code == 429:
                rate_limited = True
                last_error = "HTTP 429 (rate limit)"
                wait = 10 * 2 ** attempt
                log.warning("HTTP 429, waiting %s s (attempt %s of %s)",
                            wait, attempt + 1, retries)
                time.sleep(wait)
                continue
            rate_limited = False
            if 400 <= response.status_code < 500:
                raise PermanentError(f"HTTP {response.status_code}: {_reason(response)}")
            response.raise_for_status()
            return response.json()
        except PermanentError:
            raise
        except (requests.exceptions.RequestException, ValueError) as error:
            last_error = str(error)
            log.warning("Attempt %s of %s failed: %s", attempt + 1, retries, last_error)
            time.sleep(2 ** attempt)
        finally:
            time.sleep(PAUSE_SECONDS)
    if rate_limited:
        raise RateLimitError(last_error)
    raise ExtractionError(f"gave up after {retries} attempts: {last_error}")


def raw_path(request):
    """Return the raw file path: one file per city, source and period."""
    slug = CITY_BY_NAME[request.city].slug
    return RAW_DIR / f"{request.source}_{slug}_{request.period}.json"


def build_params(request):
    """Return the query parameters for one planned request (always UTC)."""
    city = CITY_BY_NAME[request.city]
    params = {"latitude": city.latitude, "longitude": city.longitude,
              "start_date": request.start_date, "end_date": request.end_date,
              "timezone": "UTC"}
    if request.source == "weather":
        params["daily"] = WEATHER_DAILY
    else:
        params["hourly"] = AIR_HOURLY
    return params


def expected_rows(request):
    """Number of rows the response must contain: days (weather) or hours (air)."""
    days = (date.fromisoformat(request.end_date)
            - date.fromisoformat(request.start_date)).days + 1
    return days if request.source == "weather" else days * 24


def validate_response(request, data):
    """Check a response. Returns (problems, received_rows, null_counts)."""
    block = data.get(BLOCK[request.source]) if isinstance(data, dict) else None
    if not isinstance(block, dict):
        return [f"no '{BLOCK[request.source]}' block in response"], 0, {}
    times = block.get("time", [])
    problems = []
    expected = expected_rows(request)
    if len(times) != expected:
        problems.append(f"expected {expected} rows, got {len(times)}")
    null_counts = {}
    for variable in VARIABLES[request.source]:
        values = block.get(variable)
        if values is None:
            problems.append(f"variable '{variable}' is missing")
            continue
        if len(values) != len(times):
            problems.append(f"variable '{variable}' has {len(values)} values "
                            f"for {len(times)} timestamps")
        null_counts[variable] = sum(value is None for value in values)
    return problems, len(times), null_counts


def _write_json_atomic(path, data):
    """Write JSON through a temporary file so an interrupted run leaves no half file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data), encoding="utf-8")
    temporary.replace(path)


def _result(request, path, status, rows=0, nulls=None, note=""):
    """Build one manifest row."""
    nulls = nulls or {}
    return {"city": request.city, "source": request.source, "period": request.period,
            "file": path.name, "status": status, "expected_rows": expected_rows(request),
            "received_rows": rows, "total_nulls": sum(nulls.values()),
            "null_counts": json.dumps(nulls), "note": note}


def fetch_one(request, force=False):
    """Make sure one valid raw file exists. Returns a manifest row (a dict)."""
    path = raw_path(request)
    if path.exists() and not force:
        try:
            problems, rows, nulls = validate_response(
                request, json.loads(path.read_text(encoding="utf-8")))
        except ValueError:
            problems, rows, nulls = ["existing file is not valid JSON"], 0, {}
        if not problems:
            return _result(request, path, "CACHED", rows, nulls)
        log.warning("Existing file %s is invalid (%s), downloading again",
                    path.name, "; ".join(problems))
    url = ARCHIVE_URL if request.source == "weather" else AIR_URL
    try:
        data = get_json(url, build_params(request))
    except RateLimitError:
        raise
    except ExtractionError as error:
        return _result(request, path, "FAILED", note=str(error))
    problems, rows, nulls = validate_response(request, data)
    if problems:
        _write_json_atomic(REJECTED_DIR / path.name, data)
        return _result(request, path, "REJECTED", rows, nulls,
                       "; ".join(problems) + " (saved in data/raw/rejected)")
    _write_json_atomic(path, data)
    return _result(request, path, "DOWNLOADED", rows, nulls)


def fetch_all(plan, force=False):
    """Run every planned request in order. Returns (results, stopped_by_rate_limit)."""
    results = []
    stopped = False
    try:
        for number, request in enumerate(plan, start=1):
            result = fetch_one(request, force)
            results.append(result)
            log.info("[%s/%s] %-12s %-8s %-10s %s %s", number, len(plan), request.city,
                     request.source, request.period, result["status"], result["note"])
    except RateLimitError as error:
        stopped = True
        log.error("Stopped by the rate limit (%s). Files already saved are kept. "
                  "Run the same command again later to continue.", error)
    return results, stopped


def write_manifest(results, label):
    """Save one row per request, so counts can be reconciled against the database."""
    path = RAW_DIR.parent / f"extract_manifest_{label}.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(results)
    return path


def summarize(results, planned, stopped):
    """Log the totals per status and the row and null totals."""
    by_status = {}
    for result in results:
        by_status[result["status"]] = by_status.get(result["status"], 0) + 1
    log.info("Summary: %s", by_status or "nothing run")
    log.info("Rows received: %s, expected: %s, missing values (NULL): %s",
             sum(r["received_rows"] for r in results),
             sum(r["expected_rows"] for r in results),
             sum(r["total_nulls"] for r in results))
    if stopped:
        log.info("Not attempted because of the rate limit: %s", planned - len(results))


def main(argv=None):
    """Command line entry point. Returns the process exit code."""
    parser = argparse.ArgumentParser(description="Download raw Open-Meteo data.")
    parser.add_argument("--mode", choices=["full", "incremental"], default="full")
    parser.add_argument("--source", choices=["weather", "air", "both"], default="both")
    parser.add_argument("--city", help="Only this city, for example Berlin")
    parser.add_argument("--force", action="store_true", help="Download again even if valid")
    parser.add_argument("--plan-only", action="store_true", help="Print the plan and stop")
    args = parser.parse_args(argv)

    LOG_DIR.mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(sys.stdout),
                  logging.FileHandler(LOG_DIR / "extract.log", encoding="utf-8")])

    plan = plan_requests(args.mode)
    if args.source != "both":
        plan = [r for r in plan if r.source == args.source]
    if args.city:
        plan = [r for r in plan if r.city.lower() == args.city.lower()]
    print_plan(plan)
    if args.plan_only or not plan:
        return 0

    results, stopped = fetch_all(plan, args.force)
    label = f"{args.mode}_{args.source}" + (f"_{args.city}" if args.city else "")
    log.info("Manifest: %s", write_manifest(results, label))
    summarize(results, len(plan), stopped)
    bad = [r for r in results if r["status"] in ("FAILED", "REJECTED")]
    return 1 if (bad or stopped) else 0


if __name__ == "__main__":
    sys.exit(main())
