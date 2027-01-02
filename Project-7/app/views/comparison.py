"""Page 4: Compare the 16 cities on hot days, rain, sunshine and PM2.5."""
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from app import queries
from app.common import get_filters
from app.db import run_query

MEASURES = {
    "hot_days_per_year": "Hot days per year (30 °C or more)",
    "frost_days_per_year": "Frost days per year (minimum below 0 °C)",
    "rain_mm_per_year": "Rain per year (mm)",
    "sunshine_hours_per_year": "Sunshine per year (hours)",
    "avg_pm25": "Average PM2.5 (ug/m3)",
}


def bar(data, column, city):
    """Horizontal bar chart of one measure for all cities, the chosen city in red."""
    figure = px.bar(data.sort_values(column), x=column, y="city_name", orientation="h",
                    labels={column: "", "city_name": ""}, title=MEASURES[column])
    names = data.sort_values(column)["city_name"]
    colours = ["#d62728" if name == city else "#8c8c8c" for name in names]
    figure.update_traces(marker_color=colours)
    figure.update_layout(height=430, margin={"t": 40, "b": 10})
    return figure


def render():
    """Draw the City comparison page."""
    f = get_filters()
    st.title("City comparison")
    st.caption(f"{f.year_from} to {f.year_to}. Values are yearly averages, so the length of "
               f"the period does not matter. {f.city} is highlighted in red.")
    data = run_query(queries.CITY_COMPARISON, {"year_from": f.year_from, "year_to": f.year_to})
    if data.empty:
        st.info("No data for this period.")
        return

    for left_column, right_column in (("hot_days_per_year", "frost_days_per_year"),
                                      ("rain_mm_per_year", "sunshine_hours_per_year")):
        left, right = st.columns(2)
        left.plotly_chart(bar(data, left_column, f.city), width="stretch")
        right.plotly_chart(bar(data, right_column, f.city), width="stretch")
    st.plotly_chart(bar(data, "avg_pm25", f.city), width="stretch")

    st.subheader("Radar: profile of chosen cities")
    st.caption("Each measure is scaled from 0 (lowest city) to 100 (highest city), "
               "so different units can share one chart.")
    chosen = st.multiselect("Cities", data["city_name"].tolist(), default=[f.city])
    scaled = data.set_index("city_name")[list(MEASURES)].astype(float)
    spread = (scaled.max() - scaled.min()).replace(0, 1)
    scaled = (scaled - scaled.min()) / spread * 100
    radar = go.Figure()
    labels = ["Hot days", "Frost days", "Rain", "Sunshine", "PM2.5"]
    for name in chosen:
        values = scaled.loc[name].tolist()
        radar.add_trace(go.Scatterpolar(r=values + values[:1], theta=labels + labels[:1],
                                        fill="toself", name=name))
    radar.update_layout(polar={"radialaxis": {"range": [0, 100]}}, height=450)
    st.plotly_chart(radar, width="stretch")

    st.subheader("Table")
    table = data.rename(columns={"city_name": "City", **MEASURES})
    st.dataframe(table, hide_index=True, width="stretch")
