"""Page 7: Data health: pipeline run log, data quality results, completeness heatmap."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import queries
from app.db import run_query
from src.analysis.queries import load_queries


def completeness_figure(data):
    """Heatmap of the share of hours present: one row per city, one column per month."""
    data = data.copy()
    data["month_start"] = pd.to_datetime(dict(year=data["year"], month=data["month"], day=1))
    table = data.pivot(index="city_name", columns="month_start", values="pct_present")
    figure = go.Figure(go.Heatmap(
        z=table.values, x=table.columns, y=list(table.index), colorscale="Blues",
        zmin=0, zmax=100, colorbar={"title": "% of hours"},
        hovertemplate="%{y} %{x|%b %Y}<br>%{z:.1f} %<extra></extra>"))
    figure.update_yaxes(autorange="reversed")
    figure.update_layout(height=460, margin={"t": 10})
    return figure


def render():
    """Draw the Data health page."""
    st.title("Data health")
    st.caption("What the pipeline did, whether the data passed its quality rules, and how "
               "complete the hourly air quality data is.")

    log = run_query(queries.RUN_LOG)
    st.subheader("Pipeline runs (etl_run_log)")
    if log.empty:
        st.info("The run log is empty. Run the pipeline first.")
    else:
        counts = log["status"].value_counts()
        one, two, three = st.columns(3)
        one.metric("Steps logged (latest 200)", len(log))
        two.metric("Failed steps", int(counts.get("FAILED", 0)))
        three.metric("Latest step", f"{log.iloc[0].pipeline_step}", log.iloc[0].status,
                     delta_color="off", delta_arrow="off")
        only_failed = st.checkbox("Show failed steps only")
        shown = log[log["status"] == "FAILED"] if only_failed else log
        st.dataframe(shown, hide_index=True, width="stretch", height=300)

    st.subheader("Data quality rules (dq_results)")
    st.caption("The latest result of every rule. An ERROR rule that fails stops the pipeline "
               "before the daily air table is built; a WARN rule is reported only.")
    dq = run_query(queries.DQ_LATEST)
    if dq.empty:
        st.info("No data quality results yet.")
    else:
        passed = int(dq["passed"].sum())
        one, two, three = st.columns(3)
        one.metric("Rules", len(dq))
        two.metric("Passing", passed)
        three.metric("Failing", len(dq) - passed)
        table = dq.assign(result=dq["passed"].map({True: "PASS", False: "FAIL"}))
        st.dataframe(table[["rule_name", "table_name", "severity", "result", "failed_rows",
                            "checked_at"]].sort_values(["result", "severity", "rule_name"],
                                                       ascending=[True, True, True]),
                     hide_index=True, width="stretch")

    st.subheader("Air quality completeness")
    st.caption("Share of hours per city and month with a value for at least one pollutant "
               "(SQL task 15). 100 % means no hour is missing.")
    completeness = run_query(load_queries()[15][1])
    if completeness.empty:
        st.info("No hourly data.")
    else:
        overall = 100 * completeness["hours_present"].sum() / completeness["expected_hours"].sum()
        st.metric("Hours present, all cities and months", f"{overall:.2f} %")
        st.plotly_chart(completeness_figure(completeness), width="stretch")
