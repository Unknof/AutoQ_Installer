import os
import sys
from typing import Optional, Union, Tuple, Dict

import pandas as pd


def xlsx_to_csv(fpath: str, sheet: Optional[Union[int, str]] = None, spath: Optional[str] = None) -> str:
    """Convert an .xlsx file to .csv.

    Parameters:
    - fpath: path to the input .xlsx file
    - sheet: sheet index (1-based) or sheet name; defaults to 1
    - spath: output .csv path; defaults to same name as input with .csv extension

    Returns:
    - The output .csv file path
    """
    if not os.path.exists(fpath):
        raise FileNotFoundError(f"Input file not found: {fpath}")
    if not fpath.lower().endswith(".xlsx"):
        raise ValueError("fpath must be an .xlsx file")

    # Default sheet: 1 (Excel is 1-based for user-facing sheets)
    sheet_arg = sheet if sheet is not None else 1

    # Default output path: place under db_output, same filename with .csv
    if spath is None:
        base_name = os.path.splitext(os.path.basename(fpath))[0]
        spath = os.path.join("db_output", base_name + ".csv")
    else:
        # If a relative output path is provided, nest it under db_output
        if not os.path.isabs(spath):
            spath = os.path.join("db_output", spath)

    # Pandas uses 0-based sheet index; map int accordingly
    if isinstance(sheet_arg, int):
        if sheet_arg < 1:
            raise ValueError("sheet index must be >= 1")
        sheet_name = sheet_arg - 1
    else:
        sheet_name = sheet_arg  # name string

    # Read all cells as text to preserve formatting like '4.2020' in Period/Year
    df = pd.read_excel(fpath, sheet_name=sheet_name, dtype=str)
    df.to_csv(spath, index=False)
    return spath


def _main(argv: list[str]) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Convert .xlsx to .csv or import a project by ID")
    sub = parser.add_subparsers(dest="cmd")

    # Simple one-off conversion (backward compatible)
    p_conv = sub.add_parser("convert", help="Convert a single .xlsx to .csv")
    p_conv.add_argument("fpath", help="Path to .xlsx file")
    p_conv.add_argument("spath", nargs="?", help="Output .csv path (optional)")
    p_conv.add_argument("--sheet", help="Sheet name or 1-based index (optional)")

    # Project import: finds two Excel files and emits three CSVs
    p_imp = sub.add_parser("project", help="Import a project's Excel files -> CSVs")
    p_imp.add_argument("project_id", help="Project ID (e.g. VOKK)")
    p_imp.add_argument("--path", dest="base_path", default=None, help="Base folder to search (default: current dir)")

    # Default to project mode if only --project-like args are used; else convert
    if not argv:
        parser.print_help()
        return 1
    args = parser.parse_args(argv)

    if args.cmd == "convert" or (args.cmd is None and hasattr(args, "fpath")):
        # Convert mode
        sheet: Optional[Union[int, str]] = None
        if getattr(args, "sheet", None) is not None:
            try:
                sheet = int(args.sheet)
            except ValueError:
                sheet = args.sheet
        out = xlsx_to_csv(args.fpath, sheet=sheet, spath=getattr(args, "spath", None))
        print(out)
        return 0

    if args.cmd == "project":
        res = import_project_excels(args.project_id, base_path=args.base_path)
        print("Created CSVs:")
        for k, v in res.items():
            print(f"  {k}: {v}")
        return 0

    parser.print_help()
    return 1


def _candidate_paths(base: str) -> Tuple[str, ...]:
    # Search order: provided base, and base/Excel_Source_Files
    return (
        base,
        os.path.join(base, "Excel_Source_Files"),
    )


def _find_existing(paths: Tuple[str, ...], filename: str) -> Optional[str]:
    for p in paths:
        fp = os.path.join(p, filename)
        if os.path.isfile(fp):
            return fp
    return None


def import_project_excels(project_id: str, base_path: Optional[str] = None) -> Dict[str, str]:
    """Find and convert required Excel files for a project ID.

    Looks for two files:
    - DB-Daten-{ProjectID}.xlsx (sheet 1 -> Daten.csv, sheet 2 -> ChangeRequests.csv)
    - DE-{ProjectID}-MES.xlsx (sheet 2 -> MES.csv)

    Files are searched under `base_path` (default: cwd) and `base_path/Excel_Source_Files`.
    Outputs CSVs into `db_output/{ProjectID}/{ProjectID}_SourceData/` creating the folder if missing.

    Returns a dict with keys: Daten, ChangeRequests, MES -> created CSV paths.
    """
    pid = (project_id or "").strip()
    if not pid or len(pid) < 1:
        raise ValueError("project_id is required")
    pid_up = pid.upper()

    root = base_path if base_path is not None else os.getcwd()
    search_roots = _candidate_paths(root)

    # Expected filenames (use uppercased PID)
    from config import load_config
    cfg = load_config()
    daten_name = cfg["datenFilePattern"].replace("{PROJECT}", pid_up)
    mes_name = cfg["mesFilePattern"].replace("{PROJECT}", pid_up)

    daten_xlsx = _find_existing(search_roots, daten_name)
    mes_xlsx = _find_existing(search_roots, mes_name)

    missing = []
    if not daten_xlsx:
        missing.append(daten_name)
    if not mes_xlsx:
        missing.append(mes_name)
    if missing:
        sr = " | ".join(search_roots)
        raise FileNotFoundError(f"Missing required files: {', '.join(missing)}. Looked in: {sr}")

    # Always write project source CSVs under db_output
    out_dir = os.path.join(root, "db_output", pid_up, f"{pid_up}{cfg['sourceDataSuffix']}")
    os.makedirs(out_dir, exist_ok=True)

    # Convert: Daten.xlsx -> first sheet to Daten.csv, second to ChangeRequests.csv
    daten_csv = os.path.join(out_dir, "Daten.csv")
    cr_csv = os.path.join(out_dir, "ChangeRequests.csv")
    # Type-narrow after existence checks
    assert daten_xlsx is not None
    assert mes_xlsx is not None
    xlsx_to_csv(daten_xlsx, sheet=1, spath=daten_csv)
    xlsx_to_csv(daten_xlsx, sheet=2, spath=cr_csv)

    # Convert: MES.xlsx -> second sheet to MES.csv
    mes_csv = os.path.join(out_dir, "MES.csv")
    xlsx_to_csv(mes_xlsx, sheet=2, spath=mes_csv)

    return {"Daten": daten_csv, "ChangeRequests": cr_csv, "MES": mes_csv}


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
