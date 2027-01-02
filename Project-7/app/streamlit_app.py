"""Climate and Air Quality Germany: Streamlit app. Reads the PostgreSQL database only.

Run from the Project-7 folder:
    python -m streamlit run app/streamlit_app.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # so "src" and "app" import

import streamlit as st                      # noqa: E402

from app import queries                     # noqa: E402
from app.common import FOOTER, POLLUTANTS   # noqa: E402
from app.db import run_query                # noqa: E402
from app.views import (air, comparison, health, heatwave_calendar,   # noqa: E402
                       overview, relationship, stripes)

st.set_page_config(page_title="Climate and Air Quality Germany", layout="wide")

try:
    cities = run_query(queries.CITIES)["city_name"].tolist()
    span = run_query(queries.YEAR_RANGE).iloc[0]
except Exception as error:                  # database not running or not filled
    st.error("The database could not be read. Start PostgreSQL, check DATABASE_URL in .env "
             "and run the pipeline first.")
    st.caption(str(error)[:300])
    st.stop()

first_year, last_year = int(span.first_year), int(span.last_year)
st.sidebar.header("Filters")
st.sidebar.selectbox("City", cities, index=cities.index("Berlin") if "Berlin" in cities else 0,
                     key="city", help="Used by the city pages.")
if first_year < last_year:
    st.sidebar.slider("Years", first_year, last_year, (first_year, last_year), key="years")
else:
    st.session_state["years"] = (first_year, last_year)
    st.sidebar.write(f"Year: {first_year}")
st.sidebar.selectbox("Pollutant", list(POLLUTANTS), index=1, key="pollutant")

page = st.navigation([
    st.Page(overview.render, title="Overview", url_path="overview", default=True),
    st.Page(heatwave_calendar.render, title="Heatwave Calendar", url_path="heatwave-calendar"),
    st.Page(stripes.render, title="Warming stripes", url_path="stripes"),
    st.Page(comparison.render, title="City comparison", url_path="comparison"),
    st.Page(air.render, title="Air quality", url_path="air"),
    st.Page(relationship.render, title="Weather vs pollution", url_path="weather-vs-pollution"),
    st.Page(health.render, title="Data health", url_path="data-health"),
])
page.run()

st.divider()
st.caption(FOOTER)
