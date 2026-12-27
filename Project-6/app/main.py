"""Bundesliga Match Intelligence: Streamlit app.

Start it from the Project-6 folder:

    streamlit run app/main.py

Every page reads from PostgreSQL only (through `common.query`, cached with @st.cache_data).
Nothing is calculated from files, and nothing is written to the database.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st

from common import query

st.set_page_config(page_title="Bundesliga Match Intelligence", page_icon="⚽", layout="wide")

pages = [
    st.Page("views/time_machine.py", title="Time Machine Table", icon="🕰️", default=True),
    st.Page("views/team_profile.py", title="Team Profile", icon="🧑‍🤝‍🧑"),
    st.Page("views/match_predictor.py", title="Match Predictor", icon="🎯"),
    st.Page("views/title_race.py", title="Title Race", icon="🏆"),
    st.Page("views/home_advantage.py", title="Home Advantage Lab", icon="🏟️"),
    st.Page("views/model_report_card.py", title="Model Report Card", icon="📋"),
    st.Page("views/data_health.py", title="Data Health", icon="🩺"),
]

with st.sidebar:
    st.markdown("**Bundesliga Match Intelligence**")
    st.caption("Elo ratings, season simulations and the truth about home advantage. Data: OpenLigaDB.")
    try:
        last = query("SELECT MAX(finished_at) AS t FROM etl_run_log "
                     "WHERE pipeline_step LIKE 'pipeline%' AND status = 'SUCCESS'").iloc[0, 0]
        st.caption(f"Last successful pipeline run: {last:%Y-%m-%d %H:%M}" if last is not None and last == last
                   else "No successful pipeline run recorded yet.")
    except Exception as error:                       # database down: say so instead of a stack trace
        st.error(f"The database is not reachable: {error}")
        st.stop()

st.navigation(pages).run()
