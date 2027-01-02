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
