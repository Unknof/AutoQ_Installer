import os
from typing import Optional
from config import load_config
from xlsx_to_csv import xlsx_to_csv

def prepare_csvs(project_id: Optional[str], source_dir: str, config_path: str = "config.json") -> None:
    """Convert known Excel inputs into CSVs in source_dir when present and stale.
    Safe no-op when files missing.
    """
    if not project_id:
        return
    # Load config (path parameter no longer used; load_config resolves location)
    cfg = load_config()
    pid = project_id.upper()
    base_dir = os.path.dirname(os.path.abspath(source_dir))
    # Honor EXCEL_SOURCE_DIR env if provided by UI
    env_excel = os.environ.get("EXCEL_SOURCE_DIR")
    search_roots = [
        base_dir,
        os.path.join(base_dir, cfg.get("excelSourceDir", "Excel_Source_Files")),
    ]
    if env_excel:
        search_roots.insert(0, env_excel)
    # Also consider CWD and CWD/Excel_Source_Files
    search_roots.extend([
        os.getcwd(),
        os.path.join(os.getcwd(), cfg.get("excelSourceDir", "Excel_Source_Files")),
    ])
    daten_xlsx = None
    mes_xlsx = None
    daten_name = cfg["datenFilePattern"].replace("{PROJECT}", pid)
    mes_name = cfg["mesFilePattern"].replace("{PROJECT}", pid)
    for root in search_roots:
        cand = os.path.join(root, daten_name)
        if os.path.isfile(cand):
            daten_xlsx = cand
            break
    for root in search_roots:
        cand = os.path.join(root, mes_name)
        if os.path.isfile(cand):
            mes_xlsx = cand
            break
    os.makedirs(source_dir, exist_ok=True)
    def _needs_convert(xlsx_path: str, csv_path: str) -> bool:
        if not os.path.isfile(csv_path):
            return True
        try:
            return os.path.getmtime(xlsx_path) > os.path.getmtime(csv_path)
        except Exception:
            return True
    if daten_xlsx:
        daten_csv = os.path.join(source_dir, "Daten.csv")
        cr_csv = os.path.join(source_dir, "ChangeRequests.csv")
        if _needs_convert(daten_xlsx, daten_csv):
            xlsx_to_csv(daten_xlsx, sheet=1, spath=daten_csv)
        if _needs_convert(daten_xlsx, cr_csv):
            xlsx_to_csv(daten_xlsx, sheet=2, spath=cr_csv)
    if mes_xlsx:
        mes_csv = os.path.join(source_dir, "MES.csv")
        if _needs_convert(mes_xlsx, mes_csv):
            xlsx_to_csv(mes_xlsx, sheet=2, spath=mes_csv)