import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from common import RESULT_COLORS, model_params, query, require, season_label

st.title("📋 Model Report Card")
st.caption("How good are the Elo predictions on seasons the model never saw? The parameters were fitted on the "
           "training seasons only; everything on this page that says 'test' uses later seasons.")

p = model_params()
if "brier_test" not in p:
    st.warning("No model results stored. Run the pipeline first.")
    st.stop()
train_first, train_last = int(p["train_first_season"]), int(p["train_last_season"])

st.subheader("Fitted parameters")
cols = st.columns(4)
cols[0].metric("K factor", f"{p['k']:.0f}")
cols[1].metric("Home bonus (Elo points)", f"{p['home_bonus']:.1f}")
cols[2].metric("Draw width", f"{p['draw_width']:.0f}")
cols[3].metric("Training seasons", f"{train_first}-{train_last}")

st.subheader("Brier score on the test seasons (lower is better)")
cols = st.columns(4)
cols[0].metric("Elo model", f"{p['brier_test']:.4f}")
cols[1].metric("Elo without goal multiplier", f"{p['brier_test_plain_elo']:.4f}")
cols[2].metric("Naive baseline", f"{p['brier_baseline_test']:.4f}")
cols[3].metric("Elo favourite won", f"{100 * p['favourite_won_share_test']:.1f}%")
st.caption("The baseline predicts the home/draw/away shares of the training seasons for every match. "
           "A multiclass Brier score of 0.667 is what a model that always says 1/3 each would get.")

st.subheader("By season")
by_season = query("""
    WITH shares AS (
        SELECT AVG((home_goals_ft > away_goals_ft)::int) AS s_home, AVG((home_goals_ft = away_goals_ft)::int) AS s_draw,
               AVG((home_goals_ft < away_goals_ft)::int) AS s_away
        FROM fact_match WHERE is_finished AND season_start_year <= :train_last
    )
    SELECT m.season_start_year AS season, COUNT(*) AS matches,
           ROUND(AVG(POWER(p.p_home - (m.home_goals_ft > m.away_goals_ft)::int, 2)
                   + POWER(p.p_draw - (m.home_goals_ft = m.away_goals_ft)::int, 2)
                   + POWER(p.p_away - (m.home_goals_ft < m.away_goals_ft)::int, 2))::numeric, 4) AS brier_elo,
           ROUND(AVG(POWER(s.s_home - (m.home_goals_ft > m.away_goals_ft)::int, 2)
                   + POWER(s.s_draw - (m.home_goals_ft = m.away_goals_ft)::int, 2)
                   + POWER(s.s_away - (m.home_goals_ft < m.away_goals_ft)::int, 2))::numeric, 4) AS brier_baseline
    FROM match_prediction p JOIN fact_match m ON m.match_id = p.match_id CROSS JOIN shares s
    WHERE m.is_finished AND m.season_start_year > :train_first
    GROUP BY m.season_start_year ORDER BY m.season_start_year
""", {"train_last": train_last, "train_first": train_first})
require(by_season)
by_season["set"] = by_season["season"].map(lambda s: "training" if s <= train_last else "test")
by_season["season_label"] = by_season["season"].map(season_label)
fig = px.bar(by_season.melt(id_vars=["season", "season_label", "set"], value_vars=["brier_elo", "brier_baseline"],
                            var_name="model", value_name="brier").replace(
                 {"brier_elo": "Elo model", "brier_baseline": "Naive baseline"}),
             x="season_label", y="brier", color="model", barmode="group", color_discrete_sequence=["#4C9BE8", "#9AA0A6"],
             labels={"season_label": "", "brier": "Brier score", "model": ""})
fig.update_yaxes(range=[0.5, 0.7])
fig.add_vline(x=train_last - train_first - 0.5, line_dash="dot", annotation_text="test seasons start")
fig.update_layout(height=450)
st.plotly_chart(fig, width="stretch")
st.dataframe(by_season[["season", "set", "matches", "brier_elo", "brier_baseline"]], hide_index=True, width="stretch")
st.caption("The first season (burn-in) is left out: all ratings start at 1500, so there is nothing to predict from.")

st.subheader("Calibration on the test seasons")
st.write("When the model says 60-70 percent, does it happen about 65 percent of the time? "
         "Points on the dotted diagonal mean perfect calibration.")
calibration = query("""
    WITH test AS (
        SELECT p.p_home, p.p_draw, p.p_away,
               (m.home_goals_ft > m.away_goals_ft)::int AS home_win,
               (m.home_goals_ft = m.away_goals_ft)::int AS draw,
               (m.home_goals_ft < m.away_goals_ft)::int AS away_win
        FROM match_prediction p JOIN fact_match m ON m.match_id = p.match_id
        WHERE m.season_start_year > :train_last AND m.is_finished
    ), long AS (
        SELECT 'Home win' AS outcome, p_home AS p, home_win AS hit FROM test
        UNION ALL SELECT 'Draw', p_draw, draw FROM test
        UNION ALL SELECT 'Away win', p_away, away_win FROM test
    )
    SELECT outcome, COUNT(*) AS matches,
           ROUND(100.0 * AVG(p), 1) AS predicted_pct, ROUND(100.0 * AVG(hit), 1) AS observed_pct
    FROM long GROUP BY outcome, LEAST(FLOOR(p * 10), 9)::int ORDER BY outcome, predicted_pct
""", {"train_last": train_last})
require(calibration, "No test seasons with predictions yet.")
fig = px.scatter(calibration, x="predicted_pct", y="observed_pct", color="outcome", size="matches",
                 color_discrete_map=RESULT_COLORS, size_max=28,
                 labels={"predicted_pct": "Predicted probability (%)", "observed_pct": "Observed frequency (%)",
                         "outcome": ""})
fig.add_trace(go.Scatter(x=[0, 100], y=[0, 100], mode="lines", line=dict(dash="dot", color="grey"),
                         name="perfect calibration"))
fig.update_xaxes(range=[0, 100])
fig.update_yaxes(range=[0, 100])
fig.update_layout(height=620)
st.plotly_chart(fig, width="stretch")
st.caption("The size of a dot is the number of matches in that probability band. "
           "Draw probabilities hardly vary between matches, so all draw points sit close together.")
