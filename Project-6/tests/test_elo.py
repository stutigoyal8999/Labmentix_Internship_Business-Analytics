"""Tests for the Elo model. All numbers are small enough to check by hand or with a calculator."""
import numpy as np
import pandas as pd
import pytest

from src.models.elo import (baseline_probabilities, brier_score, calibration_table, fit_parameters,
                            goal_multiplier, logistic, outcome_probabilities, prepare, rate_all_matches,
                            run_ratings)
from src.models.evaluate import score_model


def make_matches(seasons=(2010, 2011, 2012), seed=0, per_league_teams=4):
    """Two leagues of 4 teams, each pair meets twice per season, results drawn from a seeded random generator."""
    rng = np.random.default_rng(seed)
    rows, mid = [], 1
    for season in seasons:
        for league, offset in (("bl1", 0), ("bl2", 100)):
            teams = [offset + i for i in range(1, per_league_teams + 1)]
            day = 0
            for h in teams:
                for a in teams:
                    if h != a:
                        day += 1
                        rows.append({"match_id": mid, "league_shortcut": league, "season_start_year": season,
                                     "kickoff_utc": pd.Timestamp(f"{season}-08-01") + pd.Timedelta(days=day * 3)
                                     + pd.Timedelta(hours=int(offset > 0)),
                                     "home_team_id": h, "away_team_id": a,
                                     "home_goals_ft": int(rng.poisson(1.5)), "away_goals_ft": int(rng.poisson(1.1))})
                        mid += 1
    return pd.DataFrame(rows)


SMALL_GRID = dict(k_grid=[10, 30], bonus_grid=[0, 60], width_grid=np.arange(40, 141, 10.0))


def test_logistic_and_goal_multiplier_hand_values():
    assert logistic(0) == pytest.approx(0.5)
    assert logistic(100) == pytest.approx(0.64006, abs=1e-5)       # 1 / (1 + 10 ** -0.25)
    assert [goal_multiplier(d) for d in (0, 1, -1, 2, 3, 5)] == [1.0, 1.0, 1.0, 1.5, 1.75, 2.0]


def test_probabilities_add_up_and_are_symmetric():
    p = outcome_probabilities([-150, 0, 80], draw_width=90)
    assert np.allclose(p.sum(axis=1), 1.0)
    assert p[1, 1] == p[:, 1].max()                                   # a draw is most likely when teams are level
    assert p[1, 0] == pytest.approx(p[1, 2])                          # level teams: home win = away win
    mirrored = outcome_probabilities([150], 90)[0]
    assert mirrored[0] == pytest.approx(p[0, 2]) and mirrored[2] == pytest.approx(p[0, 0])


def test_single_match_update_by_hand():
    df = pd.DataFrame([{"match_id": 1, "league_shortcut": "bl1", "season_start_year": 2010,
                        "kickoff_utc": pd.Timestamp("2010-08-20"), "home_team_id": 1, "away_team_id": 2,
                        "home_goals_ft": 1, "away_goals_ft": 0}])
    run = run_ratings(prepare(df), k=30, home_bonus=60)
    # expected = 1 / (1 + 10 ** -0.15) = 0.58550 ; change = 30 * 1 * (1 - 0.58550) = 12.435
    assert run["before_h"][0] == 1500 and run["before_a"][0] == 1500
    assert run["after_h"][0] == pytest.approx(1512.435, abs=1e-3)
    assert run["after_a"][0] == pytest.approx(1487.565, abs=1e-3)
    # a 3-0 win is multiplied by 1.75
    df.loc[0, "home_goals_ft"] = 3
    run3 = run_ratings(prepare(df), k=30, home_bonus=60)
    assert run3["after_h"][0] - 1500 == pytest.approx(12.435 * 1.75, abs=1e-2)


def test_rating_points_are_only_moved_never_created():
    prep = prepare(make_matches(seasons=(2010,)))
    run = run_ratings(prep, k=25, home_bonus=50)
    assert sum(run["ratings"].values()) == pytest.approx(1500 * len(run["ratings"]), abs=1e-6)


def test_newcomer_starts_at_the_average_of_the_rated_teams_in_its_league():
    def match(mid, season, day, h, a, hg, ag):
        return {"match_id": mid, "league_shortcut": "bl2", "season_start_year": season,
                "kickoff_utc": pd.Timestamp(f"{season}-09-01") + pd.Timedelta(days=day),
                "home_team_id": h, "away_team_id": a, "home_goals_ft": hg, "away_goals_ft": ag}
    df = pd.DataFrame([match(1, 2010, 0, 1, 2, 2, 0),      # team 1 beats team 2 by 2 goals
                       match(2, 2011, 0, 3, 1, 0, 0),      # 2011: teams 3 and 4 are newcomers
                       match(3, 2011, 1, 2, 4, 0, 0)])
    run = run_ratings(prepare(df), k=20, home_bonus=0)
    # after 2010: team 1 = 1500 + 20 * 1.5 * (1 - 0.5) = 1515 and team 2 = 1485.
    # Rated teams in the 2011 league: 1 and 2 -> average 1500, so newcomers 3 and 4 start at 1500.
    assert run["before_h"][1] == pytest.approx(1500.0)     # team 3
    assert run["before_a"][1] == pytest.approx(1515.0)     # team 1
    assert run["before_a"][2] == pytest.approx(1500.0)     # team 4


