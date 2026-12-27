import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import plotly.express as px
import streamlit as st

from common import league_and_season_pickers, query, require

st.title("🏆 Title Race")
st.caption("How the simulated chances changed from matchday to matchday. Every point on a line comes from 10,000 "
           "simulated seasons with the ratings of that matchday.")

league, season = league_and_season_pickers()
metric_label = st.radio("Chance of", ["Winning the league", "Finishing in the top 4", "Direct relegation"],
                        horizontal=True)
column = {"Winning the league": "p_title", "Finishing in the top 4": "p_top4",
          "Direct relegation": "p_relegation"}[metric_label]

curve = query(f"""
    SELECT s.as_of_matchday AS matchday, d.team_name AS team, 100 * s.{column} AS chance
    FROM sim_results s JOIN dim_team d ON d.team_id = s.team_id
    WHERE s.league_shortcut = :league AND s.season_start_year = :season
    ORDER BY s.as_of_matchday
""", {"league": league, "season": season})
require(curve, "No simulation stored for this league and season. Run the pipeline.")
contenders = curve.groupby("team")["chance"].max()
contenders = contenders[contenders >= 5].index
fig = px.line(curve[curve["team"].isin(contenders)], x="matchday", y="chance", color="team",
              color_discrete_sequence=px.colors.qualitative.Bold,
              labels={"matchday": "After matchday (0 = before the season)", "chance": "Chance (%)", "team": ""},
              title=f"{metric_label}: teams that reached at least 5 percent at some point")
fig.update_yaxes(range=[0, 100])
fig.update_layout(height=480)
st.plotly_chart(fig, width="stretch")

st.subheader("Pre-season expectation against reality")
luck = query("""
    SELECT v.position AS final_position, d.team_name AS team, s.expected_points, v.points AS actual_points,
           v.points - s.expected_points AS difference
    FROM v_season_table v
    JOIN dim_team d ON d.team_id = v.team_id
    JOIN sim_results s ON s.league_shortcut = v.league_shortcut AND s.season_start_year = v.season_start_year
                      AND s.team_id = v.team_id AND s.as_of_matchday = 0
    WHERE v.league_shortcut = :league AND v.season_start_year = :season
    ORDER BY v.position, d.team_name
""", {"league": league, "season": season})
st.dataframe(luck, hide_index=True, width="stretch",
             column_config={"final_position": "Final pos", "team": "Team",
                            "expected_points": st.column_config.NumberColumn("Expected before season", format="%.1f"),
                            "actual_points": "Actual points",
                            "difference": st.column_config.NumberColumn("Difference", format="%+.1f")})
st.caption("A large positive difference is a team that beat the ratings (lucky or simply better than rated). "
           "In the first season of the data (2010/11) every team starts with the same rating, so the expectation is equal for all.")
