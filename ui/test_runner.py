import os
import sys
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Dict, List, Optional

from .ui_util import COLORS, apply_theme, ScrollableFrame, LogPanel, create_dynamic_button, bind_wraplength_to_parent
from config import load_config, get_test_results_dir

class TestRunnerWindow:
    def __init__(self, projects: List[str], project_root: str, excel_dir: str, db_path: str, tests_script: str) -> None:
        self.projects = projects
        self.project_root = project_root
        self.excel_dir = excel_dir
        self.db_path = db_path
        self.tests_script = tests_script
        self.root: Optional[tk.Tk] = None
        self.log_panel: Optional[LogPanel] = None
        self.failure_outer: Optional[ttk.LabelFrame] = None
        self.fail_scroll: Optional[ScrollableFrame] = None
        self.test_fail_counts: Dict[str, Dict[str, int]] = {}
        self._log_buffer: List[str] = []
        self._show_logs: bool = False

    @classmethod
    def launch(cls, projects: List[str], project_root: str, excel_dir: str, db_path: str, tests_script: str) -> None:
        win = cls(projects=projects, project_root=project_root, excel_dir=excel_dir, db_path=db_path, tests_script=tests_script)
        win.show()

    def show(self) -> None:
        from .ui_util import UserSettings
        self.root = tk.Tk()
        self.root.title("AutoQ Tests")
        # Use dedicated geometry key for test runner window
        settings = UserSettings()
        geometry = getattr(settings, 'window_geometry_test_runner', None)
        if geometry:
            self.root.geometry(geometry)
        else:
            self.root.geometry("700x560")
        self.root.resizable(True, True)
        style = ttk.Style()
        apply_theme(style)
        self.root.configure(bg=COLORS["bg"])

        frame = ttk.Frame(self.root, padding=10, style="App.TFrame")
        frame.pack(fill=tk.BOTH, expand=True)

        header = ttk.Label(frame, text="Tests werden für die ausgewählten Projekte ausgeführt:", style="App.TLabel")
        header.pack(fill=tk.X)
        info = ttk.Label(frame, text=(
            "Hinweis: In der Übersicht unten werden nur fehlgeschlagene Tests angezeigt."), style="Muted.TLabel")
        # Make wrapping and alignment consistent with other texts; avoid oversized expand box
        info.pack(anchor=tk.W, fill=tk.X, pady=(2, 6))
        bind_wraplength_to_parent(info, frame)
        # Hinweis bei Mehrfachauswahl + Link zur ReadMe
        if len(self.projects) > 1:
            note = ttk.Label(frame, text=(
                "Hinweis: Bei Auswahl mehrerer Projekte werden bestimmte Test übersprungen"), style="Muted.TLabel")
            note.pack(anchor=tk.W, fill=tk.X, pady=(2,0))
            bind_wraplength_to_parent(note, frame)
            def _open_readme():
                try:
                    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                    path = os.path.join(base_dir, "AutoQ_ReadMe.md")
                    os.startfile(os.path.abspath(path))
                except Exception as e:
                    messagebox.showerror("Datei öffnen", f"Öffnen fehlgeschlagen: {e}")
            # Use a dynamic button for README, matching min size used in file_io
            create_dynamic_button(frame, "AutoQ_ReadMe", _open_readme, min_width=18).pack(anchor=tk.W)

        # LogPanel nur bei Fehlern zeigen
        self.log_panel = LogPanel(frame, title="Protokoll", height=12)
        self.log_panel.pack_forget()

        # Failure list
        self.failure_outer = ttk.LabelFrame(frame, text="Testergebnisse")
        self.failure_outer.pack_forget()
        self.fail_scroll = ScrollableFrame(self.failure_outer, height=220)
        self.fail_scroll.pack(fill=tk.BOTH, expand=True)

        # Buttons
        btns = ttk.Frame(frame, style="App.TFrame")
        btns.pack(fill=tk.X, pady=(10,0))
        # Fortschrittsanzeige (indeterminiert) während der Tests
        self._progress = ttk.Progressbar(btns, mode='indeterminate')
        self._progress.pack(side=tk.LEFT, padx=(0,8))
        ttk.Button(btns, text="Schließen", command=self._on_close, style="App.TButton").pack(side=tk.RIGHT)

        # Save geometry on resize
        def _save_geometry(event=None):
            if self.root is not None:
                geom = self.root.winfo_geometry()
                try:
                    settings.window_geometry_test_runner = geom
                except Exception:
                    pass
        self.root.bind("<Configure>", _save_geometry)

        # Kick off immediately
        self._run_tests_async()
        self.root.mainloop()

    def _on_close(self):
        # Save geometry before closing
        try:
            from .ui_util import UserSettings
            settings = UserSettings()
            if self.root is not None:
                geom = self.root.winfo_geometry()
                settings.window_geometry_test_runner = geom
        except Exception:
            pass
        if self.root is not None:
            self.root.destroy()

    def _append_log(self, line: str) -> None:
        # Nur puffern; Anzeige erfolgt bei Fehlern
        if not hasattr(self, "_log_buffer"):
            self._log_buffer = []
        self._log_buffer.append(line)
        if getattr(self, "_show_logs", False) and self.log_panel:
            self.log_panel.append(line)

    def _archive_previous_results(self, pid: str) -> str:
        cfg_local = load_config()
        cfg_local = {**cfg_local, 'projectRoot': self.project_root}
        outdir = get_test_results_dir(pid, cfg_local)
        os.makedirs(outdir, exist_ok=True)
        try:
            existing_csvs = [n for n in os.listdir(outdir) if n.lower().endswith('.csv')]
        except Exception:
            existing_csvs = []
        if existing_csvs:
            try:
                from datetime import datetime
                stamp = datetime.now().strftime('%d%m%Y_%H%M%S')
                archive_dir = os.path.join(outdir, f"old_{stamp}")
                os.makedirs(archive_dir, exist_ok=True)
                import shutil
                for name in existing_csvs:
                    src = os.path.join(outdir, name)
                    try:
                        shutil.move(src, os.path.join(archive_dir, name))
                    except Exception:
                        try:
                            shutil.copy2(src, os.path.join(archive_dir, name))
                            os.remove(src)
                        except Exception:
                            pass
            except Exception:
                pass
        return outdir

    def _run_tests_async(self) -> None:
        # Start progress indicator
        try:
            if hasattr(self, '_progress') and self._progress:
                self._progress.start(12)
        except Exception:
            pass
        def worker():
            any_errors = False
            for pid in self.projects:
                self._append_log(f"\n--- Tests für {pid} starten ---\n")
                try:
                    outdir = self._archive_previous_results(pid)
                except Exception:
                    outdir = None
                try:
                    # Resolve script path from this package when not absolute
                    script_path = self.tests_script
                    if not os.path.isabs(script_path):
                        script_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), script_path)
                    if getattr(sys, 'frozen', False):
                        cmd = [sys.executable, "--tests", "--db", self.db_path, "--project", pid]
                        # In frozen mode, extra args may not be forwarded, but harmless to include
                        if len(self.projects) > 1:
                            cmd.append("--skip-multi-sensitive-tests")
                    else:
                        cmd = [sys.executable, script_path, "--db", self.db_path, "--project", pid]
                        if len(self.projects) > 1:
                            cmd.append("--skip-multi-sensitive-tests")
                    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=self.project_root, text=True)
                    assert proc.stdout is not None
                    for line in proc.stdout:
                        self._append_log(line)
                    rc = proc.wait()
                    if rc != 0:
                        any_errors = True
                    self._append_log(f"Tests für {pid} abgeschlossen.\n")
                except Exception as ex:
                    any_errors = True
                    self._append_log(f"FEHLER beim Ausführen der Tests für {pid}: {ex}\n")
            self._append_log("\nAlle Tests abgeschlossen.\n")
            if self.root:
                def _after():
                    # Stop progress indicator
                    try:
                        if hasattr(self, '_progress') and self._progress:
                            self._progress.stop()
                            self._progress.pack_forget()
                    except Exception:
                        pass
                    # Bei Fehlern Protokoll einblenden
                    if any_errors and self.log_panel:
                        self._show_logs = True
                        self.log_panel.pack(fill=tk.BOTH, expand=False, pady=(10, 0))
                        for l in getattr(self, "_log_buffer", []):
                            self.log_panel.append(l)
                    self._render_failures()
                self.root.after(0, _after)
        threading.Thread(target=worker, daemon=True).start()

    def _render_failures(self) -> None:
        # Clear existing
        if not self.root or not self.failure_outer or not self.fail_scroll:
            return
        inner = self.fail_scroll.inner
        for w in inner.winfo_children():
            w.destroy()
        any_content = False
        cfg = load_config()
        cfg_local = dict(cfg)
        cfg_local['projectRoot'] = self.project_root
        for pid in self.projects:
            base_results_dir = get_test_results_dir(pid, cfg_local)
            latest_dir = os.path.join(base_results_dir, "latest")
            try:
                os.makedirs(base_results_dir, exist_ok=True)
                os.makedirs(latest_dir, exist_ok=True)
            except Exception:
                pass
            fail_csvs = []
            if os.path.isdir(latest_dir):
                fail_csvs = [f for f in os.listdir(latest_dir) if f.lower().endswith('.csv')]
            proj_frame = ttk.Frame(inner, style="App.TFrame")
            proj_frame.pack(fill=tk.X, pady=(4,2))
            header_row = ttk.Frame(proj_frame, style="App.TFrame")
            header_row.pack(fill=tk.X)
            def open_folder_top(d=latest_dir, project_name=pid):
                if not os.path.isdir(d):
                    messagebox.showinfo("Ordner", f"Kein Testergebnis-Ordner für {pid}.")
                    return
                try:
                    os.startfile(os.path.abspath(d))
                except Exception as e:
                    messagebox.showerror("Ordner öffnen", f"Öffnen fehlgeschlagen: {d}: {e}")
            create_dynamic_button(header_row, pid, open_folder_top).pack(side=tk.LEFT, padx=(8,0))
            for f in sorted(fail_csvs):
                file_path = os.path.join(latest_dir, f)
                row = ttk.Frame(proj_frame, style="App.TFrame")
                row.pack(fill=tk.X)
                # Zeilenanzahl und Delta berechnen
                zeilen = "?"
                delta = None
                try:
                    # Zeilen zählen (ohne Header)
                    import csv
                    with open(file_path, 'r', encoding='utf-8', newline='') as fh:
                        r = csv.reader(fh)
                        count = -1
                        for i, _ in enumerate(r):
                            count = i
                        zeilen = str(max(count, 0))
                except Exception:
                    pass
                # Vorherige Datei suchen für Delta
                try:
                    import re
                    old_dirs = [d for d in os.listdir(base_results_dir) if d.startswith('old_') and os.path.isdir(os.path.join(base_results_dir, d))]
                    # Jüngste old_-Mappe wählen
                    def _stamp(d):
                        return os.path.getmtime(os.path.join(base_results_dir, d))
                    old_dirs.sort(key=_stamp, reverse=True)
                    prev_path = None
                    for od in old_dirs:
                        candidate = os.path.join(base_results_dir, od, f)
                        if os.path.exists(candidate):
                            prev_path = candidate
                            break
                    if prev_path:
                        prev_count = None
                        try:
                            import csv as _csv
                            with open(prev_path, 'r', encoding='utf-8', newline='') as pfh:
                                rr = _csv.reader(pfh)
                                pc = -1
                                for i, _ in enumerate(rr):
                                    pc = i
                                prev_count = max(pc, 0)
                        except Exception:
                            prev_count = None
                        if prev_count is not None:
                            delta = int(zeilen) - prev_count if isinstance(zeilen, str) and zeilen.isdigit() else None
                except Exception:
                    pass
                meta = f" (Zeilen: {zeilen}"
                if isinstance(delta, int):
                    meta += f", Δ: {delta}"
                meta += ")"
                def open_fp(p=file_path):
                    try:
                        os.startfile(os.path.abspath(p))
                    except Exception as e:
                        messagebox.showerror("Datei öffnen", f"Öffnen fehlgeschlagen: {p}: {e}")
                # Button statt Link, mit dynamischer Breite basierend auf Dateinamen (ohne .csv Endung)
                display_name, _ext = os.path.splitext(f)
                create_dynamic_button(row, display_name, lambda p=file_path: open_fp(p)).pack(side=tk.LEFT, padx=(8,0))
                # Metadaten als dezenter Text daneben
                ttk.Label(row, text=meta, style="Muted.TLabel").pack(side=tk.LEFT, padx=(6,0))
                any_content = True
        if any_content:
            self.failure_outer.pack(fill=tk.BOTH, expand=False, pady=(10,0))
        else:
            self.failure_outer.pack_forget()
