"""Tests for the Monte Carlo season simulation. Small cases that can be checked by hand."""
import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine, text

from src.load.upsert import upsert
from src.models.simulate import (expected_goals, fit_goal_model, ratings_by_matchday, simulate_league_season,
                                 simulate_table, table_from_matches)


def make_fixtures(seed=0):
    """Four teams, double round robin, 6 matchdays, every team plays once per matchday. Results are random but seeded."""
    rng = np.random.default_rng(seed)
    first_half = [[(1, 2), (3, 4)], [(1, 3), (2, 4)], [(1, 4), (2, 3)]]
    rounds = first_half + [[(a, h) for h, a in rnd] for rnd in first_half]
    rows, mid = [], 1
    for md, rnd in enumerate(rounds, start=1):
        for home, away in rnd:
            rows.append({"match_id": mid, "matchday": md, "home_team_id": home, "away_team_id": away,
                         "home_goals_ft": int(rng.poisson(1.5)), "away_goals_ft": int(rng.poisson(1.1)),
                         "is_finished": True})
            mid += 1
    return pd.DataFrame(rows)


def make_ratings(max_matchday=6):
    return pd.DataFrame({md: [1600.0, 1550.0, 1500.0, 1450.0] for md in range(max_matchday + 1)},
                        index=pd.Index([1, 2, 3, 4], name="team_id"))


GOAL_MODEL = {"a_home": 0.4, "b_home": 0.2, "a_away": 0.1, "b_away": -0.2}


def test_table_from_matches_by_hand():
    # A=0, B=1, C=2:  A 2-1 B,  B 0-0 C,  C 1-3 A
    points, gd, gf = table_from_matches([0, 1, 2], [1, 2, 0], [2, 0, 1], [1, 0, 3], 3)
    assert points.tolist() == [6, 1, 1]
    assert gd.tolist() == [3, -1, -2]
    assert gf.tolist() == [5, 1, 1]


def test_no_matches_left_ranks_by_points_then_goal_difference():
    rng = np.random.default_rng(1)
    result = simulate_table([10, 10, 5], [3, 5, 0], [20, 20, 10], [], [], [], [], 50, rng,
                            top_places=1, relegation_places=1)
    assert result["p_title"].tolist() == [0, 1, 0]            # same points, B has the better goal difference
    assert result["p_relegation"].tolist() == [0, 0, 1]
    assert result["expected_points"].tolist() == [10, 10, 5]


def test_one_certain_match_gives_three_points_to_the_winner():
    rng = np.random.default_rng(2)
    result = simulate_table([0, 0], [0, 0], [0, 0], [0], [1], [60.0], [0.0001], 100, rng,
                            top_places=1, relegation_places=1)
    assert result["expected_points"].tolist() == [3.0, 0.0]
    assert result["p_title"].tolist() == [1.0, 0.0]


def test_expected_points_match_poisson_hand_calculation():
    # Both teams score on average 1 goal. P(draw) = sum_k (e^-1 / k!)^2 = 0.308508, P(home win) = (1 - 0.308508) / 2.
    # Expected points of the home team = 3 * 0.345746 + 0.308508 = 1.345746.
    rng = np.random.default_rng(3)
    result = simulate_table([0, 0], [0, 0], [0, 0], [0], [1], [1.0], [1.0], 200_000, rng)
    assert result["expected_points"][0] == pytest.approx(1.345746, abs=0.012)
    assert result["expected_points"][1] == pytest.approx(3 * 0.345746 + 0.308508, abs=0.012)


def test_probabilities_add_up():
    rng = np.random.default_rng(4)
    n = 6
    home = [0, 1, 2, 3, 4, 5, 0, 2]
    away = [1, 2, 3, 4, 5, 0, 3, 5]
    result = simulate_table(np.zeros(n), np.zeros(n), np.zeros(n), home, away,
                            np.full(8, 1.5), np.full(8, 1.1), 2000, rng, top_places=2, relegation_places=1)
    assert result["p_title"].sum() == pytest.approx(1.0)
    assert result["p_top4"].sum() == pytest.approx(2.0)       # column is "top places", here 2
    assert result["p_relegation"].sum() == pytest.approx(1.0)
    assert (result["p_title"] <= result["p_top4"]).all()


def test_stronger_team_wins_the_title_more_often():
    fixtures = make_fixtures()
    table = simulate_league_season("bl1", 2020, fixtures, make_ratings(), 60.0, GOAL_MODEL, 4000, 7, matchdays=[0])
    p = table.set_index("team_id")["p_title"]
    assert p[1] > p[4]
    assert p.sum() == pytest.approx(1.0)


