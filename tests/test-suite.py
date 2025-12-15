import os
import sys
import argparse
import sqlite3
import pandas as pd
from typing import List, Tuple, Optional, Set

# Clean rebuilt test suite

def connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def ensure_dir(path: str):
    os.makedirs(path, exist_ok=True)

def sanitize_filename(name: str) -> str:
    invalid = set('<>:"/\\|?*')
    return ''.join(ch for ch in name if ch not in invalid)

def create_project_scoped_temp_views(conn: sqlite3.Connection, project_id: str) -> None:
        """Create TEMP views that restrict data to the given project by DB ID/ID_Full prefix.
        This shadows main tables in the temp schema so all queries automatically scope to the project.
        """
        prefix = (project_id or '').upper().replace("'", "''")
        if not prefix:
                return
        like = f"'{prefix}%'"
        sql = f"""
        DROP VIEW IF EXISTS temp.MES;
        CREATE TEMP VIEW MES AS
            SELECT * FROM main.MES WHERE CAST(COALESCE([DB ID], '') AS TEXT) LIKE {like};

        DROP VIEW IF EXISTS temp.DatenbankID;
        CREATE TEMP VIEW DatenbankID AS
            SELECT * FROM main.DatenbankID WHERE CAST(COALESCE(ID_Full, '') AS TEXT) LIKE {like};

        DROP VIEW IF EXISTS temp.Costs;
        CREATE TEMP VIEW Costs AS
            SELECT * FROM main.Costs WHERE CAST(COALESCE(ID_Full, '') AS TEXT) LIKE {like};

        DROP VIEW IF EXISTS temp.ChangeRequest;
        CREATE TEMP VIEW ChangeRequest AS
            SELECT * FROM main.ChangeRequest WHERE CAST(COALESCE(ID_Full, '') AS TEXT) LIKE {like};

        DROP VIEW IF EXISTS temp.ChangeCosts;
        CREATE TEMP VIEW ChangeCosts AS
            SELECT cc.*
            FROM main.ChangeCosts cc
            JOIN ChangeRequest cr ON cr.CR_ID = cc.CR_ID;

        DROP VIEW IF EXISTS temp.Device;
        CREATE TEMP VIEW Device AS
            SELECT * FROM main.Device WHERE CAST(COALESCE(ID_Full, '') AS TEXT) LIKE {like};

        -- Device_Info and Device_Info_Profitcenter are referenced via Device joins, no direct scoping needed

        DROP VIEW IF EXISTS temp.POB;
        CREATE TEMP VIEW POB AS
            SELECT * FROM main.POB WHERE CAST(COALESCE(ID_Full, '') AS TEXT) LIKE {like};

        DROP VIEW IF EXISTS temp.ChangePOB;
        CREATE TEMP VIEW ChangePOB AS
            SELECT cp.*
            FROM main.ChangePOB cp
            JOIN ChangeRequest cr ON cr.CR_ID = cp.CR_ID;
        """
        conn.executescript(sql)

class SqlTest:
    def __init__(self, name: str, query: str, params: Tuple = ()):  # params default empty
        self.name = name
        self.query = query
        self.params = params
    def run(self, conn: sqlite3.Connection, out_dir: str, allowed_ids: Optional[Set[str]] = None) -> Tuple[bool, int]:
        df = pd.read_sql_query(self.query, conn, params=self.params)
        # Optional project filtering: keep rows whose ID matches allowed list
        if allowed_ids:
            col = None
            for candidate in ("DB ID", "ID_Full", "DB_ID"):
                if candidate in df.columns:
                    col = candidate
                    break
            if col:
                df = df[df[col].astype(str).isin(allowed_ids)]
        count = len(df)
        ok = count == 0
        if not ok:
            ensure_dir(out_dir)
            out_path = os.path.join(out_dir, f"{sanitize_filename(self.name)}.csv")
            df_sorted = _sorted_by_id_components(df)
            df_sorted.to_csv(out_path, index=False)
        return ok, count

def _sorted_by_id_components(df: pd.DataFrame) -> pd.DataFrame:
    """If the DataFrame has an ID column (DB ID/DB_ID/ID_Full),
    sort by the numeric substrings after the first two dots.
    Example: 'VOKK.900.1.SHS.EQ' -> sort by (900, 1).
    Rows without parseable numbers keep original relative order at the end.
    """
    # Normalize possible column names
    id_col = None
    for candidate in ('DB ID', 'DB_ID', 'ID_Full'):
        if candidate in df.columns:
            id_col = candidate
            break
    if not id_col:
        return df

    s = df[id_col].astype(str)
    # Extract n1 and n2 as numbers using pandas string ops
    # Pattern: start -> any up to first dot -> (digits) -> dot -> (digits)
    extracted = s.str.extract(r'^[^.]+\.(\d+)\.(\d+)')
    if extracted is None or extracted.empty:
        return df
    df['_n1'] = pd.to_numeric(extracted[0], errors='coerce')
    df['_n2'] = pd.to_numeric(extracted[1], errors='coerce')
    parsed_mask = df['_n1'].notna() & df['_n2'].notna()
    parsed = df[parsed_mask].sort_values(by=['_n1', '_n2'], kind='mergesort')
    unparsed = df[~parsed_mask]
    result = pd.concat([parsed, unparsed], ignore_index=True)
    return result.drop(columns=['_n1', '_n2'])


