import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st

from common import query, require

st.title("🩺 Data Health")
st.caption("What the pipeline did, which data-quality rules passed and how big every table is.")

runs = query("""
    SELECT run_id, pipeline_step AS run, started_at, finished_at, status, rows_loaded, error_message
    FROM etl_run_log WHERE pipeline_step LIKE 'pipeline%' ORDER BY run_id DESC LIMIT 5
""")
if runs.empty:
    st.info("No full pipeline run has been recorded yet. Showing individual steps below.")
else:
    last = runs.iloc[0]
    cols = st.columns(3)
    cols[0].metric("Latest pipeline run", str(last["run"]).replace("pipeline_", ""))
    cols[1].metric("Status", last["status"])
    cols[2].metric("Finished", f"{last['finished_at']:%Y-%m-%d %H:%M}" if last["finished_at"] == last["finished_at"] else "running")
    st.dataframe(runs.drop(columns="run_id"), hide_index=True, width="stretch")

st.subheader("Steps of the latest runs")
steps = query("""
    SELECT run_id, pipeline_step AS step, status, rows_extracted, rows_loaded,
           ROUND(EXTRACT(EPOCH FROM (finished_at - started_at))::numeric, 1) AS seconds, error_message
    FROM etl_run_log WHERE pipeline_step NOT LIKE 'pipeline%' ORDER BY run_id DESC LIMIT 25
""")
require(steps, "The run log is empty.")
st.dataframe(steps, hide_index=True, width="stretch")

st.subheader("Data-quality rules (latest result of each rule)")
rules = query("""
    SELECT DISTINCT ON (rule_name) rule_name, table_name, severity, passed, failed_rows, checked_at
    FROM dq_results ORDER BY rule_name, check_id DESC
""")
require(rules, "No data-quality results yet.")
rules = rules.sort_values(["passed", "severity", "rule_name"], ascending=[True, True, True])
errors_failing = int(((~rules["passed"]) & (rules["severity"] == "ERROR")).sum())
warns_failing = int(((~rules["passed"]) & (rules["severity"] == "WARN")).sum())
cols = st.columns(3)
cols[0].metric("Rules", len(rules))
cols[1].metric("ERROR rules failing (gate closed)", errors_failing)
cols[2].metric("WARN rules failing (known gaps)", warns_failing)
st.dataframe(rules.assign(result=rules["passed"].map({True: "PASS", False: "FAIL"}))
             [["rule_name", "table_name", "severity", "result", "failed_rows", "checked_at"]],
             hide_index=True, width="stretch", height=min(40 + 35 * len(rules), 760))
st.caption("A failing ERROR rule stops the pipeline before any model table is touched. "
           "WARN rules document known gaps in the source data, for example goals without a minute.")

st.subheader("Table sizes")
sizes = query("""
    SELECT 'dim_league' AS table_name, COUNT(*) AS n_rows FROM dim_league
    UNION ALL SELECT 'dim_team', COUNT(*) FROM dim_team
    UNION ALL SELECT 'dim_venue', COUNT(*) FROM dim_venue
    UNION ALL SELECT 'fact_match', COUNT(*) FROM fact_match
    UNION ALL SELECT 'fact_goal', COUNT(*) FROM fact_goal
    UNION ALL SELECT 'table_validation', COUNT(*) FROM table_validation
    UNION ALL SELECT 'elo_rating', COUNT(*) FROM elo_rating
    UNION ALL SELECT 'match_prediction', COUNT(*) FROM match_prediction
    UNION ALL SELECT 'sim_results', COUNT(*) FROM sim_results
    UNION ALL SELECT 'etl_run_log', COUNT(*) FROM etl_run_log
    UNION ALL SELECT 'dq_results', COUNT(*) FROM dq_results
""")
st.dataframe(sizes, hide_index=True, width="stretch")

st.subheader("Documented differences to the official tables")
exceptions = query("""
    SELECT v.league_shortcut AS league, v.season_start_year AS season, t.team_name AS team,
           v.official_points, v.computed_points, v.points_diff, v.explanation
    FROM table_validation v JOIN dim_team t ON t.team_id = v.team_id
    WHERE v.points_diff <> 0 ORDER BY v.season_start_year, v.league_shortcut, t.team_name
""")
if exceptions.empty:
    st.success("The tables rebuilt from the matches equal the official tables for every team and season.")
else:
    st.dataframe(exceptions, hide_index=True, width="stretch")
