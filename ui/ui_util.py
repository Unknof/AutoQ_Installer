import os
import re
import json
import tkinter as tk
from tkinter import ttk
from typing import List, Optional, Dict, Any
from tkinter import messagebox

from config import load_config

COLORS: Dict[str, str] = {
    "bg": "#F7F9FB",
    "accent": "#FF7900",
    "primary": "#1A7F37",
    "ink": "#0F172A",
    "muted": "#64748B",
    "link": "#0A66C2",
}

# --------------------------
# Theming
# --------------------------

def apply_theme(style: ttk.Style) -> None:
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure("App.TFrame", background=COLORS["bg"]) 
    style.configure("App.TLabel", background=COLORS["bg"], foreground=COLORS["ink"]) 
    style.configure("Muted.TLabel", background=COLORS["bg"], foreground=COLORS["muted"]) 
    style.configure("Accent.TLabel", background=COLORS["bg"], foreground=COLORS["accent"], font=("Segoe UI", 11, "bold"))
    style.configure("App.TButton", padding=6)
    style.map(
        "App.TButton",
        background=[("pressed", COLORS["accent"]), ("active", COLORS["accent"])],
        foreground=[("pressed", "white"), ("active", "white")],
    )

# --------------------------
# User settings
# --------------------------

class UserSettings:
    @property
    def window_geometry_fileio(self) -> Optional[str]:
        return self._data.get('window_geometry_fileio')

    @window_geometry_fileio.setter
    def window_geometry_fileio(self, v: Optional[str]) -> None:
        if v is None:
            self._data.pop('window_geometry_fileio', None)
        else:
            self._data['window_geometry_fileio'] = v
        self.save()

    @property
    def window_geometry_test_runner(self) -> Optional[str]:
        return self._data.get('window_geometry_test_runner')

    @window_geometry_test_runner.setter
    def window_geometry_test_runner(self, v: Optional[str]) -> None:
        if v is None:
            self._data.pop('window_geometry_test_runner', None)
        else:
            self._data['window_geometry_test_runner'] = v
        self.save()
    def __init__(self):
        self._path = self._get_config_path()
        self._data: Dict[str, Any] = {}
        self._load()

    @staticmethod
    def _get_config_dir() -> str:
        appdata = os.environ.get('APPDATA')
        if appdata:
            base = os.path.join(appdata, 'SiemensHealthineers', 'AUTOQ')
        else:
            base = os.path.join(os.path.expanduser('~'), '.config', 'SiemensHealthineers', 'AUTOQ')
        os.makedirs(base, exist_ok=True)
        return base

    @classmethod
    def _get_config_path(cls) -> str:
        return os.path.join(cls._get_config_dir(), 'settings.json')

    def _load(self) -> None:
        try:
            with open(self._path, 'r', encoding='utf-8') as f:
                self._data = json.load(f)
        except Exception:
            self._data = {}

    def save(self) -> None:
        try:
            with open(self._path, 'w', encoding='utf-8') as f:
                json.dump(self._data, f, indent=2)
        except Exception:
            pass

    # typed helpers
    @property
    def excel_source_dir(self) -> Optional[str]:
        return self._data.get('excel_source_dir')

    @excel_source_dir.setter
    def excel_source_dir(self, v: Optional[str]) -> None:
        if v is None:
            self._data.pop('excel_source_dir', None)
        else:
            self._data['excel_source_dir'] = v
        self.save()

    @property
    def project_root_dir(self) -> Optional[str]:
        return self._data.get('project_root_dir')

    @project_root_dir.setter
    def project_root_dir(self, v: Optional[str]) -> None:
        if v is None:
            self._data.pop('project_root_dir', None)
        else:
            self._data['project_root_dir'] = v
        self.save()

    @property
    def window_geometry(self) -> Optional[str]:
        return self._data.get('window_geometry')

    @window_geometry.setter
    def window_geometry(self, v: Optional[str]) -> None:
        if v is None:
            self._data.pop('window_geometry', None)
        else:
            self._data['window_geometry'] = v
        self.save()

# --------------------------
# Widgets
# --------------------------

class _ToolTip:
    def __init__(self, widget: tk.Widget, text: str, delay_ms: int = 500):
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self._id = None
        self._tip = None
        widget.bind("<Enter>", self._schedule)
        widget.bind("<Leave>", self._hide)
        widget.bind("<Destroy>", self._hide)

    def _schedule(self, event=None):
        self._cancel()
        self._id = self.widget.after(self.delay_ms, self._show)

    def _show(self):
        if self._tip or not self.text:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5
        self._tip = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        label = ttk.Label(tw, text=self.text, background="#ffffe0", relief=tk.SOLID, borderwidth=1, padding=(6, 4))
        label.pack()

    def _hide(self, event=None):
        self._cancel()
        if self._tip is not None:
            try:
                self._tip.destroy()
            finally:
                self._tip = None

    def _cancel(self):
        if self._id is not None:
            try:
                self.widget.after_cancel(self._id)
            finally:
                self._id = None

