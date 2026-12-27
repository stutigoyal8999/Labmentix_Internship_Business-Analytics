"""Rebuild the database from data/raw/ without calling the API (full mode)."""
import logging
from pathlib import Path

import pandas as pd

from src.extract.fetch_raw import LEAGUES, RAW_DIR, SEASONS
from src.load.run_log import logged_step
from src.load.schema import get_engine
from src.load.upsert import replace_goals, upsert
from src.transform.parse import parse_raw_dir

log = logging.getLogger("load")
QUARANTINE_DIR = Path("data/quarantine")

# Parents before children, because of the foreign keys.
LOAD_PLAN = [
    ("dim_league", ["league_shortcut"]),
    ("dim_team", ["team_id"]),
    ("dim_venue", ["venue_id"]),
    ("fact_match", ["match_id"]),
]


def only_changed(frames, since):
    """Keep only the matches (and their goals) updated after `since`; the dimension tables stay complete.

    A match without a last-update time is always kept, because it cannot be proven unchanged.
    """
    matches = frames["fact_match"]
    updated = pd.to_datetime(matches["last_update_utc"], utc=True)
    changed = matches[updated.isna() | (updated > since)]
    goals = frames["fact_goal"]
    return {**frames, "fact_match": changed, "fact_goal": goals[goals["match_id"].isin(changed["match_id"])]}


def load_all(engine, raw_dir=RAW_DIR, since=None):
    """Parse every raw file and load all dimension and fact tables (idempotent).

    since=None loads everything (full mode). With a timestamp only matches updated after it are loaded
    (incremental mode). Returns the number of matches loaded.
    """
    with logged_step(engine, "transform_raw") as stats:
        frames = parse_raw_dir(raw_dir, LEAGUES, SEASONS)
        if since is not None:
            frames = only_changed(frames, since)
        loadable = [df for name, df in frames.items() if name != "rejected_goals"]
        stats["rows_extracted"] = int(sum(len(df) for df in loadable))
        stats["rows_loaded"] = stats["rows_extracted"]
        rejected = frames["rejected_goals"]
        if not rejected.empty:
            QUARANTINE_DIR.mkdir(parents=True, exist_ok=True)
            rejected.to_csv(QUARANTINE_DIR / "rejected_goals.csv", index=False)
            log.warning("%d goals had no running score and were quarantined in %s",
                        len(rejected), QUARANTINE_DIR / "rejected_goals.csv")
    for table, keys in LOAD_PLAN:
        with logged_step(engine, f"load_{table}") as stats:
            df = frames[table]
            stats["rows_extracted"] = len(df)
            with engine.begin() as conn:
                stats["rows_loaded"] = upsert(conn, df, table, keys)
            newest = df["last_update_utc"].dropna() if table == "fact_match" else []
            if len(newest):
                stats["watermark"] = str(newest.max())
    with logged_step(engine, "load_fact_goal") as stats:
        goals = frames["fact_goal"]
        stats["rows_extracted"] = len(goals)
        if len(frames["fact_match"]):
            with engine.begin() as conn:
                stats["rows_loaded"] = replace_goals(conn, goals, frames["fact_match"]["match_id"])
        else:
            stats["rows_loaded"] = 0
    return len(frames["fact_match"])


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_all(get_engine())
    