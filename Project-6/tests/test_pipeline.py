"""Tests for the pipeline runner: retries, stage order, stopping on failure, gate, modes, incremental filter.

No network and no PostgreSQL needed: stages are replaced by small fake functions and the run log by a dummy.
"""
from contextlib import contextmanager
from types import SimpleNamespace

import pandas as pd
import pytest
from sqlalchemy import create_engine, text

from src import pipeline
from src.load.load_raw import only_changed
from src.pipeline import (Context, Options, PermanentError, Stage, expected_files, files_to_refresh, get_watermark,
                          models_are_current, retry, run_pipeline, stage_extract)
from src.quality.runner import DataQualityError


@contextmanager
def fake_logged_step(engine, name):
    yield {"run_id": 1, "rows_extracted": None, "rows_loaded": None, "watermark": None}


@pytest.fixture
def no_database(monkeypatch):
    """Replace the two things that need a database: schema creation and the run log."""
    monkeypatch.setattr(pipeline, "create_schema", lambda engine: None)
    monkeypatch.setattr(pipeline, "logged_step", fake_logged_step)


# --------------------------------------------------------------------------- retry
def test_retry_succeeds_after_two_failures_and_waits_2_then_4_seconds():
    waits, calls = [], []

    @retry(attempts=3, delay=2, backoff=2, sleep=waits.append)
    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise ConnectionError("temporary")
        return "done"

    assert flaky() == "done"
    assert len(calls) == 3
    assert waits == [2, 4]


def test_retry_gives_up_after_the_last_attempt_and_raises_the_original_error():
    calls = []

    @retry(attempts=3, sleep=lambda s: None)
    def always_fails():
        calls.append(1)
        raise ValueError("still broken")

    with pytest.raises(ValueError, match="still broken"):
        always_fails()
    assert len(calls) == 3


@pytest.mark.parametrize("error", [DataQualityError("gate closed"), PermanentError("file missing")])
def test_retry_never_repeats_a_quality_gate_or_a_permanent_error(error):
    calls = []

    @retry(attempts=3, sleep=lambda s: None)
    def fails():
        calls.append(1)
        raise error

    with pytest.raises(type(error)):
        fails()
    assert len(calls) == 1


# --------------------------------------------------------------------------- stage order and stopping
def test_stages_run_in_order_and_a_failed_stage_stops_the_rest(no_database):
    called = []

    def ok(name):
        return lambda ctx: called.append(name) or f"{name} done"

    def broken(ctx):
        called.append("broken")
        raise RuntimeError("database went away")

    stages = [Stage("first", ok("first")), Stage("second", broken), Stage("third", ok("third"))]
    results, error = run_pipeline(None, Options(retries=2), stages, sleep=lambda s: None)
    assert [r.status for r in results] == ["OK", "OK", "FAILED", "NOT RUN"]     # schema, first, second, third
    assert called == ["first", "broken", "broken"]                              # second was tried twice, third never
    assert isinstance(error, RuntimeError)


def test_closed_quality_gate_is_reported_and_not_retried(no_database):
    calls = []

    def gate(ctx):
        calls.append(1)
        raise DataQualityError("ERROR rules failed: season_has_306_matches (1 of 32)")

    later = []
    stages = [Stage("dq_core", gate), Stage("elo", lambda ctx: later.append(1))]
    results, error = run_pipeline(None, Options(retries=3), stages, sleep=lambda s: None)
    assert [r.status for r in results] == ["OK", "GATE CLOSED", "NOT RUN"]
    assert len(calls) == 1
    assert later == []                                  # the model stage never ran
    assert isinstance(error, DataQualityError)


def test_a_stage_can_be_skipped_with_a_reason(no_database):
    ran = []
    stages = [Stage("elo", lambda ctx: ran.append(1), lambda ctx: "no new or changed matches")]
    results, error = run_pipeline(None, Options(), stages, sleep=lambda s: None)
    assert error is None and ran == []
    assert (results[1].status, results[1].detail) == ("SKIPPED", "no new or changed matches")


def test_default_stage_order_puts_the_gate_before_the_models():
    names = [s.name for s in pipeline.build_stages()]
    assert names == ["extract", "load", "validate", "dq_core", "elo", "dq_marts (elo)",
                     "simulate", "dq_marts (final)"]


# --------------------------------------------------------------------------- modes and raw files
def test_there_are_64_raw_files_two_per_league_season():
    files = expected_files()
    assert len(files) == 64
    assert "bl2_2010.json" in {name for _, name, _, _ in files}
    assert "table_bl1_2025.json" in {name for _, name, _, _ in files}


def test_incremental_mode_refreshes_only_the_newest_season_and_full_mode_nothing():
    latest = files_to_refresh(Options(mode="incremental"))
    assert latest == {"bl1_2025.json", "bl2_2025.json", "table_bl1_2025.json", "table_bl2_2025.json"}
    assert files_to_refresh(Options(mode="full")) == set()
    assert len(files_to_refresh(Options(mode="full", refresh_raw=True))) == 64


