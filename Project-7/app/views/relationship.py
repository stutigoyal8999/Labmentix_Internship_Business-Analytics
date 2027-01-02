"""Page 6: Weather against pollution, with a regression line and day filters."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import queries
from app.common import get_filters
from app.db import run_query


def render():
    """Draw the Weather vs pollution page."""
    f = get_filters()
    st.title("Weather against pollution")
    st.caption(f"{f.city}, {f.pollutant}, {f.year_from} to {f.year_to}. One dot is one day.")
    left, middle, right = st.columns(3)
    x_label = left.selectbox("Weather variable (x axis)", list(queries.WEATHER_VARIABLES))
    day_type = middle.radio("Days", list(queries.DAY_TYPES), horizontal=False)
    wind_min, wind_max = right.slider("Maximum wind range (km/h)", 0, 150, (0, 150))

    x_column = queries.WEATHER_VARIABLES[x_label]
    day_clause = queries.DAY_TYPES[day_type]
    params = {"city": f.city, "year_from": f.year_from, "year_to": f.year_to,
              "wind_min": wind_min, "wind_max": wind_max}
    points = run_query(queries.scatter_points(x_column, f.column, day_clause), params)
    stats = run_query(queries.scatter_stats(x_column, f.column, day_clause), params).iloc[0]
    if points.empty:
        st.info("No days match these filters.")
        return

    one, two, three, four = st.columns(4)
    one.metric("Days", int(stats.n))
    two.metric("Correlation", "n/a" if pd.isna(stats.correlation) else f"{stats.correlation:+.2f}")
    three.metric("R²", "n/a" if pd.isna(stats.r_squared) else f"{stats.r_squared:.2f}")
    four.metric("Slope", "n/a" if pd.isna(stats.slope)
                else f"{stats.slope:+.3f} {f.unit} per unit")

    figure = go.Figure(go.Scattergl(x=points["x"], y=points["y"], mode="markers",
                                    marker={"size": 5, "opacity": 0.35, "color": "#1f77b4"},
                                    name="Day", customdata=points["date_key"],
                                    hovertemplate="%{customdata}<br>x %{x:.1f}, y %{y:.1f}"
                                                  "<extra></extra>"))
    if pd.notna(stats.slope) and points["x"].nunique() > 1:
        x_range = [points["x"].min(), points["x"].max()]
        figure.add_trace(go.Scatter(
            x=x_range, y=[stats.intercept + stats.slope * x for x in x_range], mode="lines",
            line={"color": "#d62728", "width": 3}, name="Regression line"))
    figure.update_xaxes(title=x_label)
    figure.update_yaxes(title=f"{f.pollutant} ({f.unit})")
    figure.update_layout(height=480, margin={"t": 10}, legend={"orientation": "h"})
    st.plotly_chart(figure, width="stretch")
    st.caption("The line is a least-squares fit calculated in SQL (REGR_SLOPE, REGR_INTERCEPT). "
               "A correlation does not show that one thing causes the other: wind and rain also "
               "change with the season, and so do pollutant levels.")
