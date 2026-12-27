"""Elo rating model for football: ratings, win/draw/loss probabilities and parameter fitting.

No database code in this file, so every function can be tested with a few hand-made matches.

How it works
    1. Every team has one rating. Teams new to the data start at 1500, later newcomers at the average
       rating of the teams already in their league (so a 2. Bundesliga newcomer is not treated as a star).
    2. Before a match: diff = rating_home + home_bonus - rating_away.
    3. Probabilities (ordered logistic model with a draw band of width 2 * draw_width):
           P(home win) = S(diff - draw_width)
           P(away win) = S(-diff - draw_width)
           P(draw)     = 1 - P(home win) - P(away win)       with S(x) = 1 / (1 + 10 ** (-x / 400))
    4. After a match the winner takes points from the loser:
           change = K * G * (result - expected),  expected = S(diff), result = 1 / 0.5 / 0 for the home team
       G grows with the goal difference (1, 1, 1.5, then (11 + d) / 8), so a 5-0 moves the ratings more than a 1-0.
    5. K, home_bonus and draw_width are fitted ONLY on the training seasons.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

START_RATING = 1500.0
HOME, DRAW, AWAY = 0, 1, 2          # outcome codes used everywhere

MATCH_COLUMNS = ["match_id", "league_shortcut", "season_start_year", "kickoff_utc",
                 "home_team_id", "away_team_id", "home_goals_ft", "away_goals_ft"]


# ------------------------------------------------------------------ small formulas
def logistic(x):
    """S(x): the Elo logistic curve. Works on numbers and numpy arrays."""
    return 1.0 / (1.0 + 10.0 ** (-np.asarray(x, dtype=float) / 400.0))


def goal_multiplier(goal_diff):
    """Bigger wins move the ratings more: 1 goal -> 1, 2 -> 1.5, 3 -> 1.75, 4 -> 1.875 ..."""
    d = abs(int(goal_diff))
    if d <= 1:
        return 1.0
    if d == 2:
        return 1.5
    return (11.0 + d) / 8.0


def outcome_probabilities(diff, draw_width):
    """Return an (n, 3) array with P(home win), P(draw), P(away win) for rating differences `diff`."""
    diff = np.atleast_1d(np.asarray(diff, dtype=float))
    p_home = logistic(diff - draw_width)
    p_away = logistic(-diff - draw_width)
    return np.column_stack([p_home, 1.0 - p_home - p_away, p_away])


def outcome_codes(home_goals, away_goals):
    """0 = home win, 1 = draw, 2 = away win."""
    home_goals, away_goals = np.asarray(home_goals), np.asarray(away_goals)
    return np.where(home_goals > away_goals, HOME, np.where(home_goals == away_goals, DRAW, AWAY))


# ------------------------------------------------------------------ preparing matches
class Prepared:
    """Matches in time order, as plain lists (fast to loop over), plus who plays in which league each season."""

    def __init__(self, df):
        df = df.sort_values(["kickoff_utc", "match_id"]).reset_index(drop=True)
        self.df = df
        self.n = len(df)
        self.match_id = df["match_id"].tolist()
        self.season = df["season_start_year"].tolist()
        self.league = df["league_shortcut"].tolist()
        self.home = df["home_team_id"].tolist()
        self.away = df["away_team_id"].tolist()
        self.hg = df["home_goals_ft"].astype(int).tolist()
        self.ag = df["away_goals_ft"].astype(int).tolist()
        self.outcome = outcome_codes(self.hg, self.ag)
        self.seasons = sorted(set(self.season))
        self.slice = {}
        for s in self.seasons:
            idx = [i for i, v in enumerate(self.season) if v == s]
            self.slice[s] = (idx[0], idx[-1] + 1)
        self.teams = {}
        for s in self.seasons:
            per_league = {}
            lo, hi = self.slice[s]
            for i in range(lo, hi):
                per_league.setdefault(self.league[i], set()).update((self.home[i], self.away[i]))
            self.teams[s] = per_league


def prepare(df):
    """Keep finished matches that have a final score and put them in time order."""
    df = df[MATCH_COLUMNS].dropna(subset=["home_goals_ft", "away_goals_ft"])
    return Prepared(df)


# ------------------------------------------------------------------ the rating run
def run_ratings(prep, k, home_bonus, use_goal_mult=True, start=START_RATING):
    """Walk through the matches in time order and update the ratings.

    The numbers recorded for match i are the ratings BEFORE the match, so they only depend on earlier matches.
    Returns a dict of arrays (one entry per match) and the final ratings.
    """
    ratings = {}
    n = prep.n
    before_h, before_a = np.zeros(n), np.zeros(n)
    after_h, after_a = np.zeros(n), np.zeros(n)
    k_used = np.zeros(n)
    for season in prep.seasons:
        # Newcomers: the very first season everybody starts at `start`; later newcomers start at the
        # current average of the teams already rated in their league.
        for league in sorted(prep.teams[season]):
            teams = prep.teams[season][league]
            known = [ratings[t] for t in teams if t in ratings]
            entry = start if not known else sum(known) / len(known)
            for t in sorted(teams):
                if t not in ratings:
                    ratings[t] = entry
        lo, hi = prep.slice[season]
        for i in range(lo, hi):
            h, a = prep.home[i], prep.away[i]
            rh, ra = ratings[h], ratings[a]
            diff = rh + home_bonus - ra
            expected = 1.0 / (1.0 + 10.0 ** (-diff / 400.0))
            hg, ag = prep.hg[i], prep.ag[i]
            result = 1.0 if hg > ag else (0.5 if hg == ag else 0.0)
            k_eff = k * (goal_multiplier(hg - ag) if use_goal_mult else 1.0)
            change = k_eff * (result - expected)
            ratings[h], ratings[a] = rh + change, ra - change
            before_h[i], before_a[i] = rh, ra
            after_h[i], after_a[i] = ratings[h], ratings[a]
            k_used[i] = k_eff
    return {"before_h": before_h, "before_a": before_a, "after_h": after_h, "after_a": after_a,
            "k_eff": k_used, "diff": before_h + home_bonus - before_a, "ratings": ratings}


# ------------------------------------------------------------------ scoring
def brier_score(probs, outcome):
    """Multiclass Brier score: mean over matches of the sum over the 3 classes of (p - actual)^2.
    0 is perfect; always guessing 1/3 each scores 0.667."""
    probs = np.asarray(probs, dtype=float)
    actual = np.eye(3)[np.asarray(outcome, dtype=int)]
    return float(np.mean(np.sum((probs - actual) ** 2, axis=1)))


def baseline_probabilities(train_outcome):
    """The naive baseline: always predict the home/draw/away shares seen in the training seasons."""
    counts = np.bincount(np.asarray(train_outcome, dtype=int), minlength=3)
    return counts / counts.sum()


def calibration_table(probs, outcome, bins=10):
    """For each outcome class: group the predicted probabilities into bins and compare the average
    prediction with how often that outcome really happened."""
    probs = np.asarray(probs, dtype=float)
    outcome = np.asarray(outcome, dtype=int)
    edges = np.linspace(0, 1, bins + 1)
    rows = []
    for code, label in ((HOME, "home win"), (DRAW, "draw"), (AWAY, "away win")):
        p = probs[:, code]
        which = np.clip(np.floor(p * bins + 1e-9).astype(int), 0, bins - 1)
        for b in range(bins):
            mask = which == b
            if mask.any():
                rows.append({"outcome": label, "bin_from": round(edges[b], 2), "bin_to": round(edges[b + 1], 2),
                             "matches": int(mask.sum()), "mean_predicted": float(p[mask].mean()),
                             "observed_share": float((outcome[mask] == code).mean())})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ fitting
def _best_draw_width(diff, outcome, widths):
    """Brier score for every candidate draw width at once; returns (best width, its score)."""
    d = diff[:, None]
    ph = logistic(d - widths[None, :])
    pa = logistic(-d - widths[None, :])
    pd_ = 1.0 - ph - pa
    actual = np.eye(3)[outcome]
    err = ((ph - actual[:, [0]]) ** 2 + (pd_ - actual[:, [1]]) ** 2 + (pa - actual[:, [2]]) ** 2).mean(axis=0)
    j = int(np.argmin(err))
    return float(widths[j]), float(err[j])


def fit_parameters(matches, train_last_season=2018, burn_in_seasons=1, use_goal_mult=True,
                   k_grid=None, bonus_grid=None, width_grid=None):
    """Find K, home bonus and draw width that give the lowest Brier score on the TRAINING seasons only.

    Matches after `train_last_season` are thrown away before anything is calculated, so they cannot
    influence the result. The first `burn_in_seasons` seasons still update the ratings but are not scored,
    because everybody starts at 1500 and the ratings need time to settle.
    """
    train = prepare(matches[matches["season_start_year"] <= train_last_season])
    first_scored = train.seasons[0] + burn_in_seasons
    scored = np.array([s >= first_scored for s in train.season])
    outcome = train.outcome[scored]
    k_grid = np.arange(10, 61, 5.0) if k_grid is None else np.asarray(k_grid, dtype=float)
    bonus_grid = np.arange(0, 121, 10.0) if bonus_grid is None else np.asarray(bonus_grid, dtype=float)
    width_grid = np.arange(20, 201, 2.0) if width_grid is None else np.asarray(width_grid, dtype=float)

    rows = []

    def evaluate(k, bonus):
        run = run_ratings(train, k, bonus, use_goal_mult)
        width, score = _best_draw_width(run["diff"][scored], outcome, width_grid)
        rows.append({"k": k, "home_bonus": bonus, "draw_width": width, "brier": score})
        return score

    for k in k_grid:                      # pass 1: coarse grid
        for bonus in bonus_grid:
            evaluate(k, bonus)
    best = min(rows, key=lambda r: r["brier"])
    k_fine = np.unique(np.clip(best["k"] + np.arange(-5, 5.1, 1.0), 1, None))     # pass 2: finer, around the best
    bonus_fine = np.unique(np.clip(best["home_bonus"] + np.arange(-10, 10.1, 2.5), 0, None))
    for k in k_fine:
        for bonus in bonus_fine:
            evaluate(k, bonus)
    best = min(rows, key=lambda r: r["brier"])
    return {"k": float(best["k"]), "home_bonus": float(best["home_bonus"]),
            "draw_width": float(best["draw_width"]), "train_brier": float(best["brier"]),
            "use_goal_mult": bool(use_goal_mult), "train_first_season": int(train.seasons[0]),
            "train_last_season": int(train_last_season), "grid": pd.DataFrame(rows)}


def rate_all_matches(matches, params):
    """Run the fitted model over ALL matches (training and test seasons) with the parameters fixed.

    Each match is predicted from the ratings before it is played. Returns one row per match.
    """
    prep = prepare(matches)
    run = run_ratings(prep, params["k"], params["home_bonus"], params.get("use_goal_mult", True))
    probs = outcome_probabilities(run["diff"], params["draw_width"])
    out = prep.df[["match_id", "league_shortcut", "season_start_year", "kickoff_utc",
                   "home_team_id", "away_team_id", "home_goals_ft", "away_goals_ft"]].copy()
    out["rating_home_before"], out["rating_away_before"] = run["before_h"], run["before_a"]
    out["rating_home_after"], out["rating_away_after"] = run["after_h"], run["after_a"]
    out["k_eff"] = run["k_eff"]
    out["elo_diff"] = run["diff"]
    out["p_home"], out["p_draw"], out["p_away"] = probs[:, 0], probs[:, 1], probs[:, 2]
    out["outcome"] = prep.outcome
    return out, run["ratings"]
