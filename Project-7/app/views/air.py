"""Page 5: Air quality over time, with the guideline, and the days above it."""
import plotly.graph_objects as go
import streamlit as st

from app import queries
from app.common import get_filters
from app.db import run_query


def render():
    """Draw the Air quality page."""
    f = get_filters()
    st.title("Air quality")
    st.caption(f"{f.city}, {f.pollutant}, {f.year_from} to {f.year_to}. {f.guideline_text} "
               f"{f.unit}. Values come from the CAMS European air quality reanalysis "
               "(about 11 km grid) via Open-Meteo: modelled, not measured at stations.")
    params = {"city": f.city, "year_from": f.year_from, "year_to": f.year_to}
    series = run_query(queries.air_series(f.column), params)
    series = series.dropna(subset=["value"])
    if series.empty:
        st.info("No values for this city, pollutant and period.")
        return
    series["rolling"] = series["value"].rolling(30, min_periods=20).mean()

    guide = {**params, "guideline": f.guideline}
    by_year = run_query(queries.days_above_by_year(f.column), guide)
    by_city = run_query(queries.days_above_by_city(f.column),
                        {"year_from": f.year_from, "year_to": f.year_to, "guideline": f.guideline})
    above = int(by_year["days_above"].sum())
    with_data = int(by_year["days_with_data"].sum())
    one, two, three = st.columns(3)
    one.metric("Days above the guideline", above)
    two.metric("Share of days", f"{100 * above / with_data:.1f} %" if with_data else "n/a")
    three.metric("Highest daily value", f"{series['value'].max():.1f} {f.unit}")

    figure = go.Figure()
    figure.add_trace(go.Scatter(x=series["date_key"], y=series["value"], mode="lines",
                                name="Daily value", line={"width": 1, "color": "#b0b0b0"}))
    figure.add_trace(go.Scatter(x=series["date_key"], y=series["rolling"], mode="lines",
                                name="30-day mean", line={"width": 2, "color": "#1f77b4"}))
    figure.add_hline(y=f.guideline, line_dash="dash", line_color="#d62728",
                     annotation_text=f"guideline {f.guideline}")
    figure.update_yaxes(title=f"{f.pollutant} ({f.unit})")
    figure.update_layout(height=380, margin={"t": 10}, legend={"orientation": "h"})
    st.plotly_chart(figure, width="stretch")

    left, right = st.columns(2)
    with left:
        st.subheader(f"Days above the guideline per year, {f.city}")
        bars = go.Figure(go.Bar(x=by_year["year"].astype(str), y=by_year["days_above"],
                                marker_color="#d62728"))
        bars.update_layout(height=320, margin={"t": 10})
        st.plotly_chart(bars, width="stretch")
    with right:
        st.subheader("Days above the guideline, all cities")
        ranked = by_city.sort_values("days_above")
        bars = go.Figure(go.Bar(x=ranked["days_above"], y=ranked["city_name"], orientation="h",
                                marker_color=["#d62728" if c == f.city else "#8c8c8c"
                                              for c in ranked["city_name"]]))
        bars.update_layout(height=420, margin={"t": 10})
        st.plotly_chart(bars, width="stretch")
