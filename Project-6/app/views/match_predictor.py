import sys
from math import exp, factorial
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

from common import max_matchday, model_params, query, require, season_label, seasons_of

st.title("🎯 Match Predictor")
st.caption("Pick two teams and a point in time. The ratings of that moment give win, draw and loss probabilities "
           "(Elo model) and a scoreline heatmap (Poisson goals).")

params = model_params()
if "home_bonus" not in params:
    st.warning("The Elo parameters are missing. Run the pipeline first.")
    st.stop()

picker = st.columns([1, 2])
season = int(picker[0].selectbox("Ratings as of the end of", seasons_of("bl1"), format_func=season_label))
matchday = picker[1].slider("matchday", 0, max_matchday("bl1", season), max_matchday("bl1", season))
ratings = query("""
    WITH in_season AS (
        SELECT home_team_id AS team_id FROM fact_match WHERE season_start_year = :season
        UNION SELECT away_team_id FROM fact_match WHERE season_start_year = :season
    )
    SELECT DISTINCT ON (e.team_id) e.team_id, t.team_name, m.league_shortcut, e.rating_after AS rating
    FROM elo_rating e
    JOIN fact_match m ON m.match_id = e.match_id
    JOIN dim_team t ON t.team_id = e.team_id
    WHERE e.team_id IN (SELECT team_id FROM in_season)
      AND (m.season_start_year < :season OR (m.season_start_year = :season AND m.matchday <= :matchday))
    ORDER BY e.team_id, m.kickoff_utc DESC, m.match_id DESC
""", {"season": season, "matchday": matchday})
require(ratings)
ratings = ratings.sort_values("rating", ascending=False).reset_index(drop=True)
labels = [f"{r.team_name} ({r.rating:.0f})" for r in ratings.itertuples()]

teams = st.columns(2)
home_label = teams[0].selectbox("Home team", labels, index=0)
away_label = teams[1].selectbox("Away team", labels, index=min(1, len(labels) - 1))
home, away = ratings.iloc[labels.index(home_label)], ratings.iloc[labels.index(away_label)]
if home["team_id"] == away["team_id"]:
    st.info("Choose two different teams.")
    st.stop()


def logistic(x):
    return 1.0 / (1.0 + 10.0 ** (-x / 400.0))


diff = home["rating"] + params["home_bonus"] - away["rating"]
elo_home, elo_away = logistic(diff - params["draw_width"]), logistic(-diff - params["draw_width"])
elo = {"Home win": elo_home, "Draw": 1 - elo_home - elo_away, "Away win": elo_away}

st.subheader(f"{home['team_name']} vs {away['team_name']}")
st.caption(f"Rating difference including the home bonus of {params['home_bonus']:.1f} points: {diff:+.0f}")
cols = st.columns(3)
for column, (label, value) in zip(cols, elo.items()):
    column.metric(f"{label} (Elo model)", f"{100 * value:.1f}%")

goal_keys = ["goal_a_home", "goal_b_home", "goal_a_away", "goal_b_away"]
if not all(k in params for k in goal_keys):
    st.info("The goal model is not stored yet. Run `python -m src.models.run_sim` to see the scoreline heatmap.")
    st.stop()

lam_home = exp(params["goal_a_home"] + params["goal_b_home"] * diff / 400)
lam_away = exp(params["goal_a_away"] + params["goal_b_away"] * diff / 400)
MAX_GOALS = 10
pmf = lambda lam: np.array([exp(-lam) * lam ** k / factorial(k) for k in range(MAX_GOALS + 1)])
grid = np.outer(pmf(lam_home), pmf(lam_away))                      # rows: home goals, columns: away goals
poisson = {"Home win": float(np.tril(grid, -1).sum()), "Draw": float(np.trace(grid)),
           "Away win": float(np.triu(grid, 1).sum())}
best = np.unravel_index(np.argmax(grid), grid.shape)

cols = st.columns(4)
for column, (label, value) in zip(cols, poisson.items()):
    column.metric(f"{label} (Poisson goals)", f"{100 * value:.1f}%")
cols[3].metric("Most likely score", f"{best[0]}-{best[1]}", f"{100 * grid[best]:.1f}% likely", delta_color="off", delta_arrow="off")
st.caption(f"Expected goals: {home['team_name']} {lam_home:.2f}, {away['team_name']} {lam_away:.2f}. "
           "The two models are fitted separately, so their probabilities differ slightly.")

shown = 7
fig = px.imshow(100 * grid[:shown, :shown], text_auto=".1f", color_continuous_scale="Blues", aspect="equal",
                x=[str(g) for g in range(shown)], y=[str(g) for g in range(shown)],
                labels={"x": f"Goals {away['team_name']}", "y": f"Goals {home['team_name']}", "color": "%"},
                title="Probability of each scoreline (%)")
fig.update_xaxes(side="top", dtick=1)
fig.update_yaxes(dtick=1)
fig.update_layout(height=560)
left, right = st.columns([3, 2])
left.plotly_chart(fig, width="stretch")
top5 = sorted(((grid[i, j], i, j) for i in range(shown) for j in range(shown)), reverse=True)[:5]
right.markdown("**Five most likely scorelines**")
right.dataframe(pd.DataFrame({"score": [f"{i}-{j}" for _, i, j in top5],
                              "probability": [f"{100 * p:.1f}%" for p, _, _ in top5]}),
                hide_index=True, width="stretch")
right.caption("Rows of the heatmap are the goals of the home team, columns the goals of the away team. "
              f"These five scorelines together cover {100 * sum(p for p, _, _ in top5):.0f}% of all outcomes: "
              "even the most likely result is far from certain.")
