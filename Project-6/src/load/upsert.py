"""Idempotent loading helpers (INSERT ... ON CONFLICT)."""
from sqlalchemy import text


def upsert(conn, df, table, key_cols):
    """Load a DataFrame into `table` without creating duplicates.

    Works on an open connection, so the caller controls the transaction
    (needed when several statements must succeed or fail together).
    """
    if df.empty:
        return 0
    stage = f"stg_{table}"
    cols = list(df.columns)
    # The staging table copies the column types of the target table. Letting pandas guess the types
    # fails when a whole column of a batch is empty (it would guess text for a smallint column).
    conn.execute(text(f"DROP TABLE IF EXISTS {stage}"))
    conn.execute(text(f"CREATE TABLE {stage} AS SELECT {', '.join(cols)} FROM {table} WHERE false"))
    df.to_sql(stage, conn, if_exists="append", index=False, method="multi", chunksize=2000)
    update_cols = [c for c in cols if c not in key_cols]
    if update_cols:
        action = "DO UPDATE SET " + ", ".join(f"{c} = EXCLUDED.{c}" for c in update_cols)
    else:
        action = "DO NOTHING"
    conn.execute(text(
        f"INSERT INTO {table} ({', '.join(cols)}) "
        f"SELECT {', '.join(cols)} FROM {stage} WHERE true "
        f"ON CONFLICT ({', '.join(key_cols)}) {action}"
    ))
    conn.execute(text(f"DROP TABLE {stage}"))
    return len(df)


def replace_goals(conn, goals_df, match_ids):
    """Replace the goals of the given matches as a set (delete, then insert).

    Volunteers edit goals, so a goal may disappear or change id; a plain upsert
    would leave stale rows behind. Runs inside the caller's transaction.
    """
    conn.execute(text("DELETE FROM fact_goal WHERE match_id = ANY(:ids)"),
                 {"ids": [int(i) for i in match_ids]})
    return upsert(conn, goals_df, "fact_goal", ["goal_id"])