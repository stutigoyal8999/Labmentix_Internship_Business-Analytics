"""Tests for the data-quality rules. They run on an in-memory SQLite database with tiny hand-made data,
so every expected number below can be counted by hand."""
import pytest
from sqlalchemy import create_engine, text

from src.quality.rules import RULES
from src.quality.runner import (DataQualityError, enforce_gate, run_rules, save_results,
                                select_rules)

DDL = """
CREATE TABLE fact_match (
    match_id INT PRIMARY KEY, league_shortcut TEXT, season_start_year INT, matchday INT,
    kickoff_utc TEXT, home_team_id INT, away_team_id INT,
    home_goals_ht INT, away_goals_ht INT, home_goals_ft INT, away_goals_ft INT,
    is_finished BOOLEAN, attendance INT, venue_id INT);
CREATE TABLE fact_goal (
    goal_id INT PRIMARY KEY, match_id INT, minute INT, scorer_id INT, scorer_name TEXT,
    score_home_after INT, score_away_after INT);
CREATE TABLE table_validation (
    league_shortcut TEXT, season_start_year INT, team_id INT, points_diff INT, explanation TEXT);
CREATE TABLE elo_rating (team_id INT, match_id INT, rating_before REAL, rating_after REAL);
CREATE TABLE match_prediction (match_id INT PRIMARY KEY, p_home REAL, p_draw REAL, p_away REAL);
CREATE TABLE sim_results (league_shortcut TEXT, season_start_year INT, as_of_matchday INT,
                          team_id INT, p_title REAL);
CREATE TABLE dq_results (
    check_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INT, rule_name TEXT, table_name TEXT,
    severity TEXT, passed BOOLEAN, failed_rows INT, checked_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""


@pytest.fixture
def conn():
    engine = create_engine("sqlite://")
    with engine.begin() as c:
        for statement in DDL.split(";"):
            if statement.strip():
                c.execute(text(statement))
        yield c


def run_one(conn, name):
    rule = next(r for r in RULES if r.name == name)
    return run_rules(conn, [rule])[0]


def add_match(conn, match_id, home, away, ft=(1, 0), ht=(0, 0), finished=True, attendance=None, season=2020):
    conn.execute(text(
        "INSERT INTO fact_match VALUES (:id, 'bl1', :s, 1, '2020-09-20', :h, :a, :hh, :ah, :hf, :af, :fin, :att, 1)"),
        {"id": match_id, "s": season, "h": home, "a": away, "hh": ht[0] if ht else None,
         "ah": ht[1] if ht else None, "hf": ft[0] if ft else None, "af": ft[1] if ft else None,
         "fin": finished, "att": attendance})


def add_goal(conn, goal_id, match_id, home_after, away_after, minute=10, scorer_id=7):
    conn.execute(text("INSERT INTO fact_goal VALUES (:g, :m, :min, :sc, 'X', :h, :a)"),
                 {"g": goal_id, "m": match_id, "min": minute, "sc": scorer_id, "h": home_after, "a": away_after})


def test_registry_is_complete_and_well_formed():
    names = [r.name for r in RULES]
    assert len(names) >= 12
    assert len(names) == len(set(names))
    assert {r.severity for r in RULES} == {"ERROR", "WARN"}
    assert {r.stage for r in RULES} == {"core", "marts"}
    assert all(r.description for r in RULES)


def test_all_portable_rules_pass_on_empty_tables(conn):
    results = run_rules(conn, select_rules(dialect="sqlite"))
    assert len(results) >= 12
    assert all(r.passed and r.failed_rows == 0 for r in results)


def test_finished_match_without_final_score_is_an_error(conn):
    add_match(conn, 1, 1, 2, ft=(2, 1))
    add_match(conn, 2, 3, 4, ft=(0, 0))
    add_match(conn, 3, 5, 6, ft=None)                 # finished but no final score
    add_match(conn, 4, 7, 8, ft=None, finished=False)  # not finished: ignored
    result = run_one(conn, "finished_match_has_final_score")
    assert (result.failed_rows, result.total_rows, result.passed) == (1, 3, False)
    with pytest.raises(DataQualityError):
        enforce_gate([result])


def test_goal_rows_must_match_the_final_score(conn):
    add_match(conn, 1, 1, 2, ft=(2, 1))                # 3 goals, 3 goal rows -> fine
    for i, (h, a) in enumerate([(1, 0), (1, 1), (2, 1)]):
        add_goal(conn, i + 1, 1, h, a)
    add_match(conn, 2, 3, 4, ft=(2, 0))                # 2 goals, only 1 goal row -> mismatch
    add_goal(conn, 10, 2, 1, 0)
    add_match(conn, 3, 5, 6, ft=(0, 0))                # no goals, no rows -> fine
    result = run_one(conn, "goal_rows_match_final_score")
    assert (result.failed_rows, result.total_rows) == (1, 3)
    assert not result.passed and result.rule.severity == "WARN"
    enforce_gate([result])                              # a WARN never closes the gate


def test_running_score_stored_the_wrong_way_round_is_found(conn):
    add_match(conn, 1, 1, 2, ft=(0, 3))                # away win 0-3
    for i, (h, a) in enumerate([(1, 0), (2, 0), (3, 0)]):   # running score swapped: 3-0
        add_goal(conn, i + 1, 1, h, a)
    add_match(conn, 2, 3, 4, ft=(1, 0))                # correct match
    add_goal(conn, 10, 2, 1, 0)
    result = run_one(conn, "goal_running_score_ends_at_final_score")
    assert (result.failed_rows, result.total_rows) == (1, 2)


def test_share_threshold_decides_pass_or_fail(conn):
    add_match(conn, 1, 1, 2, ft=(25, 0))
    for i in range(100):
        add_goal(conn, i + 1, 1, 1, 0, minute=None if i < 5 else 20)   # 5 of 100 without minute
    assert run_one(conn, "goal_minute_known").passed                    # 5% is allowed
    conn.execute(text("UPDATE fact_goal SET minute = NULL WHERE goal_id = 6"))
    result = run_one(conn, "goal_minute_known")                         # now 6 of 100
    assert (result.failed_rows, result.total_rows, result.passed) == (6, 100, False)


def test_each_team_needs_17_home_and_17_away_matches(conn):
    add_match(conn, 1, 1, 2)                           # one match only: both teams are far from 17 and 17
    result = run_one(conn, "team_season_17_home_17_away")
    assert (result.failed_rows, result.total_rows) == (2, 2)
    assert result.rule.severity == "ERROR"


def test_unexplained_validation_exception_is_an_error(conn):
    conn.execute(text("INSERT INTO table_validation VALUES ('bl1', 2020, 1, 0, NULL)"))
    conn.execute(text("INSERT INTO table_validation VALUES ('bl1', 2020, 2, 3, 'points deduction')"))
    assert run_one(conn, "validation_exceptions_documented").passed
    conn.execute(text("INSERT INTO table_validation VALUES ('bl1', 2020, 3, -3, NULL)"))
    result = run_one(conn, "validation_exceptions_documented")
    assert (result.failed_rows, result.total_rows, result.passed) == (1, 3, False)


def test_elo_rating_outside_range_fails(conn):
    conn.execute(text("INSERT INTO elo_rating VALUES (1, 1, 1500, 1516)"))
    conn.execute(text("INSERT INTO elo_rating VALUES (2, 1, 1500, 1484)"))
    assert run_one(conn, "elo_rating_in_range").passed
    conn.execute(text("INSERT INTO elo_rating VALUES (3, 2, 2150, 2300)"))
    result = run_one(conn, "elo_rating_in_range")
    assert (result.failed_rows, result.total_rows, result.passed) == (1, 3, False)


def test_title_probabilities_must_sum_to_one(conn):
    conn.execute(text("INSERT INTO sim_results VALUES ('bl1', 2025, 10, 1, 0.6)"))
    conn.execute(text("INSERT INTO sim_results VALUES ('bl1', 2025, 10, 2, 0.4)"))
    assert run_one(conn, "sim_title_probabilities_sum_to_one").passed
    conn.execute(text("INSERT INTO sim_results VALUES ('bl1', 2025, 20, 1, 0.5)"))
    conn.execute(text("INSERT INTO sim_results VALUES ('bl1', 2025, 20, 2, 0.4)"))   # sums to 0.9
    result = run_one(conn, "sim_title_probabilities_sum_to_one")
    assert (result.failed_rows, result.total_rows, result.passed) == (1, 2, False)


def test_implausible_attendance_is_flagged(conn):
    add_match(conn, 1, 1, 2, attendance=45000)
    add_match(conn, 2, 3, 4, attendance=450000)
    add_match(conn, 3, 5, 6, attendance=None)
    result = run_one(conn, "attendance_plausible")
    assert (result.failed_rows, result.total_rows) == (1, 2)


def test_results_are_saved_to_dq_results_and_gate_logic(conn):
    add_match(conn, 1, 1, 2, ft=None)                  # breaks an ERROR rule
    results = run_rules(conn, select_rules("core", "sqlite"))
    save_results(conn, results)
    saved = conn.execute(text("SELECT COUNT(*) FROM dq_results")).scalar()
    assert saved == len(results)
    failed_errors = conn.execute(text(
        "SELECT rule_name FROM dq_results WHERE severity = 'ERROR' AND NOT passed")).scalars().all()
    assert "finished_match_has_final_score" in failed_errors
    with pytest.raises(DataQualityError):
        enforce_gate(results)


def test_elo_needs_two_rows_per_match_and_probabilities_must_add_up(conn):
    conn.execute(text("INSERT INTO elo_rating VALUES (1, 100, 1500, 1512)"))
    conn.execute(text("INSERT INTO elo_rating VALUES (2, 100, 1500, 1488)"))
    conn.execute(text("INSERT INTO elo_rating VALUES (1, 101, 1512, 1520)"))     # second row missing
    result = run_one(conn, "elo_two_rows_per_match")
    assert (result.failed_rows, result.total_rows, result.passed) == (1, 2, False)
    conn.execute(text("INSERT INTO match_prediction VALUES (100, 0.45, 0.25, 0.30)"))
    conn.execute(text("INSERT INTO match_prediction VALUES (101, 0.50, 0.25, 0.30)"))   # adds up to 1.05
    result = run_one(conn, "prediction_probabilities_sum_to_one")
    assert (result.failed_rows, result.total_rows, result.passed) == (1, 2, False)
