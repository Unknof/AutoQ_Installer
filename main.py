import os
from typing import Optional
import pandas as pd
from config import load_config
from logging_setup import setup_logging
from pre_import import prepare_csvs
from schema_setup import (
    load_instructions,
    connect_db,
    delete_all_tables,
    create_schema,
    create_indexes,
    create_views,
    create_plan_costs_per_period_table,
    populate_plan_costs_per_period,
)
from importFromCsv import import_from_folder
from xlsx_to_csv import xlsx_to_csv

def run(
    reset: bool = True,
    rules_path: str = "import_rules.json",
    db_path: str = "project_data.sqlite",
    export_all_csv: bool = False,
    source_dir: str = "TestData",
    project_id: Optional[str] = None,
):

    # Resolve paths relative to this script's directory to avoid CWD issues
    _here = os.path.dirname(os.path.abspath(__file__))
    _rules = rules_path if os.path.isabs(rules_path) else os.path.join(_here, rules_path)
    _db = db_path if os.path.isabs(db_path) else os.path.join(os.getcwd(), db_path)

    logger = setup_logging(load_config().get("logLevel", "INFO"))
    instructions = load_instructions(_rules)
    conn = connect_db(_db)

    if reset:
        delete_all_tables(conn)
    create_schema(conn, instructions.get("schema"))
    create_indexes(conn)
    create_views(conn)

    # Pre-step: ensure required CSVs exist for this project by converting from Excel when present
    try:
        prepare_csvs(project_id, source_dir)
    except Exception as e:
        logger.warning(f"[ImportWarn] Pre-import conversion skipped or failed: {e}")

    # Import from CSV folder (Basis, ChangeRequests, Mapping)
    import_from_folder(db_path=db_path, source_dir=source_dir)

    # Skipping PlanCostsPerPeriod population for now

    # Optional: import mapping and/or verify coverage
    # Optional additional exports or staging can be added here (CSV flow now primary)

    # Optional: export all tables to CSVs in project-specific subfolder
    cfg = load_config()
    if export_all_csv and cfg.get("exportEnabled", True):
        try:
            from export_all_tables import export_all_tables
            from config import get_exports_dir
            n = export_all_tables(db_path=db_path, out_dir=None, project_id=project_id)
            used_out = get_exports_dir(project_id, cfg) if project_id else os.path.join("db_output", "exports")
            logger.info(f"Exported {n} tables to {used_out}/")
        except Exception as e:
            logger.error(f"Failed to export all tables: {e}")

    conn.close()

if __name__ == "__main__":
    import argparse
    import sys
    # If running as a packaged executable and launched without args, default to --ui
    try:
        if getattr(sys, 'frozen', False) and len(sys.argv) == 1:
            sys.argv.append('--ui')
    except Exception:
        pass
    parser = argparse.ArgumentParser(description='End-to-end import and optional export for a project')
    parser.add_argument('--project', required=False, help='Project ID (e.g., VOKK)')
    parser.add_argument('--ui', action='store_true', help='Open a small UI to select one or more projects from Excel_Source_Files')
    parser.add_argument('--db', default='project_data.sqlite', help='SQLite DB path')
    parser.add_argument('--rules', default='import_rules.json', help='Schema rules JSON path')
    parser.add_argument('--base', default=None, help='Base path containing {PROJECT}_SourceData (default: current dir)')
    parser.add_argument('--no-reset', action='store_true', help='Do not drop and recreate schema')
    parser.add_argument('--no-export', action='store_true', help='Skip exporting all tables at the end')
    parser.add_argument('--convert-only', action='store_true', help='Only convert Excel to CSV, do not import')
    parser.add_argument('--src', default=None, help='Override source folder (otherwise {PROJECT}_SourceData under --base)')
    parser.add_argument('--tests', action='store_true', help='Run the bundled test suite for the given --project and exit')
    args = parser.parse_args()

    # Test runner mode (used by the UI when frozen)
    if args.tests:
        import sys as _sys
        import runpy as _runpy
        # Require a project id for targeted test run
        if not args.project:
            parser.error("--project is required when using --tests")
        # Resolve path to tests/test-suite.py in both source and frozen modes
        tests_rel = os.path.join('tests', 'test-suite.py')
        if hasattr(_sys, '_MEIPASS'):
            tests_path = os.path.join(getattr(_sys, '_MEIPASS'), tests_rel)
        else:
            tests_path = tests_rel
        if not os.path.exists(tests_path):
            print(f"ERROR: Tests script not found at {tests_path}")
            raise SystemExit(2)
        # Emulate CLI invocation for the test script
        _argv_backup = list(_sys.argv)
        try:
            _sys.argv = [tests_path, '--db', args.db, '--project', args.project]
            _runpy.run_path(tests_path, run_name='__main__')
        finally:
            _sys.argv = _argv_backup
        raise SystemExit(0)

    # If UI requested, open selector and process selected projects with progress
    if args.ui:
        try:
            from project_selector_ui import select_and_process_projects_ui
        except Exception as e:
            print(f"Failed to load UI: {e}")
            raise

        base = args.base if args.base is not None else os.getcwd()

        import contextlib
        import io

        def process_callback(project_id: str, is_first: bool, append_log):
            # Build source directory using the current working directory (may be set by UI)
            effective_base = args.base if args.base is not None else os.getcwd()
            from config import load_config, get_source_dirs
            cfg = load_config()
            cfg_run = dict(cfg)
            cfg_run['projectRoot'] = effective_base
            _, src_dir = get_source_dirs(project_id.upper(), cfg_run)
            append_log(f"Source: {src_dir}\n")
            # Capture stdout/stderr and stream to UI
            buf_out = io.StringIO()
            buf_err = io.StringIO()
            with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                if args.convert_only:
                    prepare_csvs(project_id.upper(), src_dir)
                else:
                    run(
                        reset=(is_first and not args.no_reset),
                        rules_path=os.path.join(os.path.dirname(os.path.abspath(__file__)), args.rules) if not os.path.isabs(args.rules) else args.rules,
                        db_path=args.db,
                        export_all_csv=not args.no_export,
                        source_dir=src_dir,
                        project_id=project_id.upper(),
                    )
            out = buf_out.getvalue()
            err = buf_err.getvalue()
            if out:
                append_log(out)
            if err:
                append_log(err)

        select_and_process_projects_ui(
            excel_dir=None,
            process_callback=process_callback,
            title="Project Importer",
            db_path=args.db,
            tests_script=os.path.join("tests", "test-suite.py"),
        )
        raise SystemExit(0)

    # CLI mode: --project is required when not using --ui
    if not args.project and not args.ui:
        parser.error("--project is required unless --ui is specified")

    # Resolve source directory to nested db_output/{PROJECT}/{PROJECT}_SourceData when not explicitly provided
    base = args.base if args.base is not None else os.getcwd()
    from config import load_config, get_source_dirs
    _cfg = load_config()
    _cfg_run = dict(_cfg)
    _cfg_run['projectRoot'] = base
    _, src = get_source_dirs(args.project.upper(), _cfg_run)

    if args.convert_only:
        prepare_csvs(args.project.upper() if args.project else None, src)
    else:
        run(
            reset=not args.no_reset,
            rules_path=os.path.join(os.path.dirname(os.path.abspath(__file__)), args.rules) if not os.path.isabs(args.rules) else args.rules,
            db_path=args.db,
            export_all_csv=not args.no_export,
            source_dir=src,
        project_id=args.project.upper(),
    )