TESTS: List[SqlTest] = [
    SqlTest(
        name="Sales Order Status Check",
        query=("SELECT * FROM MES WHERE COALESCE(TRIM([VBAK-Contract Status]), '') == 'P' AND COALESCE(TRIM([Sales Order]), '') LIKE '56%';"),
    ),
    SqlTest(
        name="MES DB Profitcenter Mismatch",
        query=("""
            WITH MesDistinct AS (
                SELECT DISTINCT TRIM(m."DB ID") AS ID_Full, TRIM(m."Profit Center") AS MES_Profitcenter
                FROM MES m
                WHERE TRIM(COALESCE(m."DB ID",'')) <> ''
                  AND TRIM(COALESCE(m."Profit Center",'')) <> ''
            ), DbProfit AS (
                SELECT d.ID_Full, TRIM(dip.Profitcenter) AS DB_Profitcenter
                FROM Device d
                JOIN Device_Info_Profitcenter dip ON dip.Device_Info_ID = d.Device_Info_ID
                GROUP BY d.ID_Full, dip.Profitcenter
            ), Mismatch AS (
                SELECT m.ID_Full, m.MES_Profitcenter, dp.DB_Profitcenter
                FROM MesDistinct m
                JOIN DbProfit dp ON dp.ID_Full = m.ID_Full
                WHERE dp.DB_Profitcenter <> m.MES_Profitcenter
            )
            SELECT ID_Full AS DB_ID, MES_Profitcenter AS MES_Profitcenter, DB_Profitcenter AS DB_Profitcenter
            FROM Mismatch
            ORDER BY DB_ID, MES_Profitcenter, DB_Profitcenter;
        """)
    ),
    SqlTest(
        name="MES Device Name",
        query=("""
            WITH MesEq AS (
                SELECT DISTINCT TRIM(m.[DB ID]) AS DB_ID, TRIM(m.Device) AS MES_Device_Name
                FROM MES m
                WHERE TRIM(COALESCE(m.Spec,'')) = 'EQ'
                  AND TRIM(COALESCE(m.Device,'')) <> ''
            ), DeviceInfoNames AS (
                SELECT DISTINCT TRIM(di.Name) AS DI_Name
                FROM Device_Info di
            ), MesMissing AS (
                SELECT me.DB_ID, me.MES_Device_Name
                FROM MesEq me
                LEFT JOIN DeviceInfoNames din ON din.DI_Name = me.MES_Device_Name
                WHERE din.DI_Name IS NULL
            )
            SELECT DISTINCT me.DB_ID,
                            me.MES_Device_Name AS MES_Device_Name,
                            TRIM(di.Name) AS DB_Device_Name
            FROM MesMissing me
            LEFT JOIN Device dv ON dv.ID_Full = me.DB_ID
            LEFT JOIN Device_Info di ON di.Device_Info_ID = dv.Device_Info_ID
            ORDER BY MES_Device_Name, DB_ID, DB_Device_Name;
        """)
    ),
    SqlTest(
        name="MES DB ID Multiple Profitcenter Details",
        query=("""
            WITH ProfitPerId AS (
                SELECT TRIM([DB ID]) AS DB_ID, TRIM([Profit Center]) AS Profitcenter
                FROM MES
                WHERE TRIM(COALESCE([DB ID],'')) <> ''
                  AND TRIM(COALESCE([Profit Center],'')) <> ''
                GROUP BY TRIM([DB ID]), TRIM([Profit Center])
            ), Multi AS (
                SELECT DB_ID
                FROM ProfitPerId
                GROUP BY DB_ID
                HAVING COUNT(*) > 1
            )
            SELECT m.[DB ID] AS DB_ID,
                   TRIM(m."Profit Center") AS Profitcenter,
                   m."Sales Order" AS Sales_Order,
                   m."Sales order item" AS Sales_Order_Item
            FROM MES m
            JOIN Multi x ON x.DB_ID = TRIM(m.[DB ID])
            WHERE TRIM(COALESCE(m."Profit Center",'')) <> ''
            ORDER BY DB_ID, Profitcenter, Sales_Order, Sales_Order_Item;
        """)
    ),
    SqlTest(
        name="EQ Device Multi Profitcenter",
        query=("""
            WITH EqDeviceProfit AS (
                SELECT dv.Device_Info_ID, di.Name, dip.Profitcenter, dip.BL
                FROM Device_Info_Profitcenter dip
                JOIN Device_Info di ON di.Device_Info_ID=dip.Device_Info_ID
                JOIN Device dv ON dv.Device_Info_ID=di.Device_Info_ID
                JOIN DatenbankID id ON id.ID_Full=dv.ID_Full
                WHERE id.Position_Type='EQ'
            ), Multi AS (
                SELECT Device_Info_ID
                FROM EqDeviceProfit
                GROUP BY Device_Info_ID
                HAVING COUNT(DISTINCT Profitcenter || '|' || BL) > 1
            )
            SELECT ep.Name AS Device_Name, ep.Profitcenter, ep.BL
            FROM EqDeviceProfit ep
            JOIN Multi m ON m.Device_Info_ID=ep.Device_Info_ID
            GROUP BY ep.Name, ep.Profitcenter, ep.BL
            ORDER BY ep.Name, ep.Profitcenter, ep.BL;
        """)
    ),
    SqlTest(
        name="Device_Info Profitcenter Coverage",
        query=("""
            -- Scope both sides to the current project by joining via Device (temp view)
            WITH EqDevices AS (
                SELECT DISTINCT di.Name AS Device_Name
                FROM Device_Info di
                JOIN Device dv ON dv.Device_Info_ID = di.Device_Info_ID
                JOIN DatenbankID id ON id.ID_Full = dv.ID_Full
                WHERE id.Position_Type = 'EQ'
                  AND TRIM(COALESCE(di.Name,'')) <> ''
            ), DeviceInfoMap AS (
                SELECT DISTINCT di.Name AS Device_Name
                FROM Device_Info_Profitcenter dip
                JOIN Device_Info di ON di.Device_Info_ID = dip.Device_Info_ID
                -- Join to Device (temp view) to restrict mapping to current project's devices
                JOIN Device dv ON dv.Device_Info_ID = di.Device_Info_ID
            )
            SELECT ed.Device_Name
            FROM EqDevices ed
            LEFT JOIN DeviceInfoMap dim ON dim.Device_Name = ed.Device_Name
            WHERE dim.Device_Name IS NULL
            ORDER BY ed.Device_Name;
        """)
    ),
    SqlTest(
        name="Plan Start Date Equals Actual Start Date Check",
        query=(
            "SELECT * FROM MES "
            "WHERE (COALESCE(TRIM([FARR-START_DATE]), '') <> '' AND TRIM([FARR-START_DATE]) <> '0' AND TRIM([FARR-START_DATE]) <> '0/0/0') "
            "AND (COALESCE(TRIM([VBAP-Planned Start-Date]), '') <> '' AND TRIM([VBAP-Planned Start-Date]) <> '0' AND TRIM([VBAP-Planned Start-Date]) <> '0/0/0') "
            "AND TRIM([FARR-START_DATE]) <> TRIM([VBAP-Planned Start-Date]);"
        ),
    ),
    SqlTest(
        name="Order Backlog Check",
        query=("SELECT [DB ID], ROUND(SUM(COALESCE([Order Entry],0)),2) AS OrderEntry_Sum, ROUND(SUM(COALESCE(Revenue,0)),2) AS Revenue_Sum, "
               "ROUND(SUM(COALESCE([Order Backlog],0)),2) AS Backlog_Sum, ROUND(SUM(COALESCE([Order Entry],0)) - SUM(COALESCE(Revenue,0)),2) AS Diff "
               "FROM MES GROUP BY [DB ID] HAVING ROUND(SUM(COALESCE([Order Entry],0)) - SUM(COALESCE(Revenue,0)),2) <> ROUND(SUM(COALESCE([Order Backlog],0)),2);"),
    ),
    SqlTest(
        name="Revenue needs Order Entry",
        query=("SELECT [DB ID], ROUND(SUM(COALESCE([Order Entry],0)),2) AS OrderEntry_Sum, ROUND(SUM(COALESCE(Revenue,0)),2) AS Revenue_Sum "
               "FROM MES GROUP BY [DB ID] HAVING ROUND(SUM(COALESCE(Revenue,0)),2) > 0 AND ROUND(SUM(COALESCE([Order Entry],0)),2) = 0;"),
    ),
    SqlTest(
        name="Revenue Bigger Than Order Entry",
        query=("SELECT [DB ID], ROUND(SUM(COALESCE([Order Entry],0)),2) AS OrderEntry_Sum, ROUND(SUM(COALESCE(Revenue,0)),2) AS Revenue_Sum "
               "FROM MES GROUP BY [DB ID] HAVING ROUND(SUM(COALESCE(Revenue,0)),2) > ROUND(SUM(COALESCE([Order Entry],0)),2);"),
    ),
    SqlTest(
        name="KP_EQ Without Revenue",
        query=("""
            WITH BaseCosts AS (
                SELECT ID_Full,
                       SUM(CASE WHEN Cost_Type IN ('AEK_TP','AEK_LOK') THEN COALESCE(Amount,0) ELSE 0 END) AS Base_AEK
                FROM Costs
                GROUP BY ID_Full
            ), ChangeCostsAgg AS (
                SELECT cr.ID_Full,
                       SUM(CASE WHEN cc.Cost_Type IN ('AEK_TP','AEK_LOK') THEN COALESCE(cc.Amount,0) ELSE 0 END) AS Change_AEK
                FROM ChangeCosts cc
                JOIN ChangeRequest cr ON cr.CR_ID = cc.CR_ID
                GROUP BY cr.ID_Full
            ), PlannedAEK AS (
                SELECT d.ID_Full, COALESCE(b.Base_AEK,0) + COALESCE(c.Change_AEK,0) AS AEK_Total
                FROM DatenbankID d
                LEFT JOIN BaseCosts b ON b.ID_Full = d.ID_Full
                LEFT JOIN ChangeCostsAgg c ON c.ID_Full = d.ID_Full
            ), MesRevenue AS (
                SELECT [DB ID] AS ID_Full, SUM(COALESCE(Revenue,0)) AS Revenue_Sum
                FROM MES
                GROUP BY [DB ID]
            )
            SELECT p.ID_Full,
                   ROUND(p.AEK_Total,2) AS AEK_Total,
                   ROUND(COALESCE(m.Revenue_Sum,0),2) AS Revenue_Sum,
                   ROUND(p.AEK_Total - (COALESCE(m.Revenue_Sum,0) * (1 + (?/100.0))),2) AS Diff
            FROM PlannedAEK p
            LEFT JOIN MesRevenue m ON m.ID_Full = p.ID_Full
            WHERE p.AEK_Total > COALESCE(m.Revenue_Sum,0) * (1 + (?/100.0));
        """),
        params=(0.0, 0.0),
    ),
    SqlTest(
        name="ID Consistency Check CR",
        query=("SELECT DISTINCT cr.ID_Full FROM ChangeRequest cr LEFT JOIN DatenbankID d ON d.ID_Full=cr.ID_Full "
               "WHERE (COALESCE(TRIM(cr.ID_Full),'') <> '' AND TRIM(cr.ID_Full) <> '0') AND d.ID_Full IS NULL;"),
    ),
    SqlTest(
        name="ID Consistency Check MES",
        query=("SELECT DISTINCT m.[DB ID] FROM MES m LEFT JOIN DatenbankID d ON d.ID_Full=m.[DB ID] "
               "WHERE (COALESCE(TRIM(m.[DB ID]),'') <> '' AND TRIM(m.[DB ID]) <> '0') AND d.ID_Full IS NULL;"),
    ),
]

