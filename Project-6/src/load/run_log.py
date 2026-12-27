"""Write every pipeline step to etl_run_log (start, end, status, rows, error)."""
import logging
from contextlib import contextmanager

from sqlalchemy import text

log = logging.getLogger("run_log")


@contextmanager
def logged_step(engine, step_name):
    """Context manager that records a pipeline step in etl_run_log.

    Usage:
        with logged_step(engine, "load_fact_match") as stats:
            stats["rows_loaded"] = 123
    The log row is written in its own transaction, so a FAILED status survives
    even when the step's own transaction rolls back.
    """
    with engine.begin() as conn:
        run_id = conn.execute(text(
            "INSERT INTO etl_run_log (pipeline_step, status) VALUES (:s, 'RUNNING') RETURNING run_id"
        ), {"s": step_name}).scalar()
    stats = {"run_id": run_id, "rows_extracted": None, "rows_loaded": None, "watermark": None}
    try:
        yield stats
    except Exception as error:
        with engine.begin() as conn:
            conn.execute(text(
                "UPDATE etl_run_log SET finished_at = now(), status = 'FAILED', "
                "error_message = :e WHERE run_id = :r"
            ), {"e": str(error)[:2000], "r": run_id})
        log.error("%s FAILED: %s", step_name, error)
        raise
    else:
        with engine.begin() as conn:
            conn.execute(text(
                "UPDATE etl_run_log SET finished_at = now(), status = 'SUCCESS', "
                "rows_extracted = :x, rows_loaded = :l, watermark = :w WHERE run_id = :r"
            ), {"x": stats["rows_extracted"], "l": stats["rows_loaded"],
                "w": stats["watermark"], "r": run_id})
        log.info("%s SUCCESS (%s rows)", step_name, stats["rows_loaded"])