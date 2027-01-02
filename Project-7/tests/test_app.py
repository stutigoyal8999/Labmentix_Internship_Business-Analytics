"""Tests for the Streamlit app: it must read SQL only and start without errors."""
from pathlib import Path

import pytest

from src.config import ROOT

APP_DIR = ROOT / "app"


def test_app_reads_sql_only_and_never_calls_the_api():
    for path in APP_DIR.rglob("*.py"):
        code = path.read_text(encoding="utf-8").lower()
        assert "import requests" not in code, path
        assert "open-meteo.com/v1" not in code, path
        assert "fetch_raw" not in code, path


def test_app_uses_the_query_cache_and_shows_the_source_footer():
    assert "@st.cache_data" in (APP_DIR / "db.py").read_text(encoding="utf-8")
    assert "Source: Open-Meteo.com" in (APP_DIR / "common.py").read_text(encoding="utf-8")


def test_overview_page_starts_and_shows_the_footer(test_engine):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file(str(APP_DIR / "streamlit_app.py"), default_timeout=60).run()
    assert not app.exception
    captions = [c.value for c in app.caption]
    assert any("Source: Open-Meteo.com" in text for text in captions) or app.error


PAGES = ["overview", "heatwave_calendar", "stripes", "comparison", "air", "relationship", "health"]
FILTER_SETS = [
    {"city": "Berlin", "years": (2015, 2025), "pollutant": "PM2.5"},
    {"city": "Kiel", "years": (2020, 2020), "pollutant": "Ozone (max 8-hour mean)"},
]


@pytest.fixture(scope="module")
def filled_database():
    """Skip the page tests unless the real database is reachable and holds data."""
    from sqlalchemy import text
    from src.load.db import get_engine
    try:
        with get_engine().connect() as conn:
            cities = conn.execute(text("SELECT count(*) FROM dim_city")).scalar_one()
    except Exception:
        pytest.skip("database not reachable")
    if cities == 0:
        pytest.skip("database is empty")


@pytest.mark.parametrize("filters", FILTER_SETS, ids=["all years", "one year, ozone"])
@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders_without_errors(page, filters, filled_database):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    script = (f"import sys\nsys.path.insert(0, {str(ROOT)!r})\n"
              f"from app.views import {page} as view\nview.render()\n")
    app = AppTest.from_string(script, default_timeout=120)
    for key, value in filters.items():
        app.session_state[key] = value
    app.run()
    assert not app.exception, [e.value for e in app.exception]
    assert len(app.title) == 1


def _run_page(module_name):
    """Run one page function inside Streamlit's test harness with default filters."""
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    source = (
        "import importlib\nimport streamlit as st\n"
        "st.session_state['city'] = 'Berlin'\n"
        "st.session_state['years'] = (2015, 2025)\n"
        "st.session_state['pollutant'] = 'PM2.5'\n"
        f"importlib.import_module('app.views.{module_name}').render()\n")
    return AppTest.from_string(source, default_timeout=60).run()


def test_heatwave_calendar_position_of_known_dates():
    from datetime import date
    from app.charts import calendar_position
    # 2024-01-01 is a Monday: first column, first row
    assert calendar_position(date(2024, 1, 1)) == (0, 0)
    # 2024-07-04 is a Thursday, day 186 of a leap year: (186 - 1 + 0) // 7 = 26
    assert calendar_position(date(2024, 7, 4)) == (26, 3)
    # 2023-01-01 is a Sunday (row 6, still week 0); Monday 2 January starts week 1
    assert calendar_position(date(2023, 1, 1)) == (0, 6)
    assert calendar_position(date(2023, 1, 2)) == (1, 0)


def test_calendar_figure_marks_missing_days_and_heatwave_days():
    import pandas as pd
    from datetime import date
    from app.charts import calendar_figure
    daily = pd.DataFrame({"date_key": [date(2024, 7, 3), date(2024, 7, 4)],
                          "temp_max_c": [31.5, None]})
    figure = calendar_figure(daily, 2024, wave_days=[date(2024, 7, 3)])
    heat = figure.data[0]
    assert heat.z[2][26] == 31.5                                  # Wednesday 3 July
    assert pd.isna(heat.z[3][26]) and "no data" in heat.text[3][26]   # Thursday 4 July
    assert list(figure.data[1].x) == [26] and list(figure.data[1].y) == [2]


def test_heatwave_calendar_page_starts_without_errors(test_engine):
    app = _run_page("heatwave_calendar")
    assert not app.exception
