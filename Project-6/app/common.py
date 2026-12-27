"""Helpers shared by all pages. The only way to get data is `query`, which runs SQL and caches the result."""
import sys
from decimal import Decimal
from pathlib import Path

import pandas as pd
import streamlit as st
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]           # Project-6, needed to import src.load.schema
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.load.schema import get_engine  # noqa: E402

LEAGUES = {"bl1": "1. Bundesliga", "bl2": "2. Bundesliga"}
# One colour per result, used in every chart so that the same thing always looks the same.
RESULT_COLORS = {"Home win": "#4C9BE8", "Draw": "#F2C14E", "Away win": "#E8604C"}


@st.cache_resource
def engine():
    return get_engine()


@st.cache_data(ttl=600, show_spinner=False)
def query(sql, params=None):
    """Run one SQL statement and return a DataFrame. Results are cached for 10 minutes per statement and parameters."""
    with engine().connect() as conn:
        df = pd.read_sql(text(sql), conn, params=params or {})
    for column in df.columns:                           # PostgreSQL NUMERIC arrives as Decimal: use floats
        values = df[column].dropna()
        if df[column].dtype == object and len(values) and isinstance(values.iloc[0], Decimal):
            df[column] = df[column].astype(float)
    return df


def season_label(season):
    return f"{season}/{str(int(season) + 1)[2:]}"


def require(df, message="No data for this selection."):
    """Stop the page politely when a query returned nothing."""
    if df is None or df.empty:
        st.info(message)
        st.stop()


def seasons_of(league):
    df = query("SELECT DISTINCT season_start_year FROM fact_match WHERE league_shortcut = :league "
               "ORDER BY season_start_year DESC", {"league": league})
    return df["season_start_year"].astype(int).tolist()


def max_matchday(league, season):
    df = query("SELECT MAX(matchday) AS md FROM fact_match WHERE league_shortcut = :league "
               "AND season_start_year = :season", {"league": league, "season": int(season)})
    return int(df.iloc[0, 0])


def model_params():
    """The rows of elo_params as a dict (name -> value)."""
    df = query("SELECT param_name, param_value FROM elo_params")
    return dict(zip(df["param_name"], df["param_value"].astype(float)))


def league_and_season_pickers(columns=None):
    """Two select boxes (league, season) side by side; returns the chosen values."""
    columns = columns or st.columns(2)
    league = columns[0].selectbox("League", list(LEAGUES), format_func=LEAGUES.get)
    season = columns[1].selectbox("Season", seasons_of(league), format_func=season_label)
    return league, int(season)
