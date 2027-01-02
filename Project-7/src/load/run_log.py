"""Run log: every pipeline step writes one row to etl_run_log.

The log row is written on its own connection, so a FAILED row survives even when
the step's data transaction is rolled back.
"""
from contextlib import contextmanager

from sqlalchemy import text

ERROR_TEXT_LIMIT = 2000


class StepInfo:
    """Numbers a step reports back to the run log."""

    def __init__(self, run_id):
        self.run_id = run_id
        self.rows_extracted = None
        self.rows_loaded = None
        self.watermark = None


@contextmanager
def logged_step(engine, step_name):
    """Record a step in etl_run_log: RUNNING at start, SUCCESS or FAILED at the end."""
    with engine.begin() as conn:
        run_id = conn.execute(
            text("INSERT INTO etl_run_log (pipeline_step, status) "
                 "VALUES (:step, 'RUNNING') RETURNING run_id"),
            {"step": step_name}).scalar_one()
    info = StepInfo(run_id)
    try:
        yield info
    except Exception as error:
        _finish(engine, info, "FAILED", str(error)[:ERROR_TEXT_LIMIT])
        raise
    _finish(engine, info, "SUCCESS", None)


def _finish(engine, info, status, error_message):
    """Close the log row of a step."""
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE etl_run_log SET finished_at = now(), status = :status, "
                 "rows_extracted = :extracted, rows_loaded = :loaded, "
                 "watermark = :watermark, error_message = :error "
                 "WHERE run_id = :run_id"),
            {"status": status, "extracted": info.rows_extracted,
             "loaded": info.rows_loaded, "watermark": info.watermark,
             "error": error_message, "run_id": info.run_id})
