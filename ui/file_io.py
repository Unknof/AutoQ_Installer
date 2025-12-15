import os
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Callable, Dict, List, Optional

from config import load_config, get_source_dirs

from .ui_util import (
    COLORS,
    apply_theme,
    UserSettings,
    ScrollableFrame,
    LogPanel,
    _ToolTip,
    scan_project_ids,
    _missing_project_files,
    ask_directory,
    create_dynamic_button,
    bind_wraplength_to_parent,
)

class FileIOWindow:
    def __init__(
        self,
        process_callback: Callable[[str, bool, Callable[[str], None]], None],
        initial_settings: Optional[UserSettings] = None,
        db_path: str = "project_data.sqlite",
        tests_script: str = os.path.join("tests", "test-suite.py"),
    ) -> None:
        print("[FileIOWindow] __init__ called")
        self.process_callback = process_callback
        self.db_path = db_path
        self.tests_script = tests_script
        self.settings = initial_settings or UserSettings()
        self.cfg = load_config()
        self.root: Optional[tk.Tk] = None
        self.project_ids: List[str] = []
        self.var_by_id: Dict[str, tk.BooleanVar] = {}
        self.missing_by_id: Dict[str, List[str]] = {}
        self.row_by_id: Dict[str, ttk.Frame] = {}
        self.running: bool = False
        self.selected: List[str] = []
        self.log_panel: Optional[LogPanel] = None
        self.status_label: Optional[ttk.Label] = None
        self._tests_btn: Optional[ttk.Button] = None
        self.project_root_var: Optional[tk.StringVar] = None
        self.excel_dir_var: Optional[tk.StringVar] = None
        self._frame: Optional[ttk.Frame] = None
        self._list_container: Optional[ttk.Frame] = None
        self._header_label: Optional[ttk.Label] = None
        self._actions_row: Optional[ttk.Frame] = None
        self._buttons_row: Optional[ttk.Frame] = None
        self._ok_btn: Optional[ttk.Button] = None
        self._cancel_btn: Optional[ttk.Button] = None
        self._log_buffer: List[str] = []
        self._show_logs: bool = False
        self._progress: Optional[ttk.Progressbar] = None

    # Public API --------------------------------------------------------------
    def show(self) -> None:
        self.root = tk.Tk()
        self.root.title("AutoQ")
        # Use a dedicated geometry key for file_io window
        geometry = getattr(self.settings, 'window_geometry_fileio', None)
        if geometry:
            self.root.geometry(geometry)
        else:
            self.root.geometry("520x560")
        self.root.resizable(True, True)
        style = ttk.Style()
        apply_theme(style)
        self.root.configure(bg=COLORS["bg"])
        self._build_layout()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        # Save geometry on resize
        def _save_geometry(event=None):
            if self.root is not None:
                geom = self.root.winfo_geometry()
                try:
                    self.settings.window_geometry_fileio = geom
                except Exception:
                    pass
        self.root.bind("<Configure>", _save_geometry)
        self.root.mainloop()

    # Private UI --------------------------------------------------------------
    def _build_layout(self) -> None:
        assert self.root is not None
        self._frame = frame = ttk.Frame(self.root, padding=10, style="App.TFrame")
        frame.pack(fill=tk.BOTH, expand=True)

        # Top: Output Ordner (Project Root)
        top_row_root = ttk.Frame(frame, style="App.TFrame")
        top_row_root.pack(fill=tk.X)
        initial_root = self.cfg.get('projectRoot') or self.settings.project_root_dir or os.getcwd()
        self.project_root_var = tk.StringVar(value=os.path.abspath(initial_root))
        lbl_root = ttk.Label(top_row_root, text="Output Ordner:", style="App.TLabel")
        lbl_root.pack(side=tk.LEFT)
        root_entry = ttk.Entry(top_row_root, textvariable=self.project_root_var)
        root_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 8))
        def pick_root():
            init_dir = self.project_root_var.get() if self.project_root_var is not None else None
            chosen = ask_directory(init_dir, "Select project root folder")
            if chosen:
                if self.project_root_var is not None:
                    self.project_root_var.set(chosen)
                self.settings.project_root_dir = chosen
        # Align button to right edge
        ttk.Button(top_row_root, text="Ordner auswählen", command=pick_root, style="App.TButton").pack(side=tk.RIGHT)

        # Top: Excel Quellen Ordner
        top_row = ttk.Frame(frame, style="App.TFrame")
        top_row.pack(fill=tk.X)
        # Read once to avoid duplicate getter logging
        _excel_setting = self.settings.excel_source_dir
        if _excel_setting:
            resolved_excel_dir = os.path.abspath(_excel_setting)
        else:
            effective_excel_dir = self.cfg.get('excelSourceDir') or os.path.join(os.getcwd(), 'Excel_Source_Files')
            resolved_excel_dir = os.path.abspath(effective_excel_dir)
        self.excel_dir_var = tk.StringVar(value=resolved_excel_dir)
        lbl_excel = ttk.Label(top_row, text="Excel Quellen Ordner:", style="App.TLabel")
        lbl_excel.pack(side=tk.LEFT)
        folder_entry = ttk.Entry(top_row, textvariable=self.excel_dir_var)
        folder_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 8))
        def pick_folder():
            print("[FileIOWindow] pick_folder called")
            init_dir = self.excel_dir_var.get() if self.excel_dir_var is not None else None
            chosen = ask_directory(init_dir, "Select Excel source folder")
            if chosen:
                print(f"[FileIOWindow] User picked folder: {chosen}")
                if self.excel_dir_var is not None:
                    self.excel_dir_var.set(chosen)
                # Only save when user picks a new folder
                self.settings.excel_source_dir = chosen
                self._refresh_projects(chosen)
        # Align button to right edge
        ttk.Button(top_row, text="Ordner auswählen", command=pick_folder, style="App.TButton").pack(side=tk.RIGHT)

        # Info text + link to README under the two rows
        info_row = ttk.Frame(frame, style="App.TFrame")
        info_row.pack(fill=tk.X, pady=(6, 0))
        # Use a wrapping Message widget to avoid cutoff
        info_text = ttk.Label(info_row, text=(
            "Excel Quellen Ordner muss für jedes relevante Projekt eine DB-Daten und eine MES Datei enthalten. Mehr Infos:"), style="App.TLabel")
        info_text.pack(side=tk.LEFT, fill=tk.X, expand=True)
        bind_wraplength_to_parent(info_text, info_row)

        # Put the README link in a new row below info text
        readme_row = ttk.Frame(frame, style="App.TFrame")
        readme_row.pack(fill=tk.X, pady=(0, 4))
        def _open_readme():
            try:
                # README sits in installer directory; resolve relative to package root
                base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                path = os.path.join(base_dir, "AutoQ_ReadMe.md")
                os.startfile(os.path.abspath(path))
            except Exception as e:
                messagebox.showerror("Open File", f"Konnte ReadMe nicht öffnen: {e}")
        create_dynamic_button(readme_row, "AutoQ_ReadMe", _open_readme,min_width=18).pack(side=tk.LEFT, anchor="w")

        # Header
        # Header removed per request
        self._header_label = None

        # List
        self._list_container = list_container = ttk.Frame(frame, style="App.TFrame")
        list_container.pack(fill=tk.BOTH, expand=True)
        self._scroll = ScrollableFrame(list_container)
        self._scroll.pack(fill=tk.BOTH, expand=True)

        # Actions row
        self._actions_row = actions = ttk.Frame(frame, style="App.TFrame")
        actions.pack(fill=tk.X, pady=(8, 0))
        create_dynamic_button(actions, "Alle auswählen", self._select_all).pack(side=tk.LEFT)
        create_dynamic_button(actions, "Auswahl aufheben", self._clear_all,min_width=18).pack(side=tk.LEFT, padx=(8, 0))

        # Log panel (hidden unless an error occurs)
        self.log_panel = LogPanel(frame, title="Logs", height=12)
        self.log_panel.pack_forget()

        # Bottom buttons
        self._buttons_row = btns = ttk.Frame(frame, style="App.TFrame")
        btns.pack(fill=tk.X, pady=(10, 0))
        ok_btn = ttk.Button(btns, text="Import starten", command=self._on_ok, style="App.TButton")
        ok_btn.pack(side=tk.RIGHT)
        cancel_btn = ttk.Button(btns, text="Abbrechen", command=self._on_cancel, style="App.TButton")
        cancel_btn.pack(side=tk.RIGHT, padx=(0, 8))
        self._ok_btn = ok_btn
        self._cancel_btn = cancel_btn
        # Progress indicator (hidden until import starts)
        self._progress = ttk.Progressbar(btns, mode='indeterminate')
        self._progress.pack_forget()

        # Status label
        self.status_label = ttk.Label(frame, text="", foreground=COLORS["primary"], style="App.TLabel")
        # Ensure status texts shown later wrap with window size
        bind_wraplength_to_parent(self.status_label, frame)

        # Initial scan
        self._refresh_projects(self.excel_dir_var.get())

    def _refresh_projects(self, excel_dir: str) -> None:
        # Clear
        self.project_ids = scan_project_ids(excel_dir)
        self.var_by_id = {pid: tk.BooleanVar(value=False) for pid in self.project_ids}
        self.missing_by_id = {pid: _missing_project_files(excel_dir, pid) for pid in self.project_ids}
        self.row_by_id = {}
        # Rebuild list rows
        for w in list(self._scroll.inner.winfo_children()):
            w.destroy()
        for pid in self.project_ids:
            row = ttk.Frame(self._scroll.inner, style="App.TFrame")
            row.pack(anchor=tk.W, fill=tk.X)
            self.row_by_id[pid] = row
            cb = ttk.Checkbutton(row, text=pid, variable=self.var_by_id[pid])
            cb.pack(anchor=tk.W, padx=4, pady=2)
            missing = self.missing_by_id.get(pid) or []
            if missing:
                cb.state(["disabled"])  # disable when files missing
                _ToolTip(row, text=f"Project files missing: {', '.join(missing)}")

    def _select_all(self) -> None:
        if self.running:
            return
        for pid in self.project_ids:
            if not self.missing_by_id.get(pid):
                self.var_by_id[pid].set(True)

    def _clear_all(self) -> None:
        if self.running:
            return
        for pid in self.project_ids:
            self.var_by_id[pid].set(False)

    def _validate_source_dirs(self, selected: List[str]) -> bool:
        base_dir = (self.project_root_var.get() if self.project_root_var else None) or self.cfg.get('projectRoot') or os.getcwd()
        cfg_run = dict(self.cfg)
        cfg_run['projectRoot'] = base_dir
        missing_source_dirs = []
        for pid in selected:
            _, src_dir = get_source_dirs(pid, cfg_run)
            if not os.path.isdir(src_dir):
                missing_source_dirs.append((pid, src_dir))
        if missing_source_dirs:
            names = "\n".join([f"{pid}: {path}" for pid, path in missing_source_dirs])
            create = messagebox.askyesno(
                "Quellordner erstellen",
                f"Die folgenden SourceData-Ordner existieren nicht:\n\n{names}\n\nSoll(en) der/die Ordner jetzt erstellt werden?",
            )
            if create:
                for pid, path in missing_source_dirs:
                    try:
                        os.makedirs(path, exist_ok=True)
                    except Exception as e:
                        messagebox.showerror("Ordner erstellen", f"Erstellen fehlgeschlagen: {path}: {e}")
                        return False
            else:
                messagebox.showwarning("Fehlender Ordner", "Fortfahren nicht möglich: Mindestens ein ausgewähltes Projekt hat keinen SourceData-Ordner.")
                return False
        return True

    def _on_ok(self) -> None:
        if self.running:
            return
        self.selected = [pid for pid, var in self.var_by_id.items() if var.get() and not self.missing_by_id.get(pid)]
        if not self.selected:
            messagebox.showwarning("No Selection", "Please select at least one available project.")
            return
        if not self._validate_source_dirs(self.selected):
            return
        # Disable Import button to prevent duplicate clicks
        if self._ok_btn is not None:
            try:
                self._ok_btn.state(["disabled"])
            except Exception:
                try:
                    self._ok_btn.configure(state=tk.DISABLED)
                except Exception:
                    pass
        # Move to processing view
        assert self.root is not None
        self.root.title("Project Importer")
        try:
            if self._header_label is not None:
                self._header_label.pack_forget()
            if self._list_container is not None:
                self._list_container.pack_forget()
            if self._actions_row is not None:
                self._actions_row.pack_forget()
        except Exception:
            pass
        # disable selection widgets
        self.running = True
        for pid, row in self.row_by_id.items():
            if row.winfo_exists():
                for child in list(row.children.values()):
                    try:
                        state_method = getattr(child, "state", None)
                        if callable(state_method):
                            state_method(["disabled"])
                        else:
                            if hasattr(child, "keys") and ("state" in child.keys()):
                                child.configure(**{"state": tk.DISABLED})
                    except tk.TclError:
                        pass
        # status info only; logs shown on failure
        if self.status_label is not None:
            self.status_label.configure(text="Import läuft...")
            self.status_label.pack(anchor=tk.W, pady=(10, 0))
        # Show and start progress indicator
        if self._progress is not None:
            try:
                self._progress.pack(side=tk.LEFT, padx=(0, 8))
                self._progress.start(12)
            except Exception:
                pass
        self._start_import_thread()

    def _start_import_thread(self) -> None:
        def worker():
            try:
                first = True
                base_dir = (self.project_root_var.get() if self.project_root_var else None) or self.cfg.get('projectRoot') or os.getcwd()
                if self.excel_dir_var is not None:
                    try:
                        os.environ["EXCEL_SOURCE_DIR"] = self.excel_dir_var.get()
                    except Exception:
                        pass
                for pid in self.selected:
                    self._append_log(f"\n=== Processing {pid} ===\n")
                    prev = os.getcwd()
                    try:
                        os.chdir(base_dir)
                        self.process_callback(pid, first, self._append_log)
                    finally:
                        os.chdir(prev)
                    first = False
                self._on_import_finished(success=True, message="Import abgeschlossen!")
            except Exception as e:
                self._append_log(f"\nFEHLER: {e}\n")
                self._on_import_finished(success=False, message=f"Import fehlgeschlagen: {e}")
        threading.Thread(target=worker, daemon=True).start()

    def _on_import_finished(self, success: bool, message: str) -> None:
        assert self.root is not None
        root_ref = self.root
        def _ui():
            # Stop progress indicator
            if self._progress is not None:
                try:
                    self._progress.stop()
                    self._progress.pack_forget()
                except Exception:
                    pass
            if self.status_label is not None:
                self.status_label.configure(text=message)
                self.status_label.pack(anchor=tk.W, pady=(10, 0))
            # Keep cancel enabled; do not change OK button to Close
            self._create_tests_button()
            # On success, remove Import button
            if success and self._ok_btn is not None:
                try:
                    self._ok_btn.pack_forget()
                except Exception:
                    pass
            # On success, rebuild list with imported projects; default checked
            if success:
                try:
                    if self._list_container is not None:
                        self._list_container.pack_forget()
                    # Create a fresh list container
                    self._list_container = list_container = ttk.Frame(self._frame or root_ref, style="App.TFrame")
                    list_container.pack(fill=tk.BOTH, expand=True)
                    # Hinweistext über der Projektliste
                    hint = ttk.Label(list_container, text=(
                        "Die unten angezeigten Projekte werden für die Tests berücksichtigt. "
                        "Entfernen Sie das Häkchen, um ein Projekt von den Tests auszuschließen."), style="Muted.TLabel")
                    hint.pack(anchor=tk.W, padx=4, pady=(0,6))
                    bind_wraplength_to_parent(hint, list_container)
                    self._scroll = ScrollableFrame(list_container)
                    self._scroll.pack(fill=tk.BOTH, expand=True)
                    # Replace project_ids with imported ones
                    self.project_ids = list(self.selected)
                    self.var_by_id = {pid: tk.BooleanVar(value=True) for pid in self.project_ids}
                    self.missing_by_id = {pid: [] for pid in self.project_ids}
                    self.row_by_id = {}
                    for pid in self.project_ids:
                        row = ttk.Frame(self._scroll.inner, style="App.TFrame")
                        row.pack(anchor=tk.W, fill=tk.X)
                        self.row_by_id[pid] = row
                        cb = ttk.Checkbutton(row, text=pid, variable=self.var_by_id[pid])
                        cb.pack(anchor=tk.W, padx=4, pady=2)
                except Exception:
                    pass
            # If import failed, show logs panel and flush buffer
            if not success and self.log_panel is not None:
                self.log_panel.pack(fill=tk.BOTH, expand=False, pady=(10, 0))
                for line in self._log_buffer:
                    self.log_panel.append(line)
                self._show_logs = True
        root_ref.after(0, _ui)

    def _create_tests_button(self) -> None:
        if self._tests_btn is None and self._buttons_row is not None:
            self._tests_btn = ttk.Button(self._buttons_row, text="Tests starten", command=self._open_test_runner)
            self._tests_btn.pack(side=tk.LEFT, padx=(8, 0))

    def _open_test_runner(self) -> None:
        # Lazy import to avoid circulars
        from .test_runner import TestRunnerWindow
        base_dir = (self.project_root_var.get() if self.project_root_var else None) or os.getcwd()
        excel_dir = (self.excel_dir_var.get() if self.excel_dir_var else None) or os.path.join(os.getcwd(), 'Excel_Source_Files')
        # Use current selection (opt-out model after import)
        current_selection = [pid for pid, var in self.var_by_id.items() if var.get()]
        if not current_selection:
            messagebox.showwarning("Keine Auswahl", "Bitte wählen Sie mindestens ein Projekt für die Tests aus.")
            return
        TestRunnerWindow.launch(
            projects=current_selection,
            project_root=base_dir,
            excel_dir=excel_dir,
            db_path=self.db_path,
            tests_script=self.tests_script,
        )

    # Misc helpers ------------------------------------------------------------
    def _append_log(self, text: str) -> None:
        # Always buffer logs; only display when panel is visible (on failure)
        self._log_buffer.append(text)
        if self._show_logs and self.log_panel:
            self.log_panel.append(text)

    def _on_cancel(self) -> None:
        if self.root is not None:
            self.root.destroy()

    def _on_close(self) -> None:
        if self.root is not None:
            try:
                geom = self.root.winfo_geometry()
                self.settings.window_geometry_fileio = geom
            except Exception:
                pass
            self.root.destroy()