def test_fit_goal_model_recovers_known_coefficients():
    rng = np.random.default_rng(5)
    diff = rng.uniform(-400, 400, 200_000)                        # x = diff / 400 lies in (-1, 1)
    home = rng.poisson(np.exp(0.5 + 0.3 * diff / 400))
    away = rng.poisson(np.exp(0.1 - 0.4 * diff / 400))
    model = fit_goal_model(diff, home, away)
    assert model["a_home"] == pytest.approx(0.5, abs=0.02)
    assert model["b_home"] == pytest.approx(0.3, abs=0.03)
    assert model["a_away"] == pytest.approx(0.1, abs=0.02)
    assert model["b_away"] == pytest.approx(-0.4, abs=0.03)
    lam_h, lam_a = expected_goals(0.0, model)
    assert lam_h[0] == pytest.approx(np.exp(model["a_home"]))
    assert lam_a[0] == pytest.approx(np.exp(model["a_away"]))


def test_ratings_by_matchday_uses_rating_before_for_matchday_zero_and_fills_gaps():
    rows = pd.DataFrame({
        "team_id": [1, 1, 2],
        "matchday": [1, 2, 1],
        "kickoff_utc": pd.to_datetime(["2020-08-01", "2020-08-08", "2020-08-01"]),
        "rating_before": [1500.0, 1510.0, 1500.0],
        "rating_after": [1510.0, 1505.0, 1490.0],
    })
    table = ratings_by_matchday(rows, 3)
    assert table.loc[1].tolist() == [1500.0, 1510.0, 1505.0, 1505.0]
    assert table.loc[2].tolist() == [1500.0, 1490.0, 1490.0, 1490.0]


def test_same_seed_same_result_and_subset_of_matchdays_gives_the_same_rows():
    fixtures, ratings = make_fixtures(), make_ratings()
    full = simulate_league_season("bl1", 2020, fixtures, ratings, 60.0, GOAL_MODEL, 500, 11)
    again = simulate_league_season("bl1", 2020, fixtures, ratings, 60.0, GOAL_MODEL, 500, 11)
    other = simulate_league_season("bl1", 2020, fixtures, ratings, 60.0, GOAL_MODEL, 500, 12)
    only_md3 = simulate_league_season("bl1", 2020, fixtures, ratings, 60.0, GOAL_MODEL, 500, 11, matchdays=[3])
    pd.testing.assert_frame_equal(full, again)
    assert not full["p_title"].equals(other["p_title"])
    pd.testing.assert_frame_equal(full[full["as_of_matchday"] == 3].reset_index(drop=True), only_md3)


def test_after_the_last_matchday_expected_points_are_the_real_points():
    fixtures = make_fixtures(seed=3)
    table = simulate_league_season("bl1", 2020, fixtures, make_ratings(), 60.0, GOAL_MODEL, 200, 1, matchdays=[6])
    home = fixtures["home_team_id"].map({1: 0, 2: 1, 3: 2, 4: 3})
    away = fixtures["away_team_id"].map({1: 0, 2: 1, 3: 2, 4: 3})
    real_points, _, _ = table_from_matches(home, away, fixtures["home_goals_ft"], fixtures["away_goals_ft"], 4)
    assert table.sort_values("team_id")["expected_points"].tolist() == real_points.tolist()


def test_unfinished_match_is_simulated_even_when_its_matchday_has_passed():
    fixtures = make_fixtures(seed=3)
    fixtures.loc[0, ["home_goals_ft", "away_goals_ft", "is_finished"]] = [np.nan, np.nan, False]   # a postponed match
    table = simulate_league_season("bl1", 2020, fixtures, make_ratings(), 60.0, GOAL_MODEL, 2000, 1, matchdays=[6])
    finished = fixtures.iloc[1:]
    index = {1: 0, 2: 1, 3: 2, 4: 3}
    base_points, _, _ = table_from_matches(finished["home_team_id"].map(index), finished["away_team_id"].map(index),
                                           finished["home_goals_ft"], finished["away_goals_ft"], 4)
    # one match is still open: it adds 2 or 3 points to the table in total (2 to 3, never 0)
    extra = table["expected_points"].sum() - base_points.sum()
    assert 2.0 <= extra <= 3.0
    assert table["p_title"].sum() == pytest.approx(1.0)


def test_loading_twice_does_not_duplicate_rows():
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("""CREATE TABLE sim_results (
            league_shortcut TEXT, season_start_year INT, as_of_matchday INT, team_id INT,
            expected_points REAL, p_title REAL, PRIMARY KEY (league_shortcut, season_start_year, as_of_matchday, team_id))"""))
    key = ["league_shortcut", "season_start_year", "as_of_matchday", "team_id"]
    first = pd.DataFrame({"league_shortcut": ["bl1", "bl1"], "season_start_year": [2020, 2020],
                          "as_of_matchday": [5, 5], "team_id": [1, 2],
                          "expected_points": [50.0, 40.0], "p_title": [0.6, 0.4]})
    second = first.assign(p_title=[0.7, 0.3])
    with engine.begin() as conn:
        upsert(conn, first, "sim_results", key)
    with engine.begin() as conn:
        upsert(conn, second, "sim_results", key)
        rows = conn.execute(text("SELECT team_id, p_title FROM sim_results ORDER BY team_id")).fetchall()
    assert rows == [(1, 0.7), (2, 0.3)]
