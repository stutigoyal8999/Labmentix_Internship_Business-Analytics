"""Compare tables rebuilt from fact_match with the official getbltable data."""
import json
import logging

import pandas as pd
from sqlalchemy import text

from src.extract.fetch_raw import LEAGUES, RAW_DIR, SEASONS
from src.load.run_log import logged_step
from src.load.schema import get_engine
from src.load.upsert import upsert

log = logging.getLogger("validation")
KEYS = ["league_shortcut", "season_start_year", "team_id"]


def read_official(raw_dir=RAW_DIR, leagues=LEAGUES, seasons=SEASONS):
    """Flatten the official table files (one row per team and season)."""
    rows = []
    for league in leagues:
        for season in seasons:
            path = raw_dir / f"table_{league}_{season}.json"
            if not path.exists():
                log.warning("Missing official table file: %s", path.name)
                continue
            for entry in json.loads(path.read_text(encoding="utf-8")):
                rows.append({
                    "league_shortcut": league, "season_start_year": season,
                    "team_id": entry["teamId"], "official_points": entry["points"],
                    "official_matches": entry["matches"], "official_goals": entry["goals"],
                    "official_goals_against": entry["opponentGoals"],
                })
    return pd.DataFrame(rows)


def read_computed(engine):
    """Read the table rebuilt from fact_match (view v_season_table)."""
    return pd.read_sql(
        "SELECT league_shortcut, season_start_year, team_id, points AS computed_points, "
        "played AS computed_matches, goals_for AS computed_goals, "
        "goals_against AS computed_goals_against FROM v_season_table", engine)


def build_validation(engine, raw_dir=RAW_DIR):
    """Return one row per team-season with official, computed and difference columns."""
    merged = read_official(raw_dir).merge(read_computed(engine), on=KEYS, how="outer")
    numeric = [c for c in merged.columns if c not in KEYS]
    merged[numeric] = merged[numeric].fillna(0).astype(int)
    merged["points_diff"] = merged["computed_points"] - merged["official_points"]
    return merged.sort_values(KEYS).reset_index(drop=True)


EMPTY_TABLE_EXPLANATION = ("The official API table for this league-season is empty (all official points are 0). "
                           "The table rebuilt from the match results is used instead.")


def explain_empty_official_tables(conn):
    """Write the known reason into `explanation` for every difference that comes from an empty official table.

    Only league-seasons whose official points are all 0 are explained. Every other difference stays
    unexplained on purpose, so that the ERROR rule `validation_exceptions_documented` still closes the
    gate. Explanations that already exist (for example written by hand) are never overwritten.
    Returns the number of rows explained."""
    result = conn.execute(text("""
        UPDATE table_validation SET explanation = :reason
        WHERE points_diff <> 0 AND (explanation IS NULL OR explanation = '')
          AND (league_shortcut, season_start_year) IN (
              SELECT league_shortcut, season_start_year FROM table_validation
              GROUP BY league_shortcut, season_start_year HAVING SUM(official_points) = 0)
    """), {"reason": EMPTY_TABLE_EXPLANATION})
    return result.rowcount


def load_validation(engine, raw_dir=RAW_DIR):
    """Upsert table_validation. An existing `explanation` is never overwritten."""
    with logged_step(engine, "load_table_validation") as stats:
        merged = build_validation(engine, raw_dir)
        known = set(pd.read_sql("SELECT team_id FROM dim_team", engine)["team_id"])
        unknown = ~merged["team_id"].isin(known)
        if unknown.any():
            log.warning("%d official rows have a team_id missing from dim_team; skipped", unknown.sum())
        merged = merged[~unknown]
        stats["rows_extracted"] = len(merged)
        columns = KEYS + ["official_points", "computed_points", "points_diff"]
        with engine.begin() as conn:
            stats["rows_loaded"] = upsert(conn, merged[columns], "table_validation", KEYS)
            explained = explain_empty_official_tables(conn)
        if explained:
            log.info("%d differences explained: the official table of that league-season is empty", explained)
    return merged


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    result = load_validation(get_engine())
    print("Team-seasons:", len(result), "| with points_diff <> 0:", int((result["points_diff"] != 0).sum()))