"""Simulate the rest of every season 10,000 times and load the result into sim_results.

    python -m src.models.run_sim                      # every season of bl1 and bl2, every matchday
    python -m src.models.run_sim --seasons 2025       # one season (quick check)
    python -m src.models.run_sim --leagues bl1 --step 5

Order of work:
    1. run the core data-quality rules (a failing ERROR rule stops everything)
    2. read the Elo parameters and ratings written by `python -m src.models.run_elo`
    3. fit the goal model (Poisson) on the training seasons only
    4. simulate every league-season as of matchday 0, 1, 2, ... (frozen ratings of that matchday)
    5. upsert into sim_results (one transaction per league-season, safe to run again)
    6. run the 'marts' data-quality rules
"""
import argparse
import logging
import time
from datetime import datetime, timezone

import pandas as pd
from sqlalchemy import text

from src.load.run_log import logged_step
from src.load.schema import get_engine
from src.load.upsert import upsert
from src.models.simulate import fit_goal_model, ratings_by_matchday, simulate_league_season
from src.quality.runner import run_quality_checks

log = logging.getLogger("simulate")

FIXTURE_SQL = """
    SELECT match_id, league_shortcut, season_start_year, matchday, kickoff_utc, home_team_id, away_team_id,
           home_goals_ft, away_goals_ft, is_finished
    FROM fact_match
"""
ELO_SQL = """
    SELECT er.team_id, er.rating_before, er.rating_after,
           fm.league_shortcut, fm.season_start_year, fm.matchday, fm.kickoff_utc
    FROM elo_rating er JOIN fact_match fm USING (match_id)
"""
TRAINING_SQL = """
    SELECT fm.season_start_year, mp.elo_diff, fm.home_goals_ft, fm.away_goals_ft
    FROM match_prediction mp JOIN fact_match fm USING (match_id)
    WHERE fm.home_goals_ft IS NOT NULL AND fm.away_goals_ft IS NOT NULL
"""
KEY = ["league_shortcut", "season_start_year", "as_of_matchday", "team_id"]


def read_elo_params(engine):
    params = pd.read_sql(text("SELECT param_name, param_value FROM elo_params"), engine)
    values = dict(zip(params["param_name"], params["param_value"].astype(float)))
    needed = {"home_bonus", "train_first_season", "train_last_season"}
    if not needed <= set(values):
        raise RuntimeError("elo_params is empty or incomplete. Run `python -m src.models.run_elo` first.")
    return values


def fit_goal_model_from_db(engine, params):
    """Goals as a function of the Elo difference, using training seasons only and skipping the first (burn-in) season."""
    data = pd.read_sql(text(TRAINING_SQL), engine)
    data = data[(data["season_start_year"] > params["train_first_season"])
                & (data["season_start_year"] <= params["train_last_season"])]
    if data.empty:
        raise RuntimeError("No training matches with predictions found. Run `python -m src.models.run_elo` first.")
    return fit_goal_model(data["elo_diff"].astype(float), data["home_goals_ft"], data["away_goals_ft"])


def store_goal_model(engine, goal_model):
    """Keep the fitted goal model in elo_params (names goal_a_home, ...), so the app can draw scoreline probabilities."""
    rows = pd.DataFrame({"param_name": [f"goal_{name}" for name in goal_model],
                         "param_value": [round(float(v), 6) for v in goal_model.values()],
                         "run_at": datetime.now(timezone.utc)})
    with engine.begin() as conn:
        upsert(conn, rows, "elo_params", ["param_name"])


def simulate_all(engine, n_sims=10000, seed=42, leagues=None, seasons=None, step=1):
    params = read_elo_params(engine)
    goal_model = fit_goal_model_from_db(engine, params)
    store_goal_model(engine, goal_model)
    log.info("Goal model: home log-mean = %.3f + %.3f * d/400, away log-mean = %.3f + %.3f * d/400",
             goal_model["a_home"], goal_model["b_home"], goal_model["a_away"], goal_model["b_away"])
    fixtures = pd.read_sql(text(FIXTURE_SQL), engine)
    elo = pd.read_sql(text(ELO_SQL), engine)
    if elo.empty:
        raise RuntimeError("elo_rating is empty. Run `python -m src.models.run_elo` first.")
    if leagues:
        fixtures, elo = fixtures[fixtures["league_shortcut"].isin(leagues)], elo[elo["league_shortcut"].isin(leagues)]
    if seasons:
        fixtures = fixtures[fixtures["season_start_year"].isin(seasons)]
        elo = elo[elo["season_start_year"].isin(seasons)]
    total = 0
    with logged_step(engine, "simulate") as stats:
        for (league, season), fix in fixtures.groupby(["league_shortcut", "season_start_year"]):
            started = time.time()
            max_md = int(fix["matchday"].max())
            rows = elo[(elo["league_shortcut"] == league) & (elo["season_start_year"] == season)]
            ratings = ratings_by_matchday(rows, max_md)
            table = simulate_league_season(league, int(season), fix, ratings, params["home_bonus"], goal_model,
                                           n_sims, seed, matchdays=range(0, max_md + 1, step))
            table["n_sims"] = n_sims
            table["run_at"] = datetime.now(timezone.utc)
            table = table.round({"expected_points": 1, "p_title": 4, "p_top4": 4, "p_relegation": 4})
            with engine.begin() as conn:
                total += upsert(conn, table, "sim_results", KEY)
            stats["rows_extracted"] = stats["rows_loaded"] = total
            log.info("%s %s simulated (%d rows, %.1f s)", league, season, len(table), time.time() - started)
    return total


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--n-sims", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--leagues", nargs="*", default=None, help="for example: bl1")
    parser.add_argument("--seasons", nargs="*", type=int, default=None, help="for example: 2024 2025")
    parser.add_argument("--step", type=int, default=1, help="simulate every n-th matchday (default every matchday)")
    args = parser.parse_args()
    engine = get_engine()
    run_quality_checks(engine, "core", enforce=True)
    started = time.time()
    rows = simulate_all(engine, args.n_sims, args.seed, args.leagues, args.seasons, args.step)
    run_quality_checks(engine, "marts", enforce=True)
    print(f"\n{rows} rows written to sim_results with {args.n_sims} simulations each in {time.time() - started:.0f} s")


if __name__ == "__main__":
    main()
