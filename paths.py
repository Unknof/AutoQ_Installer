import os
from typing import Tuple

def get_source_dirs(project_id: str, base_dir: str | None = None) -> Tuple[str, str]:
    """Return (excel_dir, source_dir) for a project.
    excel_dir uses config default relative to CWD; source_dir under db_output/{PID}/{PID}_SourceData.
    """
    pid = project_id.upper()
    root = base_dir if base_dir is not None else os.getcwd()
    excel_dir = os.path.join(root, "Excel_Source_Files")
    proj_root = os.path.join(root, "db_output", pid)
    source_dir = os.path.join(proj_root, f"{pid}_SourceData")
    return excel_dir, source_dir