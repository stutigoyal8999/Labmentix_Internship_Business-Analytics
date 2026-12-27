"""Fit the Elo model, rate every match and load the results into PostgreSQL.

    python -m src.models.run_elo

Order of work (the quality gate protects the model from bad input):
    1. run the core data-quality rules; an ERROR rule that fails stops everything
    2. fit K, home bonus and draw width on the training seasons only (default 2010-2018)
    3. rate all matches, score the test seasons (2019 onwards)
    4. replace elo_rating, match_prediction and elo_params in one transaction
    5. run the 'marts' data-quality rules on what was just loaded

The ratings are always recomputed in full: one corrected result changes every later rating of both teams.
"""
import argparse
import logging
from datetime import datetime, timezone

import pandas as pd
from sqlalchemy import text

from src.load.run_log import logged_step
from src.load.schema import get_engine
from src.load.upsert import upsert
from src.models.elo import MATCH_COLUMNS
from src.models.evaluate import fit_and_score
from src.quality.runner import run_quality_checks

log = logging.getLogger("elo")

MATCH_SQL = f"""
    SELECT {', '.join(MATCH_COLUMNS)}
    FROM fact_match
    WHERE is_finished AND home_goals_ft IS NOT NULL AND away_goals_ft IS NOT NULL
    ORDER BY kickoff_utc, match_id
"""


def load_matches(engine):
    return pd.read_sql(text(MATCH_SQL), engine)


def build_load_tables(rated, params, metrics, run_at):
    """Turn the rated matches into the three tables: elo_rating (2 rows per match), match_prediction, elo_params."""
    home = pd.DataFrame({"team_id": rated["home_team_id"], "match_id": rated["match_id"],
                         "rating_before": rated["rating_home_before"], "rating_after": rated["rating_home_after"],
                         "k_factor": rated["k_eff"]})
    away = pd.DataFrame({"team_id": rated["away_team_id"], "match_id": rated["match_id"],
                         "rating_before": rated["rating_away_before"], "rating_after": rated["rating_away_after"],
                         "k_factor": rated["k_eff"]})
    elo = pd.concat([home, away], ignore_index=True).round({"rating_before": 2, "rating_after": 2, "k_factor": 2})
    # Round two probabilities and make the third the remainder, so the three always add up to exactly 1.
    pred = rated[["match_id", "elo_diff"]].copy().round({"elo_diff": 2})
    pred["p_home"] = rated["p_home"].round(5)
    pred["p_away"] = rated["p_away"].round(5)
    pred["p_draw"] = (1 - pred["p_home"] - pred["p_away"]).round(5)
    pred = pred[["match_id", "elo_diff", "p_home", "p_draw", "p_away"]]
    values = {
        "k": params["k"], "home_bonus": params["home_bonus"], "draw_width": params["draw_width"],
        "start_rating": 1500, "use_goal_mult": int(params["use_goal_mult"]),
        "train_first_season": params["train_first_season"], "train_last_season": params["train_last_season"],
        "brier_train": metrics["brier_train"], "brier_test": metrics["brier_test"],
        "brier_baseline_test": metrics["brier_baseline_test"],
        "brier_test_plain_elo": metrics["brier_test_plain_elo"],
        "favourite_won_share_test": metrics["favourite_won_share_test"],
        "baseline_p_home": metrics["baseline_shares"][0], "baseline_p_draw": metrics["baseline_shares"][1],
        "baseline_p_away": metrics["baseline_shares"][2],
    }
    prm = pd.DataFrame({"param_name": list(values), "param_value": [round(float(v), 6) for v in values.values()],
                        "run_at": run_at})
    return elo, pred, prm


def store(engine, elo, pred, prm):
    """Replace the three tables inside one transaction: either everything is new or nothing changed."""
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM match_prediction"))
        conn.execute(text("DELETE FROM elo_rating"))
        conn.execute(text("DELETE FROM elo_params WHERE param_name NOT LIKE 'goal%'"))   # keep the goal model of run_sim
        upsert(conn, elo, "elo_rating", ["team_id", "match_id"])
        upsert(conn, pred, "match_prediction", ["match_id"])
        upsert(conn, prm, "elo_params", ["param_name"])


def run(engine, train_last_season=2018, test_first_season=2019, gates=True):
    """gates=False lets the pipeline run the quality checks as stages of its own."""
    if gates:
        run_quality_checks(engine, "core", enforce=True)        # ERROR rule failed -> exception -> stop here
    matches = load_matches(engine)
    with logged_step(engine, "fit_elo") as stats:
        stats["rows_extracted"] = len(matches)
        params, rated, ratings, metrics = fit_and_score(matches, train_last_season, test_first_season)
        stats["rows_loaded"] = len(rated)
    log.info("Fitted: K=%.1f home bonus=%.1f draw width=%.1f", params["k"], params["home_bonus"], params["draw_width"])
    run_at = datetime.now(timezone.utc)
    elo, pred, prm = build_load_tables(rated, params, metrics, run_at)
    with logged_step(engine, "load_elo") as stats:
        stats["rows_extracted"] = len(rated)
        store(engine, elo, pred, prm)
        stats["rows_loaded"] = len(elo) + len(pred) + len(prm)
    if gates:
        run_quality_checks(engine, "marts", enforce=True)
    return params, metrics


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--train-last-season", type=int, default=2018)
    parser.add_argument("--test-first-season", type=int, default=2019)
    args = parser.parse_args()
    params, m = run(get_engine(), args.train_last_season, args.test_first_season)
    print(f"\nFitted on {params['train_first_season']}-{params['train_last_season']}:  "
          f"K={params['k']:.1f}  home bonus={params['home_bonus']:.1f}  draw width={params['draw_width']:.1f}")
    print(f"Test seasons from {args.test_first_season}: {m['test_matches']} matches")
    print(f"  Brier Elo (goal multiplier)  {m['brier_test']:.4f}")
    print(f"  Brier Elo (plain)            {m['brier_test_plain_elo']:.4f}")
    print(f"  Brier baseline (shares)      {m['brier_baseline_test']:.4f}")
    print(f"  Elo favourite won            {m['favourite_won_share_test']:.1%}")


if __name__ == "__main__":
    main()
