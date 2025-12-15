import json
import os
from typing import Any, Dict

DEFAULT_CONFIG = { 
    "excelSourceDir": "Excel_Source_Files",
    "projectRoot": None,
    "exportEnabled": True,
    "logLevel": "INFO",
    # Filename patterns and suffixes with sensible defaults to avoid KeyErrors
    "projectFilePrefix": "DB-Daten-",
    "datenFilePattern": "DB-Daten-{PROJECT}.xlsx",
    "mesFilePattern": "MES-{PROJECT}.xlsx",
    "sourceDataSuffix": "_SourceData",
    "testResultsSuffix": "_testResults",
}

def load_config() -> Dict[str, Any]:
    import json, os
    # Enforce config.json exists in the same directory as this module
    module_dir = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(module_dir, 'config.json')
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Required config.json not found next to config.py at: {path}")
    with open(path, 'r', encoding='utf-8') as f:
        cfg: Dict[str, Any] = json.load(f)
    # Enforce required keys for runtime
    required = [
        'excelSourceDir',
        'projectFilePrefix',
        'datenFilePattern',
        'mesFilePattern',
        'sourceDataSuffix',
        'testResultsSuffix'
    ]
    missing = [k for k in required if k not in cfg or cfg.get(k) in (None, '')]
    if missing:
        raise KeyError(
            f"Missing required config keys in {path}: {', '.join(missing)}"
        )
    return cfg

def get_source_dirs(project_id: str, cfg: Dict[str, Any]) -> tuple[str, str]:
    """Return (excel_dir, source_dir) for a project using config.json overrides.
    - projectRoot: base directory; defaults to CWD if null.
    - excelSourceDir: relative name under base.
    - source_dir: db_output/{PID}/{PID}_SourceData under base.
    """
    pid = project_id.upper()
    base = cfg.get("projectRoot") or os.getcwd()
    excel_dir = os.path.join(base, cfg.get("excelSourceDir", "Excel_Source_Files"))
    proj_root = os.path.join(base, "db_output", pid)
    source_dir = os.path.join(proj_root, f"{pid}{cfg['sourceDataSuffix']}")
    return excel_dir, source_dir

def get_project_dirs(project_id: str, cfg: Dict[str, Any]) -> Dict[str, str]:
    pid = project_id.upper()
    base = cfg.get("projectRoot") or os.getcwd()
    proj_root = os.path.join(base, "db_output", pid)
    return {
        "projectRoot": proj_root,
        "sourceData": os.path.join(proj_root, f"{pid}{cfg['sourceDataSuffix']}")
    }

def get_test_results_dir(project_id: str, cfg: Dict[str, Any]) -> str:
    pid = project_id.upper()
    base = cfg.get("projectRoot") or os.getcwd()
    proj_root = os.path.join(base, "db_output", pid)
    return os.path.join(proj_root, f"{pid}{cfg['testResultsSuffix']}")

def get_exports_dir(project_id: str, cfg: Dict[str, Any]) -> str:
    pid = project_id.upper()
    base = cfg.get("projectRoot") or os.getcwd()
    proj_root = os.path.join(base, "db_output", pid)
    return os.path.join(proj_root, f"{pid}_exports")