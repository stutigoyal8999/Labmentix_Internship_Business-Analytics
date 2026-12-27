import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import plotly.express as px
import streamlit as st

from common import LEAGUES, RESULT_COLORS, query, require, season_label

st.title("🏟️ Home Advantage Lab")
st.caption("How big is home advantage, what happened without fans, and does the Elo model still capture it?")

league = st.radio("League", list(LEAGUES), format_func=LEAGUES.get, horizontal=True)
tab_seasons, tab_ghost, tab_model = st.tabs(["Season by season", "Ghost games", "Does the model keep up?"])

with tab_seasons:
    rates = query("""
        SELECT season_start_year AS season, COUNT(*) AS matches,
               ROUND(100.0 * COUNT(*) FILTER (WHERE home_goals_ft > away_goals_ft) / COUNT(*), 1) AS home_win,
               ROUND(100.0 * COUNT(*) FILTER (WHERE home_goals_ft = away_goals_ft) / COUNT(*), 1) AS draw,
               ROUND(100.0 * COUNT(*) FILTER (WHERE home_goals_ft < away_goals_ft) / COUNT(*), 1) AS away_win,
               ROUND(AVG(home_goals_ft - away_goals_ft), 2) AS avg_home_goal_diff
        FROM fact_match
        WHERE league_shortcut = :league AND is_finished AND home_goals_ft IS NOT NULL AND away_goals_ft IS NOT NULL
        GROUP BY season_start_year ORDER BY season_start_year
    """, {"league": league})
    require(rates)
    rates["season_label"] = rates["season"].map(season_label)
    long = rates.melt(id_vars=["season", "season_label"], value_vars=["home_win", "draw", "away_win"],
                      var_name="result", value_name="percent")
    long["result"] = long["result"].map({"home_win": "Home win", "draw": "Draw", "away_win": "Away win"})
    fig = px.line(long, x="season_label", y="percent", color="result", markers=True, color_discrete_map=RESULT_COLORS,
                  labels={"season_label": "", "percent": "% of matches", "result": ""},
                  title="Share of home wins, draws and away wins")
    st.plotly_chart(fig, width="stretch")
    lowest = rates.loc[rates["home_win"].idxmin()]
    highest = rates.loc[rates["home_win"].idxmax()]
    cols = st.columns(3)
    cols[0].metric("Average home win rate", f"{rates['home_win'].mean():.1f}%")
    cols[1].metric("Highest", f"{highest['home_win']:.1f}%", season_label(highest["season"]), delta_color="off", delta_arrow="off")
    cols[2].metric("Lowest", f"{lowest['home_win']:.1f}%", season_label(lowest["season"]), delta_color="off", delta_arrow="off")
    st.dataframe(rates.drop(columns="season_label"), hide_index=True, width="stretch")

with tab_ghost:
    st.write("Attendance is missing for most matches, so the periods below are defined by calendar date: "
             "restart without fans on 16 May 2020, fans back from July 2021. The dates are approximations "
             "from public events, not data from the API.")
    ghost = query("""
        SELECT CASE WHEN kickoff_utc < '2020-03-01' THEN '1 Before COVID (until Feb 2020)'
                    WHEN kickoff_utc < '2020-05-16' THEN '2 Transition (Mar to mid May 2020)'
                    WHEN kickoff_utc < '2021-07-01' THEN '3 Mostly empty stadiums (to Jun 2021)'
                    ELSE '4 Fans back (from Jul 2021)' END AS period,
               COUNT(*) AS matches,
               ROUND(100.0 * COUNT(*) FILTER (WHERE home_goals_ft > away_goals_ft) / COUNT(*), 1) AS home_win,
               ROUND(100.0 * COUNT(*) FILTER (WHERE home_goals_ft = away_goals_ft) / COUNT(*), 1) AS draw,
               ROUND(100.0 * COUNT(*) FILTER (WHERE home_goals_ft < away_goals_ft) / COUNT(*), 1) AS away_win,
               ROUND(AVG(home_goals_ft - away_goals_ft), 2) AS avg_home_goal_diff
        FROM fact_match
        WHERE league_shortcut = :league AND is_finished AND home_goals_ft IS NOT NULL AND away_goals_ft IS NOT NULL
        GROUP BY 1 ORDER BY 1
    """, {"league": league})
    require(ghost)
    fig = px.bar(ghost.melt(id_vars="period", value_vars=["home_win", "draw", "away_win"], var_name="result",
                            value_name="percent").replace({"home_win": "Home win", "draw": "Draw", "away_win": "Away win"}),
                 x="period", y="percent", color="result", barmode="group", color_discrete_map=RESULT_COLORS,
                 labels={"period": "", "percent": "% of matches", "result": ""})
    st.plotly_chart(fig, width="stretch")
    st.dataframe(ghost, hide_index=True, width="stretch")
    st.caption("Small periods (such as the transition) contain few matches, so their percentages move a lot.")

with tab_model:
    drift = query("""
        SELECT m.season_start_year AS season,
               ROUND(100.0 * AVG((m.home_goals_ft > m.away_goals_ft)::int), 1) AS actual_home_win,
               ROUND(100.0 * AVG(p.p_home), 1)                                 AS predicted_home_win,
               ROUND(100.0 * AVG((m.home_goals_ft < m.away_goals_ft)::int), 1) AS actual_away_win,
               ROUND(100.0 * AVG(p.p_away), 1)                                 AS predicted_away_win
        FROM match_prediction p JOIN fact_match m ON m.match_id = p.match_id
        WHERE m.league_shortcut = :league AND m.is_finished
        GROUP BY m.season_start_year ORDER BY m.season_start_year
    """, {"league": league})
    require(drift, "No predictions stored. Run the pipeline.")
    drift["season_label"] = drift["season"].map(season_label)
    fig = px.line(drift.melt(id_vars=["season", "season_label"],
                             value_vars=["actual_home_win", "predicted_home_win"], var_name="series", value_name="percent")
                  .replace({"actual_home_win": "Actual home wins", "predicted_home_win": "Model: average P(home win)"}),
                  x="season_label", y="percent", color="series", markers=True, color_discrete_sequence=["#4C9BE8", "#9AA0A6"],
                  labels={"season_label": "", "percent": "%", "series": ""},
                  title="Home wins: reality against the average prediction")
    st.plotly_chart(fig, width="stretch")
    params = query("SELECT param_name, param_value FROM elo_params WHERE param_name IN "
                   "('home_bonus', 'train_last_season')")
    values = dict(zip(params["param_name"], params["param_value"].astype(float)))
    if values:
        st.caption(f"The home bonus of {values.get('home_bonus', float('nan')):.1f} Elo points was fitted on the seasons "
                   f"up to {int(values.get('train_last_season', 0))}. If the lines drift apart in later seasons, "
                   "home advantage has changed since the fit.")
    st.dataframe(drift.drop(columns="season_label"), hide_index=True, width="stretch")
