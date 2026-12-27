import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import plotly.express as px
import streamlit as st

from common import LEAGUES, query, require, season_label

st.title("🧑‍🤝‍🧑 Team Profile")
st.caption("Rating history, every season and the latest matches of one club.")

teams = query("SELECT DISTINCT t.team_id, t.team_name FROM dim_team t JOIN elo_rating e ON e.team_id = t.team_id "
              "ORDER BY t.team_name")
require(teams, "No ratings found. Run the pipeline first.")
names = teams["team_name"].tolist()
default = next((i for i, n in enumerate(names) if "Bayern" in n), 0)
team_name = st.selectbox("Team", names, index=default)
team_id = int(teams.loc[teams["team_name"] == team_name, "team_id"].iloc[0])
params = {"team": team_id}

history = query("""
    SELECT m.kickoff_utc, m.league_shortcut, m.season_start_year, e.rating_after AS rating
    FROM elo_rating e JOIN fact_match m ON m.match_id = e.match_id
    WHERE e.team_id = :team ORDER BY m.kickoff_utc, m.match_id
""", params)
seasons = query("""
    SELECT v.league_shortcut, v.season_start_year, v.position, v.played, v.won, v.drawn, v.lost,
           v.goals_for, v.goals_against, v.goal_diff, v.points, s.expected_points
    FROM v_season_table v
    LEFT JOIN sim_results s ON s.league_shortcut = v.league_shortcut AND s.season_start_year = v.season_start_year
                           AND s.team_id = v.team_id AND s.as_of_matchday = 0
    WHERE v.team_id = :team ORDER BY v.season_start_year DESC
""", params)
require(history)

peak = history.loc[history["rating"].idxmax()]
titles = int(((seasons["league_shortcut"] == "bl1") & (seasons["position"] == 1)).sum())
bl1_seasons = int((seasons["league_shortcut"] == "bl1").sum())
cols = st.columns(4)
cols[0].metric("Current Elo rating", f"{history['rating'].iloc[-1]:.0f}")
cols[1].metric("Peak rating", f"{peak['rating']:.0f}", f"on {peak['kickoff_utc']:%d %b %Y}", delta_color="off", delta_arrow="off")
cols[2].metric("Seasons in the 1. Bundesliga", bl1_seasons)
cols[3].metric("Titles in the 1. Bundesliga", titles)

fig = px.line(history, x="kickoff_utc", y="rating", title=f"Elo rating of {team_name} after every match",
              labels={"kickoff_utc": "", "rating": "Elo rating"})
fig.add_hline(y=1500, line_dash="dot", annotation_text="starting rating 1500")
st.plotly_chart(fig, width="stretch")

st.subheader("Every season")
seasons = seasons.assign(league=seasons["league_shortcut"].map(LEAGUES),
                         season=seasons["season_start_year"].map(season_label))
seasons["vs_expectation"] = seasons["points"] - seasons["expected_points"]
st.dataframe(
    seasons[["season", "league", "position", "played", "won", "drawn", "lost", "goals_for", "goals_against",
             "goal_diff", "points", "expected_points", "vs_expectation"]],
    hide_index=True, width="stretch",
    column_config={"position": "Pos", "played": "P", "won": "W", "drawn": "D", "lost": "L", "goals_for": "GF",
                   "goals_against": "GA", "goal_diff": "GD", "points": "Pts",
                   "expected_points": st.column_config.NumberColumn("Pre-season expectation", format="%.1f"),
                   "vs_expectation": st.column_config.NumberColumn("Points vs expectation", format="%+.1f")})
st.caption("Pre-season expectation: expected final points from the simulation before matchday 1. "
           "After a promotion or relegation it is less reliable, because ratings are not adjusted for league strength.")

st.subheader("Latest matches")
recent = query("""
    SELECT f.kickoff_utc::date AS date, f.season_start_year, f.matchday,
           CASE WHEN f.is_home THEN 'home' ELSE 'away' END AS venue,
           o.team_name AS opponent,
           CAST(f.goals_for AS text) || '-' || CAST(f.goals_against AS text) AS score,
           CASE f.points WHEN 3 THEN 'W' WHEN 1 THEN 'D' ELSE 'L' END AS result
    FROM fact_team_match f JOIN dim_team o ON o.team_id = f.opponent_id
    WHERE f.team_id = :team ORDER BY f.kickoff_utc DESC, f.match_id DESC LIMIT 10
""", params)
st.dataframe(recent.assign(season=recent["season_start_year"].map(season_label))
             [["date", "season", "matchday", "venue", "opponent", "score", "result"]],
             hide_index=True, width="stretch")
