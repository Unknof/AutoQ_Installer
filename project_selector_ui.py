"""Thin entry points for the UI, now backed by ui/ package.

This module used to host the full Tk UI. It now delegates to ui.file_io.FileIOWindow
and retains compatibility wrappers for main.py.
"""
from typing import Callable

from typing import Optional

def select_and_process_projects_ui(
    excel_dir: Optional[str],
    process_callback: Callable[[str, bool, Callable[[str], None]], None],
    title: str = "AutoQ",
    db_path: str = "project_data.sqlite",
    tests_script: str = "tests/test-suite.py",
):
    # Title kept for compatibility; FileIOWindow manages its own title.
    # excel_dir is persisted via UserSettings inside FileIOWindow.
    from ui.file_io import FileIOWindow
    # Seed initial settings in-memory without persisting to disk
    try:
        from ui.ui_util import UserSettings
        initial = UserSettings()
        if excel_dir:
            # Set directly on data to avoid save side-effects
            initial._data['excel_source_dir'] = excel_dir
    except Exception:
        initial = None  # Fallback: let FileIOWindow create its own settings
    win = FileIOWindow(process_callback=process_callback, initial_settings=initial, db_path=db_path, tests_script=tests_script)
    win.show()

def get_projects_via_ui(excel_dir: str = "Excel_Source_Files"):
    # Backwards compatibility: open selection-only UI is not supported anymore.
    # Fall back to showing the File I/O window and exit without processing.
    def _noop(_pid: str, _first: bool, _log):
        pass
    select_and_process_projects_ui(excel_dir=excel_dir, process_callback=_noop)

