"""Page 1: Overview with the headline numbers."""
import plotly.express as px
import streamlit as st

from app import queries
from app.common import get_filters
from app.db import run_query


def render():
    """Draw the Overview page."""
    f = get_filters()
    params = {"year_from": f.year_from, "year_to": f.year_to}
    st.title("Climate and Air Quality Germany")
    st.caption(f"16 state capitals, {f.year_from} to {f.year_to}. "
               "Change the years and the pollutant in the sidebar.")

    hottest = run_query(queries.HOTTEST_DAY, params)
    waves = run_query(queries.HEATWAVES)
    waves = waves[(waves["start_date"].map(lambda d: d.year) >= f.year_from)
                  & (waves["start_date"].map(lambda d: d.year) <= f.year_to)]
    ranking = run_query(queries.pollutant_by_city(f.column), params)

    one, two, three, four = st.columns(4)
    if not hottest.empty:
        row = hottest.iloc[0]
        one.metric("Hottest day", f"{row.temp_max_c:.1f} °C",
                   f"{row.city_name}, {row.date_key:%d %b %Y}",
                   delta_color="off", delta_arrow="off")
    two.metric("Heatwaves", f"{len(waves)}", "3+ days with a maximum of 30 °C or more",
               delta_color="off", delta_arrow="off")
    if not ranking.empty:
        cleanest, dirtiest = ranking.iloc[0], ranking.iloc[-1]
        three.metric(f"Cleanest city ({f.pollutant})", cleanest.city_name,
                     f"{cleanest.avg_value:.1f} {f.unit}", delta_color="off", delta_arrow="off")
        four.metric(f"Most polluted city ({f.pollutant})", dirtiest.city_name,
                    f"{dirtiest.avg_value:.1f} {f.unit}", delta_color="off", delta_arrow="off")

    left, right = st.columns(2)
    hot = run_query(queries.HOT_DAYS_PER_YEAR, params)
    with left:
        st.subheader("Hot days per year, all 16 cities")
        st.caption("A hot day has a maximum of at least 30 °C. The bars add up the 16 cities.")
        figure = px.bar(hot, x="year", y="hot_days", labels={"hot_days": "Hot days", "year": ""})
        figure.update_xaxes(type="category")
        st.plotly_chart(figure, width="stretch")
    with right:
        st.subheader(f"Average {f.pollutant} by city")
        st.caption(f"Mean of the daily values, {f.unit}. {f.guideline_text}.")
        figure = px.bar(ranking, x="avg_value", y="city_name", orientation="h",
                        labels={"avg_value": f"{f.pollutant} ({f.unit})", "city_name": ""})
        figure.add_vline(x=f.guideline, line_dash="dash", annotation_text="guideline")
        figure.update_yaxes(categoryorder="total ascending")
        st.plotly_chart(figure, width="stretch")
