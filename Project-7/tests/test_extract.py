"""Tests for the request plan, response validation and API error handling."""
import pytest

from src.extract import fetch_raw
from src.extract.plan import PlannedRequest, plan_requests
from datetime import date


def test_full_plan_has_352_requests():
    plan = plan_requests("full")
    # 16 cities x 2 sources x 11 years (2015 to 2025)
    assert len(plan) == 16 * 2 * 11 == 352
    assert sum(r.source == "weather" for r in plan) == 176


def test_incremental_plan_covers_the_last_10_days_before_as_of():
    plan = plan_requests("incremental", today=date(2026, 1, 1))
    assert len(plan) == 32                      # one per city and source
    assert {r.start_date for r in plan} == {"2025-12-22"}
    assert {r.end_date for r in plan} == {"2025-12-31"}


def test_expected_rows_are_days_for_weather_and_hours_for_air():
    weather = PlannedRequest("Berlin", "weather", "2024", "2024-01-01", "2024-12-31")
    air = PlannedRequest("Berlin", "air", "2024", "2024-01-01", "2024-12-31")
    assert fetch_raw.expected_rows(weather) == 366          # leap year
    assert fetch_raw.expected_rows(air) == 366 * 24


def _weather_response(days, skip=None):
    block = {"time": [f"d{i}" for i in range(days)]}
    for name in fetch_raw.VARIABLES["weather"]:
        if name != skip:
            block[name] = [1.0] * days
    return {"daily": block}


def test_validate_response_accepts_a_complete_response():
    request = PlannedRequest("Berlin", "weather", "2024", "2024-01-01", "2024-12-31")
    problems, rows, _ = fetch_raw.validate_response(request, _weather_response(366))
    assert problems == [] and rows == 366


def test_validate_response_rejects_wrong_row_count_and_missing_variable():
    request = PlannedRequest("Berlin", "weather", "2024", "2024-01-01", "2024-12-31")
    short, _, _ = fetch_raw.validate_response(request, _weather_response(365))
    assert any("expected 366 rows" in p for p in short)
    missing, _, _ = fetch_raw.validate_response(
        request, _weather_response(366, skip="precipitation_sum"))
    assert any("precipitation_sum" in p for p in missing)


class _FakeResponse:
    def __init__(self, status_code, body=None):
        self.status_code, self.reason, self._body = status_code, "reason", body or {}

    def json(self):
        return self._body

    def raise_for_status(self):
        pass


def test_client_error_is_not_retried(monkeypatch):
    calls = []
    monkeypatch.setattr(fetch_raw.time, "sleep", lambda s: None)
    monkeypatch.setattr(fetch_raw.requests, "get",
                        lambda *a, **k: calls.append(1) or _FakeResponse(400, {"reason": "bad"}))
    with pytest.raises(fetch_raw.PermanentError):
        fetch_raw.get_json("http://x", {}, retries=5)
    assert len(calls) == 1                       # a 400 is never retried


def test_rate_limit_backs_off_then_raises(monkeypatch):
    waits = []
    monkeypatch.setattr(fetch_raw.time, "sleep", waits.append)
    monkeypatch.setattr(fetch_raw.requests, "get", lambda *a, **k: _FakeResponse(429))
    with pytest.raises(fetch_raw.RateLimitError):
        fetch_raw.get_json("http://x", {}, retries=3)
    assert 10 in waits and 20 in waits and 40 in waits       # 10, 20, 40 s back-off
