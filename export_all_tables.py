import os
import sqlite3
from typing import Optional
import pandas as pd

DB_PATH = "project_data.sqlite"
OUT_DIR = os.path.join("db_output", "exports")

EXCLUDE = {"sqlite_sequence"}

def _create_project_scoped_temp_views(conn: sqlite3.Connection, project_id: str) -> None:
    """Create TEMP views that scope data to the given project prefix.
    Mirrors logic in tests/test-suite.py so SELECTs read from scoped views.
    """
    prefix = (project_id or '').upper().replace("'", "''")
    if not prefix:
        return
    like = f"'{prefix}%'"
    sql = f"""
    DROP VIEW IF EXISTS temp.MES;
    CREATE TEMP VIEW MES AS
        SELECT * FROM main.MES WHERE CAST(COALESCE([DB ID], '') AS TEXT) LIKE {like};

    DROP VIEW IF EXISTS temp.DatenbankID;
    CREATE TEMP VIEW DatenbankID AS
        SELECT * FROM main.DatenbankID WHERE CAST(COALESCE(ID_Full, '') AS TEXT) LIKE {like};

    DROP VIEW IF EXISTS temp.Costs;
    CREATE TEMP VIEW Costs AS
        SELECT * FROM main.Costs WHERE CAST(COALESCE(ID_Full, '') AS TEXT) LIKE {like};

    DROP VIEW IF EXISTS temp.ChangeRequest;
    CREATE TEMP VIEW ChangeRequest AS
        SELECT * FROM main.ChangeRequest WHERE CAST(COALESCE(ID_Full, '') AS TEXT) LIKE {like};

    DROP VIEW IF EXISTS temp.ChangeCosts;
    CREATE TEMP VIEW ChangeCosts AS
        SELECT cc.*
        FROM main.ChangeCosts cc
        JOIN ChangeRequest cr ON cr.CR_ID = cc.CR_ID;

    DROP VIEW IF EXISTS temp.Device;
    CREATE TEMP VIEW Device AS
        SELECT * FROM main.Device WHERE CAST(COALESCE(ID_Full, '') AS TEXT) LIKE {like};

    DROP VIEW IF EXISTS temp.POB;
    CREATE TEMP VIEW POB AS
        SELECT * FROM main.POB WHERE CAST(COALESCE(ID_Full, '') AS TEXT) LIKE {like};

    DROP VIEW IF EXISTS temp.ChangePOB;
    CREATE TEMP VIEW ChangePOB AS
        SELECT cp.*
        FROM main.ChangePOB cp
        JOIN ChangeRequest cr ON cr.CR_ID = cp.CR_ID;
    """
    conn.executescript(sql)


def export_all_tables(db_path: str = DB_PATH, out_dir: Optional[str] = None, project_id: Optional[str] = None) -> int:
    """Export all tables in the SQLite DB to CSV files.

    If `project_id` is provided, outputs go to `db_output/{PROJECT_ID}/{PROJECT_ID}_exports/`.
    Otherwise, uses `out_dir` (defaulting to `db_output/exports`).
    """
    # Resolve output directory with project-aware default
    # Always place outputs under db_output
    if out_dir is not None:
        # If caller passes a relative path, nest it under db_output
        resolved_out = out_dir if os.path.isabs(out_dir) else os.path.join("db_output", out_dir)
    else:
        if project_id:
            pid = project_id.upper()
            resolved_out = os.path.join("db_output", pid, f"{pid}_exports")
        else:
            resolved_out = OUT_DIR
    # Ensure output directory exists
    os.makedirs(resolved_out, exist_ok=True)
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    try:
        # When project_id provided, create temp views to scope data
        if project_id:
            _create_project_scoped_temp_views(conn, project_id)
        cur.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = [name for (name,) in cur.fetchall() if name not in EXCLUDE]
        count = 0
        for t in tables:
            # Read from temp view if present (same name), else from base table
            df = pd.read_sql_query(f"SELECT * FROM {t}", conn)
            out_path = os.path.join(resolved_out, f"{t}.csv")
            df.to_csv(out_path, index=False)
            print(f"Wrote {len(df)} rows to {out_path}")
            count += 1
        return count
    finally:
        conn.close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Export all SQLite tables to CSV files")
    parser.add_argument("--db", default=DB_PATH, help="Path to SQLite database")
    parser.add_argument("--out", default=None, help="Output folder for CSV files (overrides --project). Relative paths are nested under db_output.")
    parser.add_argument("--project", default=None, help="Project ID; outputs to db_output/{PROJECT}/{PROJECT}_exports when --out is not set")
    args = parser.parse_args()
    n = export_all_tables(db_path=args.db, out_dir=args.out, project_id=args.project)
    if args.out is not None:
        used_out = args.out if os.path.isabs(args.out) else os.path.join("db_output", args.out)
    else:
        if args.project:
            pid = args.project.upper()
            used_out = os.path.join("db_output", pid, f"{pid}_exports")
        else:
            used_out = OUT_DIR
    print(f"Exported {n} tables to {used_out}.")
