"""Score the Elo model on the test seasons and compare it with the naive baseline."""
import numpy as np

from src.models.elo import (HOME, baseline_probabilities, brier_score, calibration_table, rate_all_matches,
                            fit_parameters)

PROB_COLUMNS = ["p_home", "p_draw", "p_away"]


def score_model(rated, params, test_first_season):
    """Brier scores of the Elo model and of the baseline, plus the calibration table on the test seasons.

    The baseline always predicts the home/draw/away shares of the TRAINING seasons.
    """
    first_scored = params["train_first_season"] + 1                      # same burn-in as in fitting
    train_mask = ((rated["season_start_year"] >= first_scored)
                  & (rated["season_start_year"] <= params["train_last_season"])).to_numpy()
    test_mask = (rated["season_start_year"] >= test_first_season).to_numpy()
    probs = rated[PROB_COLUMNS].to_numpy()
    outcome = rated["outcome"].to_numpy()

    shares = baseline_probabilities(outcome[(rated["season_start_year"] <= params["train_last_season"]).to_numpy()])
    base = np.tile(shares, (test_mask.sum(), 1))
    favourite_home = (rated["elo_diff"] > 0).to_numpy()
    favourite_won = np.where(favourite_home, outcome == 0, outcome == 2)
    return {
        "brier_train": brier_score(probs[train_mask], outcome[train_mask]),
        "brier_test": brier_score(probs[test_mask], outcome[test_mask]),
        "brier_baseline_test": brier_score(base, outcome[test_mask]),
        "baseline_shares": shares,
        "test_matches": int(test_mask.sum()),
        "favourite_won_share_test": float(favourite_won[test_mask].mean()),
        "calibration": calibration_table(probs[test_mask], outcome[test_mask]),
    }


def fit_and_score(matches, train_last_season=2018, test_first_season=2019):
    """Fit on the training seasons, rate every match, score the test seasons.
    Also fits a plain Elo (no goal-difference multiplier) so the multiplier can be judged."""
    params = fit_parameters(matches, train_last_season, use_goal_mult=True)
    rated, ratings = rate_all_matches(matches, params)
    metrics = score_model(rated, params, test_first_season)

    plain_params = fit_parameters(matches, train_last_season, use_goal_mult=False)
    plain_rated, _ = rate_all_matches(matches, plain_params)
    plain = score_model(plain_rated, plain_params, test_first_season)
    metrics["brier_test_plain_elo"] = plain["brier_test"]
    metrics["plain_params"] = {k: plain_params[k] for k in ("k", "home_bonus", "draw_width")}
    return params, rated, ratings, metrics
