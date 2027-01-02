"""Request planning: list every API request, and count them, before any is sent."""
from collections import Counter
from datetime import date, timedelta
from typing import NamedTuple

from src.config import CITIES, END_YEAR, PAUSE_SECONDS, START_YEAR

SOURCES = ("weather", "air")
INCREMENTAL_DAYS = 10


class PlannedRequest(NamedTuple):
    """One API request: a city, a source and a period."""

    city: str
    source: str
    period: str
    start_date: str
    end_date: str


def plan_requests(mode="full", today=None):
    """Return the list of all requests for the chosen mode.

    full:        one request per city, source and calendar year (START_YEAR to END_YEAR).
    incremental: one request per city and source for the last INCREMENTAL_DAYS days,
                 because recent values get revised.
    """
    plan = []
    if mode == "full":
        for city in CITIES:
            for source in SOURCES:
                for year in range(START_YEAR, END_YEAR + 1):
                    plan.append(PlannedRequest(
                        city.name, source, str(year),
                        f"{year}-01-01", f"{year}-12-31"))
    elif mode == "incremental":
        end = (today or date.today()) - timedelta(days=1)
        start = end - timedelta(days=INCREMENTAL_DAYS - 1)
        for city in CITIES:
            for source in SOURCES:
                plan.append(PlannedRequest(
                    city.name, source, f"{start}_{end}",
                    start.isoformat(), end.isoformat()))
    else:
        raise ValueError(f"Unknown mode: {mode!r}")
    return plan


def print_plan(plan):
    """Print the plan summary: total, split by source, first and last requests."""
    print(f"Planned requests: {len(plan)}")
    for source, count in sorted(Counter(r.source for r in plan).items()):
        print(f"  {source}: {count}")
    print(f"Minimum time from the {PAUSE_SECONDS} s pause alone: "
          f"{len(plan) * PAUSE_SECONDS / 60:.1f} minutes")
    for label, rows in (("First 3", plan[:3]), ("Last 3", plan[-3:])):
        print(f"{label}:")
        for r in rows:
            print(f"  {r.city:<12}{r.source:<9}{r.start_date} to {r.end_date}")


if __name__ == "__main__":
    print_plan(plan_requests())
