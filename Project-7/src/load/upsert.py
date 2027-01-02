"""Idempotent loading: INSERT ... ON CONFLICT, with counts of what really changed."""
from sqlalchemy import text


def upsert(conn, frame, table, key_cols):
    """Load a DataFrame into `table` without creating duplicates.

    The rows go into a staging table first, then into the target with
    INSERT ... ON CONFLICT. A row whose values did not change is left alone, so a
    repeated load reports 0 inserted and 0 updated. Runs inside the caller's
    transaction (`conn` is an open SQLAlchemy connection).

    Returns (inserted, updated, unchanged).
    """
    if frame.empty:
        return 0, 0, 0
    stage = f"stg_{table}"
    frame.to_sql(stage, conn, if_exists="replace", index=False,
                 method="multi", chunksize=5000)
    columns = list(frame.columns)
    update_cols = [c for c in columns if c not in key_cols]
    if update_cols:
        assignments = ", ".join(f"{c} = EXCLUDED.{c}" for c in update_cols)
        old = ", ".join(f"{table}.{c}" for c in update_cols)
        new = ", ".join(f"EXCLUDED.{c}" for c in update_cols)
        action = (f"DO UPDATE SET {assignments} "
                  f"WHERE ({old}) IS DISTINCT FROM ({new})")
    else:
        action = "DO NOTHING"
    sql = (f"WITH changed AS ("
           f"INSERT INTO {table} ({', '.join(columns)}) "
           f"SELECT {', '.join(columns)} FROM {stage} "
           f"ON CONFLICT ({', '.join(key_cols)}) {action} "
           f"RETURNING (xmax = 0) AS inserted) "
           f"SELECT count(*) FILTER (WHERE inserted), "
           f"count(*) FILTER (WHERE NOT inserted) FROM changed")
    inserted, updated = conn.execute(text(sql)).one()
    conn.execute(text(f"DROP TABLE {stage}"))
    return inserted, updated, len(frame) - inserted - updated
