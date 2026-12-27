"""Monte Carlo simulation of the rest of a Bundesliga season.

Idea
----
1. Goals: the number of goals of each team in a match is Poisson distributed. Its mean depends on the
   Elo rating difference:   log(mean goals) = a + b * (rating difference / 400).
   a and b are fitted for the home side and the away side on the training seasons only (no leakage).
2. For a chosen matchday M the matches up to M are taken from the real results. Every remaining match is
   played `n_sims` times with random goals. The ratings are frozen at their value after matchday M.
3. Points, goal difference and goals scored are added up for all simulated seasons at once (matrix
   multiplication, no Python loop over simulations), the final tables are sorted like the Bundesliga does
   (points, goal difference, goals scored, then a random draw) and the shares of simulations in which a
   team wins the league, finishes in the top places or is relegated are counted.

Everything in this module works on plain arrays and DataFrames, so it can be tested without a database.
"""
import zlib

import numpy as np
import pandas as pd

TOP_PLACES = 4
RELEGATION_PLACES = 2          # direct relegation places; the play-off place (16th) is not counted


# --------------------------------------------------------------------------- goal model
def _poisson_irls(x, y, iterations=50):
    """Poisson regression  log(E[y]) = a + b * x  by iteratively reweighted least squares. Returns (a, b)."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    design = np.column_stack([np.ones_like(x), x])
    beta = np.array([np.log(max(y.mean(), 1e-9)), 0.0])
    for _ in range(iterations):
        mu = np.exp(design @ beta)
        z = design @ beta + (y - mu) / mu                    # working response
        weighted = design * mu[:, None]
        new_beta = np.linalg.solve(design.T @ weighted, weighted.T @ z)
        if np.max(np.abs(new_beta - beta)) < 1e-10:
            beta = new_beta
            break
        beta = new_beta
    return float(beta[0]), float(beta[1])


def fit_goal_model(elo_diff, home_goals, away_goals):
    """Fit expected goals of the home and the away team as a function of the Elo difference (home bonus included)."""
    x = np.asarray(elo_diff, dtype=float) / 400.0
    a_home, b_home = _poisson_irls(x, home_goals)
    a_away, b_away = _poisson_irls(x, away_goals)
    return {"a_home": a_home, "b_home": b_home, "a_away": a_away, "b_away": b_away}


def expected_goals(elo_diff, goal_model):
    """Return (mean goals home, mean goals away) for rating differences `elo_diff` (home bonus included)."""
    x = np.atleast_1d(np.asarray(elo_diff, dtype=float)) / 400.0
    return (np.exp(goal_model["a_home"] + goal_model["b_home"] * x),
            np.exp(goal_model["a_away"] + goal_model["b_away"] * x))


# --------------------------------------------------------------------------- ratings by matchday
def ratings_by_matchday(elo_rows, max_matchday):
    """Rating of every team after each matchday of one league-season.

    elo_rows: one row per team and match with team_id, matchday, kickoff_utc, rating_before, rating_after.
    Returns a DataFrame indexed by team_id with the columns 0..max_matchday.
    Column 0 is the rating before the team's first match of the season; a matchday without a match
    (should not happen) keeps the rating of the previous matchday.
    """
    rows = elo_rows.sort_values(["team_id", "kickoff_utc"])
    first_before = rows.groupby("team_id")["rating_before"].first()
    after = rows.pivot_table(index="team_id", columns="matchday", values="rating_after", aggfunc="last")
    after = after.reindex(columns=range(1, max_matchday + 1))
    table = pd.concat([first_before.rename(0), after], axis=1)
    table.columns = range(0, max_matchday + 1)
    return table.ffill(axis=1)


# --------------------------------------------------------------------------- tables
def table_from_matches(home_idx, away_idx, home_goals, away_goals, n_teams):
    """Points, goal difference and goals scored per team (arrays of length n_teams) for played matches."""
    home_idx = np.asarray(home_idx, dtype=int)
    away_idx = np.asarray(away_idx, dtype=int)
    gh = np.asarray(home_goals, dtype=float)
    ga = np.asarray(away_goals, dtype=float)
    points_home = 3.0 * (gh > ga) + 1.0 * (gh == ga)
    points_away = 3.0 * (ga > gh) + 1.0 * (gh == ga)
    points = (np.bincount(home_idx, points_home, n_teams) + np.bincount(away_idx, points_away, n_teams))
    goals_for = np.bincount(home_idx, gh, n_teams) + np.bincount(away_idx, ga, n_teams)
    goals_against = np.bincount(home_idx, ga, n_teams) + np.bincount(away_idx, gh, n_teams)
    return points, goals_for - goals_against, goals_for


def simulate_table(base_points, base_gd, base_gf, home_idx, away_idx, lam_home, lam_away,
                   n_sims, rng, top_places=TOP_PLACES, relegation_places=RELEGATION_PLACES):
    """Play the remaining matches `n_sims` times and summarise the final tables.

    base_*       standing of every team (arrays of length n_teams) before the remaining matches
    home_idx     index (0..n_teams-1) of the home team of every remaining match; away_idx the same for the away team
    lam_home     mean goals of the home team in every remaining match; lam_away the same for the away team
    Returns a DataFrame with one row per team (in index order): expected_points, p_title, p_top4, p_relegation.
    """
    base_points = np.asarray(base_points, dtype=float)
    n_teams = len(base_points)
    n_remaining = len(home_idx)
    points = np.tile(base_points, (n_sims, 1))
    goal_diff = np.tile(np.asarray(base_gd, dtype=float), (n_sims, 1))
    goals_for = np.tile(np.asarray(base_gf, dtype=float), (n_sims, 1))
    if n_remaining:
        gh = rng.poisson(np.asarray(lam_home, dtype=float), size=(n_sims, n_remaining))
        ga = rng.poisson(np.asarray(lam_away, dtype=float), size=(n_sims, n_remaining))
        home_onehot = np.zeros((n_remaining, n_teams), dtype=np.float32)
        away_onehot = np.zeros((n_remaining, n_teams), dtype=np.float32)
        home_onehot[np.arange(n_remaining), home_idx] = 1.0
        away_onehot[np.arange(n_remaining), away_idx] = 1.0
        draw = (gh == ga)
        points_home = (3.0 * (gh > ga) + draw).astype(np.float32)
        points_away = (3.0 * (ga > gh) + draw).astype(np.float32)
        diff = (gh - ga).astype(np.float32)
        points += points_home @ home_onehot + points_away @ away_onehot
        goal_diff += diff @ home_onehot - diff @ away_onehot
        goals_for += gh.astype(np.float32) @ home_onehot + ga.astype(np.float32) @ away_onehot
    # Sort key: points, then goal difference, then goals scored, then a random number (< 1) for exact ties.
    key = points * 1e7 + (goal_diff + 1000.0) * 1e3 + goals_for + rng.random((n_sims, n_teams))
    order = np.argsort(-key, axis=1)
    ranks = np.empty_like(order)
    np.put_along_axis(ranks, order, np.broadcast_to(np.arange(n_teams), order.shape), axis=1)   # 0 = champion
    return pd.DataFrame({
        "expected_points": points.mean(axis=0),
        "p_title": (ranks == 0).mean(axis=0),
        "p_top4": (ranks < top_places).mean(axis=0),
        "p_relegation": (ranks >= n_teams - relegation_places).mean(axis=0),
    })


# --------------------------------------------------------------------------- one league-season
def _rng_for(seed, league, season, matchday):
    """A random generator that depends only on the run seed and the table being simulated.

    The same table gets the same random numbers whether the whole history or a single season is simulated.
    """
    return np.random.default_rng([int(seed), zlib.crc32(league.encode()) % (2 ** 31), int(season), int(matchday)])


def simulate_league_season(league, season, fixtures, ratings, home_bonus, goal_model, n_sims, seed,
                           matchdays=None, top_places=TOP_PLACES, relegation_places=RELEGATION_PLACES):
    """Simulate one league-season as of several matchdays.

    fixtures: all matches of the league-season with match_id, matchday, home_team_id, away_team_id,
              home_goals_ft, away_goals_ft, is_finished
    ratings:  output of ratings_by_matchday (index team_id, columns 0..max matchday)
    Returns one row per team and matchday with the columns of sim_results (without n_sims and run_at).
    """
    team_ids = np.array(sorted(set(fixtures["home_team_id"]) | set(fixtures["away_team_id"])))
    position = {t: i for i, t in enumerate(team_ids)}
    home_idx = fixtures["home_team_id"].map(position).to_numpy()
    away_idx = fixtures["away_team_id"].map(position).to_numpy()
    matchday = fixtures["matchday"].to_numpy()
    finished = (fixtures["is_finished"].to_numpy(dtype=bool)
                & fixtures["home_goals_ft"].notna().to_numpy() & fixtures["away_goals_ft"].notna().to_numpy())
    gh_real = fixtures["home_goals_ft"].fillna(0).to_numpy()
    ga_real = fixtures["away_goals_ft"].fillna(0).to_numpy()
    max_matchday = int(matchday.max())
    if matchdays is None:
        matchdays = range(0, max_matchday + 1)
    rating_matrix = ratings.reindex(team_ids)
    out = []
    for md in matchdays:
        played = finished & (matchday <= md)
        remaining = ~played
        base = table_from_matches(home_idx[played], away_idx[played], gh_real[played], ga_real[played], len(team_ids))
        r = rating_matrix[md].to_numpy(dtype=float)
        diff = r[home_idx[remaining]] + home_bonus - r[away_idx[remaining]]
        lam_home, lam_away = expected_goals(diff, goal_model)
        result = simulate_table(*base, home_idx[remaining], away_idx[remaining], lam_home, lam_away,
                                n_sims, _rng_for(seed, league, season, md), top_places, relegation_places)
        result.insert(0, "team_id", team_ids)
        result.insert(0, "as_of_matchday", md)
        result.insert(0, "season_start_year", season)
        result.insert(0, "league_shortcut", league)
        out.append(result)
    return pd.concat(out, ignore_index=True)
