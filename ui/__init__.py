from .file_io import FileIOWindow

def show_file_io_window(process_callback, initial_settings=None):
    """Open the File I/O window.

    process_callback(project_id: str, is_first: bool, append_log: Callable[[str], None]) -> None
    initial_settings: optional preloaded UserSettings instance
    """
    win = FileIOWindow(process_callback=process_callback, initial_settings=initial_settings)
    win.show()
