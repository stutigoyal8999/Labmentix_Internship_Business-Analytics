"""The pipeline must not need a manual UPDATE: a difference caused by an empty official table explains itself."""
import pytest
from sqlalchemy import create_engine, text

from src.load.load_validation import EMPTY_TABLE_EXPLANATION, explain_empty_official_tables


@pytest.fixture
def conn():
    engine = create_engine("sqlite://")
    with engine.begin() as c:
        c.execute(text("""CREATE TABLE table_validation (
            league_shortcut TEXT, season_start_year INT, team_id INT,
            official_points INT, computed_points INT, points_diff INT, explanation TEXT)"""))
        yield c


def rows(conn):
    return conn.execute(text(
        "SELECT league_shortcut, season_start_year, team_id, explanation FROM table_validation "
        "ORDER BY league_shortcut, season_start_year, team_id")).fetchall()


def insert(conn, league, season, team, official, computed, explanation=None):
    conn.execute(text("INSERT INTO table_validation VALUES (:l, :s, :t, :o, :c, :d, :e)"),
                 {"l": league, "s": season, "t": team, "o": official, "c": computed,
                  "d": computed - official, "e": explanation})


def test_empty_official_table_is_explained_and_a_normal_season_is_left_alone(conn):
    for team, computed in [(1, 60), (2, 40)]:
        insert(conn, "bl2", 2010, team, 0, computed)        # official table all zeros
        insert(conn, "bl1", 2010, team, computed, computed)  # fine
    assert explain_empty_official_tables(conn) == 2
    result = rows(conn)
    assert [r[3] for r in result if r[0] == "bl2"] == [EMPTY_TABLE_EXPLANATION] * 2
    assert [r[3] for r in result if r[0] == "bl1"] == [None, None]


def test_a_real_difference_in_a_season_with_an_official_table_stays_unexplained(conn):
    insert(conn, "bl1", 2015, 1, 60, 63)    # official table exists but disagrees: must close the gate
    insert(conn, "bl1", 2015, 2, 40, 40)
    assert explain_empty_official_tables(conn) == 0
    assert rows(conn)[0][3] is None


def test_an_existing_explanation_is_not_overwritten(conn):
    insert(conn, "bl2", 2010, 1, 0, 60, "my own text")
    insert(conn, "bl2", 2010, 2, 0, 40)
    assert explain_empty_official_tables(conn) == 1
    assert [r[3] for r in rows(conn)] == ["my own text", EMPTY_TABLE_EXPLANATION]