def test_offline_mode_stops_at_once_when_a_raw_file_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "RAW_DIR", tmp_path)
    ctx = Context(None, Options(skip_extract=True))
    with pytest.raises(PermanentError, match="64 raw files are missing"):
        stage_extract(ctx)


def test_extract_uses_the_cache_when_a_refresh_fails_and_fails_when_nothing_is_cached(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "RAW_DIR", tmp_path)
    monkeypatch.setattr(pipeline, "LEAGUES", ["bl1"])
    monkeypatch.setattr(pipeline, "SEASONS", range(2024, 2026))
    monkeypatch.setattr(pipeline, "logged_step", fake_logged_step)
    for name in ["bl1_2024.json", "table_bl1_2024.json", "bl1_2025.json", "table_bl1_2025.json"]:
        (tmp_path / name).write_text("[]", encoding="utf-8")
    # the API answers for match data but not for the table
    monkeypatch.setattr(pipeline, "get_data", lambda path: [{"matchID": 1}] if path.startswith("getmatchdata") else None)
    ctx = Context(None, Options(mode="incremental"))
    detail = stage_extract(ctx)
    assert detail == "1 downloaded, 2 cached, 1 refresh failed (cache used)"
    assert '"matchID": 1' in (tmp_path / "bl1_2025.json").read_text(encoding="utf-8")
    assert not list(tmp_path.glob("*.tmp"))                       # no half-written leftovers
    (tmp_path / "table_bl1_2024.json").unlink()                   # now a file is neither cached nor downloadable
    with pytest.raises(RuntimeError, match="could not be downloaded"):
        stage_extract(Context(None, Options(mode="full")))


# --------------------------------------------------------------------------- incremental loading
def test_only_changed_keeps_newer_matches_and_matches_without_an_update_time():
    matches = pd.DataFrame({
        "match_id": [1, 2, 3],
        "last_update_utc": [pd.Timestamp("2026-01-01", tz="UTC"), pd.Timestamp("2026-03-01", tz="UTC"), None],
    })
    goals = pd.DataFrame({"goal_id": [10, 11, 12, 13], "match_id": [1, 1, 2, 3]})
    frames = {"fact_match": matches, "fact_goal": goals, "dim_team": pd.DataFrame({"team_id": [5]})}
    result = only_changed(frames, pd.Timestamp("2026-02-01", tz="UTC"))
    assert result["fact_match"]["match_id"].tolist() == [2, 3]       # match 1 is older than the watermark
    assert result["fact_goal"]["goal_id"].tolist() == [12, 13]
    assert len(result["dim_team"]) == 1                               # dimensions stay complete


def make_log_engine():
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE etl_run_log (run_id INTEGER PRIMARY KEY AUTOINCREMENT, "
                          "pipeline_step TEXT, status TEXT, watermark TEXT)"))
        conn.execute(text("CREATE TABLE elo_rating (team_id INT)"))
        conn.execute(text("CREATE TABLE sim_results (team_id INT)"))
    return engine


def test_watermark_is_the_newest_successful_load_and_ignores_failures_and_empty_values():
    engine = make_log_engine()
    assert get_watermark(engine) is None
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO etl_run_log (pipeline_step, status, watermark) VALUES "
            "('load_fact_match', 'SUCCESS', '2026-05-01 10:00:00+00:00'),"
            "('load_fact_match', 'FAILED',  '2026-06-01 10:00:00+00:00'),"
            "('load_fact_match', 'SUCCESS', NULL),"
            "('load_dim_team',   'SUCCESS', '2026-07-01 10:00:00+00:00')"))
    assert get_watermark(engine) == pd.Timestamp("2026-05-01 10:00:00", tz="UTC")


def test_models_are_recomputed_unless_nothing_changed_in_incremental_mode():
    engine = make_log_engine()
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO elo_rating VALUES (1)"))
        conn.execute(text("INSERT INTO sim_results VALUES (1)"))
    assert models_are_current(Context(engine, Options(mode="incremental"), changed_matches=0)) is True
    assert models_are_current(Context(engine, Options(mode="incremental"), changed_matches=3)) is False
    assert models_are_current(Context(engine, Options(mode="full"), changed_matches=0)) is False
    assert models_are_current(Context(engine, Options(mode="incremental", force_models=True), changed_matches=0)) is False
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM sim_results"))
    assert models_are_current(Context(engine, Options(mode="incremental"), changed_matches=0)) is False   # nothing simulated yet


def test_exit_code_2_when_the_gate_is_closed(monkeypatch):
    monkeypatch.setattr(pipeline, "get_engine", lambda: None)
    monkeypatch.setattr(pipeline, "run_pipeline", lambda engine, options: ([], DataQualityError("closed")))
    assert pipeline.main([]) == 2
    monkeypatch.setattr(pipeline, "run_pipeline", lambda engine, options: ([], RuntimeError("boom")))
    assert pipeline.main([]) == 1
    monkeypatch.setattr(pipeline, "run_pipeline", lambda engine, options: ([], None))
    assert pipeline.main([]) == 0