def test_leakage_ratings_before_a_match_ignore_the_future():
    matches = make_matches()
    params = {"k": 30, "home_bonus": 60, "draw_width": 90, "use_goal_mult": True}
    base, _ = rate_all_matches(matches, params)
    cut = len(matches) // 2
    changed = base.sort_values(["kickoff_utc", "match_id"]).reset_index(drop=True)
    target_id = changed.loc[cut, "match_id"]
    tweaked = matches.copy()
    later = tweaked["match_id"].isin(changed.loc[cut:, "match_id"])
    tweaked.loc[later, ["home_goals_ft", "away_goals_ft"]] = [7, 0]            # rewrite the whole future
    other, _ = rate_all_matches(tweaked, params)
    a = base.set_index("match_id").loc[changed.loc[:cut - 1, "match_id"]]
    b = other.set_index("match_id").loc[changed.loc[:cut - 1, "match_id"]]
    pd.testing.assert_frame_equal(a[["rating_home_before", "rating_away_before", "rating_home_after",
                                     "rating_away_after", "p_home", "p_draw", "p_away"]],
                                  b[["rating_home_before", "rating_away_before", "rating_home_after",
                                     "rating_away_after", "p_home", "p_draw", "p_away"]])
    # the prediction for a match never depends on that match's own result
    own = matches.copy()
    own.loc[own["match_id"] == target_id, ["home_goals_ft", "away_goals_ft"]] = [9, 0]
    own_rated, _ = rate_all_matches(own, params)
    p1 = base.set_index("match_id").loc[target_id, ["p_home", "p_draw", "p_away", "rating_home_before"]]
    p2 = own_rated.set_index("match_id").loc[target_id, ["p_home", "p_draw", "p_away", "rating_home_before"]]
    assert list(p1) == pytest.approx(list(p2))


def test_leakage_fitting_ignores_test_seasons():
    matches = make_matches(seasons=(2010, 2011, 2012, 2013))
    fitted = fit_parameters(matches, train_last_season=2011, **SMALL_GRID)
    tampered = matches.copy()
    mask = tampered["season_start_year"] > 2011
    tampered.loc[mask, ["home_goals_ft", "away_goals_ft"]] = [0, 5]
    fitted_again = fit_parameters(tampered, train_last_season=2011, **SMALL_GRID)
    for key in ("k", "home_bonus", "draw_width", "train_brier"):
        assert fitted[key] == fitted_again[key]
    assert fitted["train_last_season"] == 2011


def test_brier_score_by_hand():
    assert brier_score([[1, 0, 0], [0, 0, 1]], [0, 2]) == 0.0
    assert brier_score([[1 / 3] * 3] * 4, [0, 1, 2, 0]) == pytest.approx(2 / 3)
    # one match, prediction 0.5 / 0.3 / 0.2, home win: 0.25 + 0.09 + 0.04 = 0.38
    assert brier_score([[0.5, 0.3, 0.2]], [0]) == pytest.approx(0.38)


def test_baseline_and_calibration_table():
    shares = baseline_probabilities([0, 0, 1, 2])
    assert list(shares) == [0.5, 0.25, 0.25]
    probs = np.array([[0.7, 0.2, 0.1], [0.6, 0.3, 0.1], [0.2, 0.3, 0.5], [0.1, 0.2, 0.7]])
    outcome = np.array([0, 1, 2, 2])
    table = calibration_table(probs, outcome, bins=10)
    assert table.groupby("outcome")["matches"].sum().tolist() == [4, 4, 4]
    row = table[(table["outcome"] == "away win") & (table["bin_from"] == 0.7)].iloc[0]
    assert row["matches"] == 1 and row["observed_share"] == 1.0 and row["mean_predicted"] == pytest.approx(0.7)


def test_fit_beats_baseline_when_teams_really_differ():
    """Team 1 is much stronger than team 2: the fitted model must score better than the baseline shares."""
    rng = np.random.default_rng(1)
    rows, mid = [], 1
    strength = {1: 2.2, 2: 0.6, 3: 1.3, 4: 1.1}
    for season in range(2010, 2016):
        day = 0
        for h in strength:
            for a in strength:
                if h != a:
                    day += 1
                    rows.append({"match_id": mid, "league_shortcut": "bl1", "season_start_year": season,
                                 "kickoff_utc": pd.Timestamp(f"{season}-08-01") + pd.Timedelta(days=day),
                                 "home_team_id": h, "away_team_id": a,
                                 "home_goals_ft": int(rng.poisson(strength[h] * 0.8 + 0.5)),
                                 "away_goals_ft": int(rng.poisson(strength[a] * 0.7 + 0.2))})
                    mid += 1
    matches = pd.DataFrame(rows)
    params = fit_parameters(matches, train_last_season=2012, **SMALL_GRID)
    rated, _ = rate_all_matches(matches, params)
    metrics = score_model(rated, params, test_first_season=2013)
    assert metrics["brier_test"] < metrics["brier_baseline_test"]
    assert 0 < metrics["favourite_won_share_test"] < 1
