import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st

from common import league_and_season_pickers, max_matchday, query, require

st.title("🕰️ Time Machine Table")
st.caption("The league table as it stood after any matchday, with the simulated outlook for the rest of the season "
           "(10,000 simulated seasons, ratings as of that matchday).")

picker = st.columns([1, 1, 2])
league, season = league_and_season_pickers(picker[:2])
last_matchday = max_matchday(league, season)
matchday = picker[2].slider("After matchday", 1, last_matchday, last_matchday)

table = query("""
    WITH now_table AS (
        SELECT team_id,
               COUNT(*)                           AS played,
               COUNT(*) FILTER (WHERE points = 3) AS won,
               COUNT(*) FILTER (WHERE points = 1) AS drawn,
               COUNT(*) FILTER (WHERE points = 0) AS lost,
               SUM(goals_for)                     AS goals_for,
               SUM(goals_against)                 AS goals_against,
               SUM(goals_for) - SUM(goals_against) AS goal_diff,
               SUM(points)                        AS points
        FROM fact_team_match
        WHERE league_shortcut = :league AND season_start_year = :season AND matchday <= :matchday
        GROUP BY team_id
    )
    SELECT RANK() OVER (ORDER BY n.points DESC, n.goal_diff DESC, n.goals_for DESC) AS position,
           d.team_name AS team, n.played, n.won, n.drawn, n.lost, n.goals_for, n.goals_against,
           n.goal_diff, n.points,
           s.expected_points,
           100 * s.p_title       AS p_title,
           100 * s.p_top4        AS p_top4,
           100 * s.p_relegation  AS p_relegation
    FROM now_table n
    JOIN dim_team d ON d.team_id = n.team_id
    LEFT JOIN sim_results s ON s.league_shortcut = :league AND s.season_start_year = :season
                           AND s.as_of_matchday = :matchday AND s.team_id = n.team_id
    ORDER BY position, team
""", {"league": league, "season": season, "matchday": matchday})
require(table, "No finished matches for this selection.")

percent = lambda label: st.column_config.ProgressColumn(label, min_value=0, max_value=100, format="%.1f%%")
st.dataframe(
    table, hide_index=True, width="stretch", height=min(40 + 35 * len(table), 700),
    column_config={
        "position": st.column_config.NumberColumn("Pos", width="small"),
        "team": "Team", "played": "P", "won": "W", "drawn": "D", "lost": "L",
        "goals_for": "GF", "goals_against": "GA", "goal_diff": "GD", "points": "Pts",
        "expected_points": st.column_config.NumberColumn("Expected final pts", format="%.1f"),
        "p_title": percent("Title"), "p_top4": percent("Top 4"), "p_relegation": percent("Relegation"),
    })
if table["expected_points"].isna().all():
    st.caption("No simulation stored for this matchday (the simulation was run with a step larger than 1).")
else:
    st.caption("Expected final points, title, top-4 and relegation chances come from the Monte Carlo simulation. "
               "Relegation means the bottom two places.")
