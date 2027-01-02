"""Page 3: Warming stripes from annual mean anomalies."""
import plotly.graph_objects as go
import streamlit as st

from app import queries
from app.common import get_filters
from app.db import run_query


def anomalies():
    """Annual mean temperature minus the city's mean over ALL loaded years."""
    data = run_query(queries.ANNUAL_MEANS)
    baseline = data.groupby("city_name")["annual_mean_c"].transform("mean")
    data["anomaly_c"] = data["annual_mean_c"] - baseline
    return data


def stripes_figure(data, rows, height):
    """One coloured cell per year. Blue = cooler than the city's average, red = warmer."""
    limit = max(1.0, float(data["anomaly_c"].abs().max()))
    table = data.pivot(index="city_name", columns="year", values="anomaly_c").reindex(rows)
    figure = go.Figure(go.Heatmap(
        z=table.values, x=[str(y) for y in table.columns], y=list(table.index),
        colorscale="RdBu_r", zmid=0, zmin=-limit, zmax=limit, xgap=0,
        ygap=0 if len(rows) == 1 else 2,
        hovertemplate="%{y} %{x}<br>%{z:+.2f} °C<extra></extra>",
        colorbar={"title": "°C vs average"}))
    figure.update_yaxes(visible=len(rows) > 1, autorange="reversed")
    figure.update_layout(height=height, margin={"t": 10, "b": 10})
    return figure


def render():
    """Draw the Warming stripes page."""
    f = get_filters()
    st.title("Warming stripes")
    st.caption("Each stripe is one year. The colour shows the annual mean temperature compared "
               "with the city's average over all loaded years (blue = cooler, red = warmer).")
    data = anomalies()
    data = data[(data["year"] >= f.year_from) & (data["year"] <= f.year_to)]
    city = data[data["city_name"] == f.city]
    if city.empty:
        st.info("No data for this city and period.")
        return
    st.plotly_chart(stripes_figure(city, [f.city], 160), width="stretch")

    trend = run_query(queries.TREND)
    row = trend[trend["city_name"] == f.city].iloc[0]
    one, two, three = st.columns(3)
    one.metric("Trend (all years)", f"{row.slope_c_per_decade:+.2f} °C per decade")
    two.metric("Fit of the straight line (R²)", f"{row.r_squared:.2f}")
    three.metric("Warmest year in range", str(int(city.loc[city["anomaly_c"].idxmax(), "year"])))
    st.warning(f"**Only {int(row.years)} years.** A handful of annual means cannot separate "
               "a long-term "
               "trend from natural year-to-year variability, and climate statements normally "
               "need 30 years or more. Read these stripes as a description of the loaded years, "
               "not as evidence of climate change.")

    left, right = st.columns(2)
    with left:
        st.subheader("Annual mean temperature")
        bars = go.Figure(go.Scatter(x=city["year"].astype(str), y=city["annual_mean_c"].round(2),
                                    mode="lines+markers", line={"color": "#888"}))
        bars.update_yaxes(title="°C")
        bars.update_layout(height=300, margin={"t": 10})
        st.plotly_chart(bars, width="stretch")
    with right:
        st.subheader("All 16 cities")
        order = data.groupby("city_name")["anomaly_c"].mean().sort_index().index.tolist()
        st.plotly_chart(stripes_figure(data, order, 420), width="stretch")
