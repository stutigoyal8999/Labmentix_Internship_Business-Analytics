"""Rebuild the database from data/raw/ without calling the API (full mode)."""
import logging
from pathlib import Path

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


def load_all(engine, raw_dir=RAW_DIR):
    """Parse every raw file and load all dimension and fact tables (idempotent)."""
    with logged_step(engine, "transform_raw") as stats:
        frames = parse_raw_dir(raw_dir, LEAGUES, SEASONS)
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
            if table == "fact_match":
                stats["watermark"] = str(df["last_update_utc"].dropna().max())
    with logged_step(engine, "load_fact_goal") as stats:
        goals = frames["fact_goal"]
        stats["rows_extracted"] = len(goals)
        with engine.begin() as conn:
            stats["rows_loaded"] = replace_goals(conn, goals, frames["fact_match"]["match_id"])


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_all(get_engine())
    