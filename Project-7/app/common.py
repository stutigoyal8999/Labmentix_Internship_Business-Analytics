"""Shared settings and the sidebar filters of the app."""
from typing import NamedTuple

import streamlit as st

# label -> (column in fact_air_daily, unit, guideline value, guideline text)
POLLUTANTS = {
    "PM10": ("pm10_mean", "ug/m3", 45, "WHO 24-hour guideline 45"),
    "PM2.5": ("pm25_mean", "ug/m3", 15, "WHO 24-hour guideline 15"),
    "NO2": ("no2_mean", "ug/m3", 25, "WHO 24-hour guideline 25"),
    "Ozone (max 8-hour mean)": ("o3_max8h", "ug/m3", 100, "WHO peak-season guideline 100"),
}

FOOTER = ("Source: Open-Meteo.com. Weather and air quality data are licensed CC BY 4.0. "
          "Air quality: CAMS European air quality reanalysis (Copernicus Atmosphere Monitoring "
          "Service) via Open-Meteo. Values are modelled, not station measurements.")


class Filters(NamedTuple):
    """The three filters of the sidebar."""

    city: str
    year_from: int
    year_to: int
    pollutant: str

    @property
    def column(self):
        """Database column of the selected pollutant."""
        return POLLUTANTS[self.pollutant][0]

    @property
    def unit(self):
        """Unit of the selected pollutant."""
        return POLLUTANTS[self.pollutant][1]

    @property
    def guideline(self):
        """WHO guideline value of the selected pollutant."""
        return POLLUTANTS[self.pollutant][2]

    @property
    def guideline_text(self):
        """Sentence that describes the guideline value."""
        return POLLUTANTS[self.pollutant][3]


def get_filters():
    """Read the current sidebar filters (the widgets are created in streamlit_app.py)."""
    years = st.session_state["years"]
    return Filters(st.session_state["city"], int(years[0]), int(years[1]),
                   st.session_state["pollutant"])