def main():
    global TESTS
    parser = argparse.ArgumentParser(description="Run SQL data quality tests and write failure CSVs.")
    parser.add_argument("--db", default="project_data.sqlite")
    parser.add_argument("--project", default=None, help="Project ID to scope tests (required)")
    parser.add_argument("--refdate", default=None)
    parser.add_argument("--threshold", type=float, default=10.0, help="Percentage threshold (default 10.0) for AEK_TP+AEK_LOK vs MES Revenue check")
    parser.add_argument("--placeholders", nargs='*', default=[])
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--skip-multi-sensitive-tests", action="store_true", help="Skip tests that can be impacted by multi-project context")
    args = parser.parse_args()
    if not args.project:
        parser.error("--project is required for test execution")

    if args.list:
        for i,t in enumerate(TESTS, start=1):
            print(f"{i}. {t.name}")
        return 0

    conn = connect(args.db)

    # If --project given, create temp views shadowing base tables with project prefix filtering
    if args.project:
        create_project_scoped_temp_views(conn, args.project)

    # Resolve base results folder and a dedicated 'latest' subfolder (requires --project)
    pid = args.project.upper()
    base_dir = os.path.join("db_output", pid, f"{pid}_testResults")
    latest_dir = os.path.join(base_dir, "latest")

    # Ensure any existing latest CSVs are not locked and archive them into timestamped folder under base_dir
    old_counts: dict[str, int] = {}
    try:
        os.makedirs(base_dir, exist_ok=True)
        os.makedirs(latest_dir, exist_ok=True)
        existing_csvs = [f for f in os.listdir(latest_dir) if f.lower().endswith('.csv')]
        # Preflight lock check: ensure we have write access to files we will move
        if existing_csvs:
            locked: list[str] = []
            for fname in existing_csvs:
                fpath = os.path.join(latest_dir, fname)
                try:
                    with open(fpath, 'a'):
                        os.utime(fpath, None)
                except Exception:
                    locked.append(fname)
            if locked:
                print("Cannot archive previous test results; files appear locked:")
                for lf in locked:
                    print(f" - {lf}")
                print("Please close these files (e.g., in Excel) and re-run the tests.")
                return 1
        if existing_csvs:
            from datetime import datetime
            now = datetime.now()
            stamp = now.strftime('%d%m%Y_%H%M%S')
            archive_dir = os.path.join(base_dir, f"old_{stamp}")
            os.makedirs(archive_dir, exist_ok=True)
            # Record row counts from old CSVs, then move them
            for fname in existing_csvs:
                fpath = os.path.join(latest_dir, fname)
                try:
                    df_old = pd.read_csv(fpath)
                    old_counts[fname] = len(df_old)
                except Exception:
                    old_counts[fname] = 0
                try:
                    os.replace(fpath, os.path.join(archive_dir, fname))
                except Exception:
                    # Fall back to copy + remove
                    try:
                        import shutil
                        shutil.copy2(fpath, os.path.join(archive_dir, fname))
                        os.remove(fpath)
                    except Exception:
                        pass
    except Exception:
        # Non-fatal; proceed without archiving
        pass

    # Compute allowed IDs for project filtering
    allowed_ids: Optional[Set[str]] = None
    if args.project:
        try:
            df_ids = pd.read_sql_query(
                "SELECT ID_Full FROM main.DatenbankID WHERE Project_ID = ?",
                conn,
                params=(args.project.upper(),)
            )
            allowed_ids = set(df_ids['ID_Full'].astype(str).tolist())
        except Exception:
            allowed_ids = None

    from datetime import datetime
    if args.refdate:
        try:
            ref_dt = datetime.strptime(args.refdate.strip(), "%d/%m/%Y")
        except Exception:
            print("Invalid --refdate; using today")
            ref_dt = datetime.today()
    else:
        ref_dt = datetime.today()
    ref_num = int(ref_dt.strftime("%Y%m%d"))

    # No Past Time Plan Start Date
    TESTS.append(SqlTest(
        name="No Past Time Plan Start Date",
        query=("SELECT * FROM MES WHERE (COALESCE(TRIM([FARR-START_DATE]), '') = '' OR TRIM([FARR-START_DATE]) = '0') "
               "AND (COALESCE(TRIM([VBAP-Planned Start-Date]), '') <> '' AND TRIM([VBAP-Planned Start-Date]) <> '0' AND TRIM([VBAP-Planned Start-Date]) <> '0/0/0') "
               "AND ((CAST(substr([VBAP-Planned Start-Date], length([VBAP-Planned Start-Date])-3,4) AS INT)*10000) + "
               "(CAST(substr([VBAP-Planned Start-Date], instr([VBAP-Planned Start-Date],'/')+1, instr(substr([VBAP-Planned Start-Date], instr([VBAP-Planned Start-Date],'/')+1),'/') -1) AS INT)*100) + "
               "CAST(substr([VBAP-Planned Start-Date],1,instr([VBAP-Planned Start-Date],'/')-1) AS INT)) < ?;"),
        params=(ref_num,)
    ))

    # Placeholder test
    if args.placeholders:
        in_clause = ','.join(['?']*len(args.placeholders))
        TESTS.append(SqlTest(
            name="Cost or Revenue on Placeholder",
            query=("SELECT * FROM MES WHERE (COALESCE(TRIM([Sales Order]), '') LIKE '55%' OR [Sales Order] IN ("+in_clause+") ) "
                   "AND (COALESCE(Revenue,0) <> 0 OR COALESCE(CASE WHEN COALESCE(TRIM([Record Type]),'')='X' THEN 0 ELSE [Total direct Costs] END,0) <> 0);"),
            params=tuple(args.placeholders)
        ))
    else:
        TESTS.append(SqlTest(
            name="Cost or Revenue on Placeholder",
            query=("SELECT * FROM MES WHERE COALESCE(TRIM([Sales Order]), '') LIKE '55%' "
                   "AND (COALESCE(Revenue,0) <> 0 OR COALESCE(CASE WHEN COALESCE(TRIM([Record Type]),'')='X' THEN 0 ELSE [Total direct Costs] END,0) <> 0);")
        ))

    # Revenue or Costs before Planned Start
    TESTS.append(SqlTest(
        name="Revenue or Costs before Planned Start",
        query=("""
            WITH Parsed AS (
                SELECT *,
                    CASE WHEN [Period/Year] LIKE '%.%' AND TRIM([Period/Year]) <> '0'
                         THEN (CAST(substr([Period/Year], instr([Period/Year],'.')+1) AS INT)*10000) + (CAST(substr([Period/Year],1,instr([Period/Year],'.')-1) AS INT)*100) + 1 END AS PeriodYearInt,
                    CASE WHEN [VBAP-Planned Start-Date] LIKE '%/%/%' AND TRIM([VBAP-Planned Start-Date]) <> '0'
                         THEN (CAST(substr([VBAP-Planned Start-Date], length([VBAP-Planned Start-Date]) - 3, 4) AS INT) * 10000)
                              + (CAST(substr([VBAP-Planned Start-Date], instr([VBAP-Planned Start-Date], '/') + 1,
                                   instr(substr([VBAP-Planned Start-Date], instr([VBAP-Planned Start-Date], '/') + 1), '/') - 1 ) AS INT) * 100)
                              + CAST(substr([VBAP-Planned Start-Date], 1, instr([VBAP-Planned Start-Date], '/') - 1 ) AS INT) END AS PlannedStartInt
                FROM MES)
            SELECT * FROM Parsed WHERE PeriodYearInt IS NOT NULL AND PlannedStartInt IS NOT NULL AND PeriodYearInt < PlannedStartInt
              AND (COALESCE(Revenue,0) > 0 OR COALESCE(CASE WHEN COALESCE(TRIM([Record Type]),'')='X' THEN 0 ELSE [Total direct Costs] END,0) > 0);
        """)
    ))

    # MES Start Date per ID Integrity
    TESTS.append(SqlTest(
        name="MES Start Date per ID Integrity",
        query=(
            "WITH MultiStart AS ("
            "  SELECT [DB ID] FROM MES "
            "  WHERE COALESCE(TRIM([VBAP-Planned Start-Date]),'') <> '' AND TRIM([VBAP-Planned Start-Date]) <> '0' "
            "  GROUP BY [DB ID] HAVING COUNT(DISTINCT TRIM([VBAP-Planned Start-Date])) > 1"
            "), Ranked AS ("
            "  SELECT "
            "    m.[DB ID] AS DB_ID, "
            "    TRIM(m.[VBAP-Planned Start-Date]) AS Planned_Start_Variant, "
            "    m.Device AS Device, "
            "    m.\"Sales Order\" AS Sales_Order, "
            "    m.\"Sales order item\" AS Sales_Order_Item, "
            "    ROW_NUMBER() OVER (PARTITION BY m.[DB ID], TRIM(m.[VBAP-Planned Start-Date]) ORDER BY m.\"Sales Order\", m.\"Sales order item\") AS rn "
            "  FROM MES m "
            "  JOIN MultiStart ms ON ms.[DB ID] = m.[DB ID] "
            "  WHERE COALESCE(TRIM(m.[VBAP-Planned Start-Date]),'') <> '' AND TRIM(m.[VBAP-Planned Start-Date]) <> '0'"
            ") "
            "SELECT DB_ID, Planned_Start_Variant, Device, Sales_Order, Sales_Order_Item "
            "FROM Ranked "
            "WHERE rn = 1 "
            "ORDER BY DB_ID, Planned_Start_Variant;"
        )
    ))
    # MES Start Date vs MIKA Start Date (correct parsing)
    TESTS.append(SqlTest(
        name="MES Start Date vs MIKA Start Date",
        query=("""
            WITH ParsedBase AS (
                SELECT p.ID_Full, p.POB_Start,
                    CASE WHEN p.POB_Start LIKE '%/%/%' AND TRIM(p.POB_Start) <> '' AND TRIM(p.POB_Start) <> '0' THEN CAST(substr(p.POB_Start,1,instr(p.POB_Start,'/')-1) AS INT) END AS BaseDay,
                    CASE WHEN p.POB_Start LIKE '%/%/%' AND TRIM(p.POB_Start) <> '' AND TRIM(p.POB_Start) <> '0' THEN CAST(substr(p.POB_Start,instr(p.POB_Start,'/')+1, instr(substr(p.POB_Start,instr(p.POB_Start,'/')+1),'/')-1) AS INT) END AS BaseMonth,
                    CASE WHEN p.POB_Start LIKE '%/%/%' AND TRIM(p.POB_Start) <> '' AND TRIM(p.POB_Start) <> '0' THEN CAST(CASE WHEN length(substr(substr(p.POB_Start,instr(p.POB_Start,'/')+1), instr(substr(p.POB_Start,instr(p.POB_Start,'/')+1),'/')+1))=2 THEN 2000 + CAST(substr(substr(p.POB_Start,instr(p.POB_Start,'/')+1), instr(substr(p.POB_Start,instr(p.POB_Start,'/')+1),'/')+1) AS INT) ELSE CAST(substr(substr(p.POB_Start,instr(p.POB_Start,'/')+1), instr(substr(p.POB_Start,instr(p.POB_Start,'/')+1),'/')+1) AS INT) END AS INT) END AS BaseYear
                FROM POB p), Delta AS (
                SELECT cr.ID_Full, SUM(COALESCE(cp.POB_Start,0)) AS DeltaMonths FROM ChangePOB cp JOIN ChangeRequest cr ON cr.CR_ID=cp.CR_ID GROUP BY cr.ID_Full), MIKA AS (
                SELECT pb.ID_Full, CASE WHEN pb.BaseYear IS NOT NULL AND pb.BaseMonth IS NOT NULL AND pb.BaseDay IS NOT NULL THEN printf('%d/%d/%d', pb.BaseDay, ((pb.BaseYear*12 + pb.BaseMonth - 1 + COALESCE(d.DeltaMonths,0)) % 12) + 1, CAST(((pb.BaseYear*12 + pb.BaseMonth - 1 + COALESCE(d.DeltaMonths,0)) / 12) AS INT)) END AS MIKA_Start FROM ParsedBase pb LEFT JOIN Delta d ON d.ID_Full=pb.ID_Full)
            SELECT DISTINCT m.[DB ID], m."VBAP-Planned Start-Date" AS MES_Planned_Start, m."FARR-START_DATE" AS MES_FARR_Start, MIKA.MIKA_Start FROM MES m LEFT JOIN MIKA ON MIKA.ID_Full=m.[DB ID]
            WHERE MIKA.MIKA_Start IS NOT NULL AND ((COALESCE(TRIM(m."VBAP-Planned Start-Date"),'') <> '' AND TRIM(m."VBAP-Planned Start-Date") <> '0' AND TRIM(m."VBAP-Planned Start-Date") <> MIKA.MIKA_Start) OR (COALESCE(TRIM(m."FARR-START_DATE"),'') <> '' AND TRIM(m."FARR-START_DATE") <> '0' AND TRIM(m."FARR-START_DATE") <> MIKA.MIKA_Start));
        """)
    ))

    # Event-based: Est. Revenue Date must equal MIKA Start
    TESTS.append(SqlTest(
        name="Event-based Est Revenue Date vs MIKA",
        query=("""
            WITH ParsedBase AS (
                SELECT p.ID_Full, p.POB_Start,
                    CASE WHEN p.POB_Start LIKE '%/%/%' AND TRIM(p.POB_Start) <> '' AND TRIM(p.POB_Start) <> '0' THEN CAST(substr(p.POB_Start,1,instr(p.POB_Start,'/')-1) AS INT) END AS BaseDay,
                    CASE WHEN p.POB_Start LIKE '%/%/%' AND TRIM(p.POB_Start) <> '' AND TRIM(p.POB_Start) <> '0' THEN CAST(substr(p.POB_Start,instr(p.POB_Start,'/')+1, instr(substr(p.POB_Start,instr(p.POB_Start,'/')+1),'/')-1) AS INT) END AS BaseMonth,
                    CASE WHEN p.POB_Start LIKE '%/%/%' AND TRIM(p.POB_Start) <> '' AND TRIM(p.POB_Start) <> '0' THEN CAST(CASE WHEN length(substr(substr(p.POB_Start,instr(p.POB_Start,'/')+1), instr(substr(p.POB_Start,instr(p.POB_Start,'/')+1),'/')+1))=2 THEN 2000 + CAST(substr(substr(p.POB_Start,instr(p.POB_Start,'/')+1), instr(substr(p.POB_Start,instr(p.POB_Start,'/')+1),'/')+1) AS INT) ELSE CAST(substr(substr(p.POB_Start,instr(p.POB_Start,'/')+1), instr(substr(p.POB_Start,instr(p.POB_Start,'/')+1),'/')+1) AS INT) END AS INT) END AS BaseYear
                FROM POB p), Delta AS (
                SELECT cr.ID_Full, SUM(COALESCE(cp.POB_Start,0)) AS DeltaMonths FROM ChangePOB cp JOIN ChangeRequest cr ON cr.CR_ID=cp.CR_ID GROUP BY cr.ID_Full), MIKA AS (
                SELECT pb.ID_Full, CASE WHEN pb.BaseYear IS NOT NULL AND pb.BaseMonth IS NOT NULL AND pb.BaseDay IS NOT NULL THEN printf('%d/%d/%d', pb.BaseDay, ((pb.BaseYear*12 + pb.BaseMonth - 1 + COALESCE(d.DeltaMonths,0)) % 12) + 1, CAST(((pb.BaseYear*12 + pb.BaseMonth - 1 + COALESCE(d.DeltaMonths,0)) / 12) AS INT)) END AS MIKA_Start FROM ParsedBase pb LEFT JOIN Delta d ON d.ID_Full=pb.ID_Full)
            SELECT DISTINCT m.[DB ID], m."Est. Revenue Date" AS MES_Est_Revenue_Date, MIKA.MIKA_Start
            FROM MES m LEFT JOIN MIKA ON MIKA.ID_Full=m.[DB ID]
            WHERE TRIM(COALESCE(m."Source POB Type",''))='Event-based'
              AND TRIM(COALESCE(m."Est. Revenue Date",'')) <> ''
              AND TRIM(COALESCE(MIKA.MIKA_Start,'')) <> ''
              AND TRIM(m."Est. Revenue Date") <> TRIM(MIKA.MIKA_Start)
            ORDER BY m.[DB ID];
        """)
    ))

    # Est. Revenue Date Integrity Check: more than 1 unique Est. Revenue Date per DB ID
    TESTS.append(SqlTest(
        name="Est. Revenue Date Integrity Check",
        query=("""
            WITH NonEmpty AS (
                SELECT [DB ID] AS DB_ID, TRIM([Est. Revenue Date]) AS EstDate
                FROM MES
                WHERE TRIM(COALESCE([Est. Revenue Date],'')) <> ''
            ), Multi AS (
                SELECT DB_ID
                FROM NonEmpty
                GROUP BY DB_ID
                HAVING COUNT(DISTINCT EstDate) > 1
            )
            SELECT n.DB_ID, n.EstDate AS Est_Revenue_Date_Variant
            FROM NonEmpty n
            JOIN Multi m ON m.DB_ID = n.DB_ID
            GROUP BY n.DB_ID, n.EstDate
            ORDER BY n.DB_ID, n.EstDate;
        """)
    ))

        # Non IFRS15 ID Costs: flag rows with non-matching IFRS15 ID and positive Total direct Costs, grouped by Sales Order + Item
    if args.project:
        expected_ifrs = f"DE-{args.project.upper()}-MES"
        TESTS.append(SqlTest(
            name="Non IFRS15 ID Costs",
            query=(
                """
                                SELECT 
                                        TRIM([DB ID]) AS DB_ID,
                                        TRIM([Sales Order]) AS Sales_Order,
                                        TRIM([Sales order item]) AS Sales_Order_Item,
                                        ROUND(SUM(COALESCE([Total direct Costs],0)),2) AS TotalDirectCosts,
                                        TRIM([IFRS15 ID]) AS IFRS15_ID
                                FROM MES
                                WHERE TRIM(COALESCE([IFRS15 ID],'')) <> ?
                                    AND COALESCE([Total direct Costs],0) > 0
                                GROUP BY TRIM([DB ID]), TRIM([Sales Order]), TRIM([Sales order item]), TRIM([IFRS15 ID])
                                ORDER BY DB_ID, Sales_Order, Sales_Order_Item;
                """
            ),
            params=(expected_ifrs,)
        ))

    # Actual Cost Higher Than Planned Cost
    TESTS.append(SqlTest(
        name="Actual Cost Higher Than Planned Cost",
        query=("""
            WITH BasePlanned AS (
                SELECT ID_Full, SUM(CASE WHEN Cost_Type IN ('AEK_TP','AEK_LOK','AEK_CS') THEN COALESCE(Amount,0) ELSE 0 END) AS Base_Planned
                FROM Costs GROUP BY ID_Full
            ), ChangePlanned AS (
                SELECT cr.ID_Full, SUM(CASE WHEN cc.Cost_Type IN ('AEK_TP','AEK_LOK','AEK_CS') THEN COALESCE(cc.Amount,0) ELSE 0 END) AS Change_Planned
                FROM ChangeCosts cc JOIN ChangeRequest cr ON cr.CR_ID=cc.CR_ID GROUP BY cr.ID_Full
            ), PlannedCosts AS (
                SELECT d.ID_Full, COALESCE(b.Base_Planned,0)+COALESCE(c.Change_Planned,0) AS Planned_Cost
                FROM DatenbankID d
                LEFT JOIN BasePlanned b ON b.ID_Full=d.ID_Full
                LEFT JOIN ChangePlanned c ON c.ID_Full=d.ID_Full
            ), ActualCosts AS (
                SELECT [DB ID] AS ID_Full,
                       SUM(CASE WHEN COALESCE(TRIM([Record Type]),'')='X' THEN 0 ELSE COALESCE([Total direct Costs],0) END) AS Actual_TDC
                FROM MES GROUP BY [DB ID]
            )
            SELECT pc.ID_Full,
                   ROUND(COALESCE(ac.Actual_TDC,0),2) AS Actual_Cost,
                   ROUND(COALESCE(pc.Planned_Cost,0),2) AS Planned_Cost,
                   ROUND(COALESCE(ac.Actual_TDC,0) - COALESCE(pc.Planned_Cost,0),2) AS Diff
            FROM PlannedCosts pc
            LEFT JOIN ActualCosts ac ON ac.ID_Full=pc.ID_Full
            WHERE ROUND(COALESCE(ac.Actual_TDC,0),2) > ROUND(COALESCE(pc.Planned_Cost,0),2);
        """)
    ))

    try:
        # Optionally skip tests sensitive to multi-project context
        if args.skip_multi_sensitive_tests:
            TESTS = [t for t in TESTS if t.name not in (
                "EQ Device Multi Profitcenter",
                "MES DB Profitcenter Mismatch",
            )]
            print("Hinweis: Bei Auswahl mehrerer Projekte werden 'EQ Device Multi Profitcenter' und 'MES DB Profitcenter Mismatch' übersprungen.")
        for t in TESTS:
            if t.name == "KP_EQ Without Revenue":
                t.params = (args.threshold, args.threshold)
            ok, count = t.run(conn, out_dir=latest_dir, allowed_ids=allowed_ids)
            # Compute delta vs old results if available (informational only)
            fname = f"{sanitize_filename(t.name)}.csv"
            old = old_counts.get(fname)
            delta_str = ""
            if old is not None:
                delta = count - old
                sign = "+" if delta > 0 else ""
                delta_str = f" delta={sign}{delta}"
            print(f"Result: {t.name} (rows={count}){delta_str}")
    finally:
        conn.close()

    print("Overall: DONE")
    return 0

if __name__ == "__main__":
    sys.exit(main())