class ScrollableFrame(ttk.Frame):
    def __init__(self, master, height: Optional[int] = None, *args, **kwargs):
        super().__init__(master, *args, **kwargs)
        self.canvas = tk.Canvas(self)
        # Configure after init to keep type checkers calm
        self.canvas.configure(borderwidth=0, highlightthickness=0)
        if height is not None:
            # Accept string value for broad compatibility
            self.canvas.configure(height=str(height))
        self.vscroll = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self._inner_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.vscroll.set)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.vscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.inner.bind("<Configure>", self._on_inner_config)
        self.bind("<Configure>", self._on_self_config)

    def _on_inner_config(self, _e=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_self_config(self, e):
        self.canvas.itemconfigure(self._inner_id, width=e.width - self.vscroll.winfo_width())

class LogPanel(ttk.LabelFrame):
    def __init__(self, master, title: str = "Logs", height: int = 12):
        super().__init__(master, text=title)
        self.text = tk.Text(self, height=height, wrap=tk.WORD)
        self.scroll = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.text.yview)
        self.text.configure(yscrollcommand=self.scroll.set)
        self.text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.scroll.pack(side=tk.RIGHT, fill=tk.Y)

    def append(self, line: str) -> None:
        self.text.insert(tk.END, line)
        self.text.see(tk.END)

    def clear(self) -> None:
        self.text.delete("1.0", tk.END)

# --------------------------
# Helpers
# --------------------------

def create_dynamic_button(parent: tk.Widget, text: str, command, style: str = "App.TButton",
                          min_width: int = 8, max_width: int = 40) -> ttk.Button:
    """Create a ttk.Button with width based on text length (in character units).

    - Width is clamped between min_width and max_width.
    - Use for filenames or test names of varying length.
    """
    try:
        width = len(text)
    except Exception:
        width = min_width
    if width < min_width:
        width = min_width
    if width > max_width:
        width = max_width
    btn = ttk.Button(parent, text=text, command=command, style=style)
    try:
        btn.configure(width=width)
    except Exception:
        pass
    return btn

def bind_wraplength_to_parent(label: ttk.Label, parent: tk.Widget, padding: int = 16, min_width: int = 240) -> None:
    """Bind a label's wraplength to the parent width to avoid clipping.

    - Ensures a sensible minimum wrap width to prevent overly narrow columns.
    - Sets left justification for consistent alignment.
    """
    try:
        label.configure(justify=tk.LEFT)
    except Exception:
        pass
    def _on_resize(_e=None):
        try:
            w = parent.winfo_width()
            if w and w > 0:
                wrap = max(min_width, w - padding)
                label.configure(wraplength=wrap)
        except Exception:
            pass
    try:
        parent.bind("<Configure>", _on_resize)
    except Exception:
        pass
    # Initialize once using current parent width or the minimum
    try:
        current = parent.winfo_width()
    except Exception:
        current = 0
    wrap = max(min_width, (current - padding) if current and current > 0 else min_width)
    try:
        label.configure(wraplength=wrap)
    except Exception:
        pass

def create_resizable_text(master, height: int = 6) -> tk.Text:
    """Create a Text widget with word wrap and vertical scrollbar that resizes."""
    outer = ttk.Frame(master, style="App.TFrame")
    text = tk.Text(outer, height=height, wrap='word')
    scroll = ttk.Scrollbar(outer, orient=tk.VERTICAL, command=text.yview)
    text.configure(yscrollcommand=scroll.set)
    text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    scroll.pack(side=tk.RIGHT, fill=tk.Y)
    return text

def _get_project_file_prefix() -> str:
    cfg = load_config()
    return cfg.get("projectFilePrefix", "DB-Daten-")

def scan_project_ids(excel_dir: str) -> List[str]:
    if not os.path.isdir(excel_dir):
        return []
    ids = set()
    prefix = _get_project_file_prefix()
    pattern = re.compile(rf"^{re.escape(prefix)}([A-Za-z0-9_-]+)")
    for name in os.listdir(excel_dir):
        m = pattern.match(name)
        if m:
            ids.add(m.group(1).upper())
    return sorted(ids)

def _missing_project_files(excel_dir: str, project_id: str) -> List[str]:
    cfg = load_config()
    daten_pat = cfg.get("datenFilePattern", "DB-Daten-{PROJECT}.xlsx")
    mes_pat = cfg.get("mesFilePattern", "MES-{PROJECT}.xlsx")
    expected = [
        daten_pat.replace("{PROJECT}", project_id),
        mes_pat.replace("{PROJECT}", project_id),
    ]
    missing = []
    for name in expected:
        if not os.path.exists(os.path.join(excel_dir, name)):
            missing.append(name)
    return missing

# --------------------------
# Simple folder dialogs
# --------------------------

def ask_directory(initial: Optional[str], title: str) -> Optional[str]:
    import tkinter.filedialog as fd
    try:
        return fd.askdirectory(initialdir=initial or os.getcwd(), title=title)
    except Exception:
        return None
