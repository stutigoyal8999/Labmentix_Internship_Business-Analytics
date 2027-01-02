"""Database access for the app. The app reads SQL only: it never calls the API.

Every query goes through run_query(), which caches its result, so moving a widget does not
hit the database again for a query that was already run with the same values.
"""
import pandas as pd
import streamlit as st
from sqlalchemy import text

from src.load.db import get_engine


@st.cache_resource
def engine():
    """One connection pool for the whole app."""
    return get_engine()


@st.cache_data(ttl=3600, show_spinner=False)
def run_query(sql, params=None):
    """Run a read query and return a DataFrame. Cached for one hour per (sql, params)."""
    with engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params or {})
