"""Page 2: Heatwave Calendar for one city."""
import streamlit as st

from app import queries
from app.charts import calendar_figure, heatwave_days
from app.common import get_filters
from app.db import run_query


def render():
    """Draw the Heatwave Calendar page."""
    f = get_filters()
    st.title(f"Heatwave calendar: {f.city}")
    st.caption("A heatwave is a run of at least 3 consecutive days with a maximum of 30 °C "
               "or more. Heatwave days have a black outline. Change the city in the sidebar.")

    waves = run_query(queries.HEATWAVES)
    waves = waves[(waves["city_name"] == f.city)
                  & (waves["start_date"].map(lambda d: d.year) >= f.year_from)
                  & (waves["start_date"].map(lambda d: d.year) <= f.year_to)]

    one, two, three = st.columns(3)
    one.metric("Heatwaves in the chosen years", len(waves))
    if waves.empty:
        two.metric("Longest heatwave", "none")
        three.metric("Highest peak", "none")
    else:
        longest = waves.loc[waves["length_days"].idxmax()]
        peak = waves.loc[waves["peak_temp_c"].idxmax()]
        two.metric("Longest heatwave", f"{int(longest.length_days)} days",
                   f"from {longest.start_date:%d %b %Y}", delta_color="off", delta_arrow="off")
        three.metric("Highest peak", f"{float(peak.peak_temp_c):.1f} °C",
                     f"on {peak.start_date:%d %b %Y} wave", delta_color="off", delta_arrow="off")

    years = list(range(f.year_from, f.year_to + 1))
    year = st.selectbox("Calendar year", years, index=len(years) - 1)
    daily = run_query(queries.CITY_DAILY_MAX, {"city": f.city, "year": int(year)})
    if daily.empty:
        st.info("No weather data for this city and year.")
    else:
        st.plotly_chart(calendar_figure(daily, int(year), heatwave_days(waves)),
                        width="stretch")

    st.subheader("All heatwaves")
    table = waves.drop(columns="city_name").rename(columns={
        "start_date": "Start", "end_date": "End", "length_days": "Days",
        "peak_temp_c": "Peak max (°C)"})
    st.dataframe(table, hide_index=True, width="stretch")
    st.download_button("Download as CSV", table.to_csv(index=False).encode("utf-8"),
                       file_name=f"heatwaves_{f.city}.csv", mime="text/csv")
