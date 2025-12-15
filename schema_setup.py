import json
import sqlite3

def load_instructions(path: str):
    with open(path, 'r') as f:
        return json.load(f)

def connect_db(db_path: str):
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def delete_all_tables(conn):
    cur = conn.cursor()
    # Temporarily disable foreign key enforcement to drop in any order
    cur.execute("PRAGMA foreign_keys = OFF;")
    cur.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = [name for (name,) in cur.fetchall() if name != 'sqlite_sequence']
    for name in tables:
        try:
            cur.execute(f"DROP TABLE IF EXISTS {name}")
        except sqlite3.DatabaseError as e:
            print(f"Drop skipped for {name}: {e}")
    conn.commit()
    cur.execute("PRAGMA foreign_keys = ON;")

def create_schema(conn, schema_rules):
    if not schema_rules:
        return

    def q(identifier: str) -> str:
        return f'"{identifier}"'

    def col_sql(col):
        parts = [q(col["name"]), col["type"]]
        if col.get("notnull"):
            parts.append("NOT NULL")
        for c in col.get("constraints", []):
            parts.append(c)
        return " ".join(parts)

    creation_order = ["Project", "Profitcenter", "Device_Info", "DatenbankID", "Device"]
    for t in schema_rules.keys():
        if t not in creation_order:
            creation_order.append(t)

    for table in creation_order:
        if table not in schema_rules:
            continue
        rule = schema_rules[table]
        column_defs = [col_sql(c) for c in rule.get("columns", [])]

        table_constraints = []
        if pk := rule.get("primary_key"):
            table_constraints.append(
                f"PRIMARY KEY ({', '.join(q(c) for c in pk)})"
            )
        for uniq in rule.get("unique", []):
            table_constraints.append(
                f"UNIQUE ({', '.join(q(c) for c in uniq)})"
            )
        for fk in rule.get("foreign_keys", []):
            fk_sql = (
                f"FOREIGN KEY ({', '.join(q(c) for c in fk['columns'])}) REFERENCES {fk['ref_table']} ({', '.join(q(c) for c in fk['ref_columns'])})"
            )
            if fk.get("on_delete"):
                fk_sql += f" ON DELETE {fk['on_delete']}"
            if fk.get("on_update"):
                fk_sql += f" ON UPDATE {fk['on_update']}"
            if fk.get("deferrable"):
                fk_sql += " DEFERRABLE INITIALLY DEFERRED"
            table_constraints.append(fk_sql)

        all_defs = ", ".join(column_defs + table_constraints)
        sql = f"CREATE TABLE IF NOT EXISTS {table} ({all_defs});"
        conn.execute(sql)
    conn.commit()

    # Ensure MetricMapping exists (simple driver for optional mapping later)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS MetricMapping (
                Metric_Name TEXT PRIMARY KEY,
                Target_Column TEXT NOT NULL,
                Active INTEGER DEFAULT 1
            );
            """
        )
    except sqlite3.DatabaseError as e:
        print(f"MetricMapping creation skipped: {e}")
    conn.commit()

def create_indexes(conn):
    stmts = [
        "CREATE INDEX IF NOT EXISTS idx_datenbankid_project ON DatenbankID(Project_ID)",
        "CREATE INDEX IF NOT EXISTS idx_datenbankid_pos ON DatenbankID(Position_ID, Position_Version)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_datenbankid_idfull_unique ON DatenbankID(ID_Full)",
        "CREATE INDEX IF NOT EXISTS idx_device_profitcenter ON Device(Profitcenter, BL)",
        "CREATE INDEX IF NOT EXISTS idx_device_device_info ON Device(Device_Info_ID)",
        "CREATE INDEX IF NOT EXISTS idx_pob_idfull ON POB(ID_Full)",
        "CREATE INDEX IF NOT EXISTS idx_costs_idfull ON Costs(ID_Full)",
        "CREATE INDEX IF NOT EXISTS idx_costs_type ON Costs(Cost_Type)",
        "CREATE INDEX IF NOT EXISTS idx_cr_idfull ON ChangeRequest(ID_Full)",
        # Drop unique/compound index on (ID_Full, CR) since CR is ignored/null
        "CREATE INDEX IF NOT EXISTS idx_crpob_crid ON ChangePOB(CR_ID)",
        "CREATE INDEX IF NOT EXISTS idx_crcosts_crid ON ChangeCosts(CR_ID)",
        "CREATE INDEX IF NOT EXISTS idx_crtexts_crid ON ChangeTexts(CR_ID)",
        "CREATE INDEX IF NOT EXISTS idx_dip_device_info ON Device_Info_Profitcenter(Device_Info_ID)",
        "CREATE INDEX IF NOT EXISTS idx_dip_profitcenter ON Device_Info_Profitcenter(Profitcenter, BL)",
        "CREATE INDEX IF NOT EXISTS idx_mes_ifrs15 ON MES(\"IFRS15 ID\")"
    ]
    for sql in stmts:
        try:
            conn.execute(sql)
        except sqlite3.DatabaseError as e:
            print(f"Index creation skipped: {e}")
    conn.commit()

def create_views(conn):
    # Drop existing view if re-running
    # Drop views before recreation
    for v in [
        "v_DBID_Consolidated",
        "v_ChangeRequestFlat"
    ]:
        try:
            conn.execute(f"DROP VIEW IF EXISTS {v}")
        except Exception:
            pass

    view_sql = """
    CREATE VIEW v_DBID_Consolidated AS
        WITH Base AS (
        SELECT d.ID_Full,
               d.Project_ID,
               d.Position_ID,
               d.Position_Version,
               d.Origin,
               d.Position_Type,
               di.Name AS Baseline_Device_Name,
               dev.Standort AS Baseline_Standort,
               dev.Profitcenter,
               dev.BL,
               pob.POB_Start,
               pob.POB_Laufzeit,
               pob.POB_UmsatzPV,
               pob.POB_Zins,
               ROUND(MAX(CASE WHEN c.Cost_Type='KP_EQ' THEN c.Amount END),2) AS Base_KP_EQ,
               ROUND(MAX(CASE WHEN c.Cost_Type='KP_EQRW' THEN c.Amount END),2) AS Base_KP_EQRW,
               ROUND(MAX(CASE WHEN c.Cost_Type='KP_EQZINS' THEN c.Amount END),2) AS Base_KP_EQZINS,
               ROUND(MAX(CASE WHEN c.Cost_Type='KP_CS' THEN c.Amount END),2) AS Base_KP_CS,
               ROUND(MAX(CASE WHEN c.Cost_Type='AEK_TP' THEN c.Amount END),2) AS Base_AEK_TP,
               ROUND(MAX(CASE WHEN c.Cost_Type='AEK_LOK' THEN c.Amount END),2) AS Base_AEK_LOK,
               ROUND(MAX(CASE WHEN c.Cost_Type='AEK_CS' THEN c.Amount END),2) AS Base_AEK_CS,
               ROUND(MAX(CASE WHEN c.Cost_Type='FLATRATE' THEN c.Amount END),2) AS Base_FLATRATE
        FROM DatenbankID d
        LEFT JOIN Device dev ON dev.ID_Full=d.ID_Full
        LEFT JOIN Device_Info di ON di.Device_Info_ID=dev.Device_Info_ID
        LEFT JOIN POB pob ON pob.ID_Full=d.ID_Full
        LEFT JOIN Costs c ON c.ID_Full=d.ID_Full
        GROUP BY d.ID_Full
        ), BaseParts AS (
                SELECT b.ID_Full,
                             /* month is text before first slash */
                             CAST(substr(b.POB_Start, 1, instr(b.POB_Start,'/')-1) AS INT) AS BaseMonth,
                             /* year is text after second slash; 2-digit gets 2000 added */
                             CAST(
                                 CASE
                                     WHEN length(
                                         substr(
                                             substr(b.POB_Start, instr(b.POB_Start,'/')+1),
                                             instr(substr(b.POB_Start, instr(b.POB_Start,'/')+1),'/')+1
                                         )
                                     ) = 2 THEN 2000 + CAST(
                                         substr(
                                             substr(b.POB_Start, instr(b.POB_Start,'/')+1),
                                             instr(substr(b.POB_Start, instr(b.POB_Start,'/')+1),'/')+1
                                         ) AS INT)
                                     ELSE CAST(
                                         substr(
                                             substr(b.POB_Start, instr(b.POB_Start,'/')+1),
                                             instr(substr(b.POB_Start, instr(b.POB_Start,'/')+1),'/')+1
                                         ) AS INT)
                                 END AS INT
                             ) AS BaseYear
                FROM Base b
        ), LatestDeviceChange AS (
        SELECT * FROM (
            SELECT cr.ID_Full,
                   cr.Aend_Geraet,
                   row_number() OVER (PARTITION BY cr.ID_Full ORDER BY date(cr.AE_Datum) DESC, cr.CR_ID DESC) AS rn
            FROM ChangeRequest cr
            WHERE cr.Aend_Geraet IS NOT NULL AND trim(cr.Aend_Geraet) <> ''
        ) WHERE rn=1
    ), LatestStandortChange AS (
        SELECT * FROM (
            SELECT cr.ID_Full,
                   cr.Aend_Standort,
                   row_number() OVER (PARTITION BY cr.ID_Full ORDER BY date(cr.AE_Datum) DESC, cr.CR_ID DESC) AS rn
            FROM ChangeRequest cr
            WHERE cr.Aend_Standort IS NOT NULL AND trim(cr.Aend_Standort) <> ''
        ) WHERE rn=1
    ), LatestPOBChange AS (
        SELECT * FROM (
            SELECT cr.ID_Full,
                   cp.POB_Start,
                   cp.POB_Laufzeit,
                   row_number() OVER (PARTITION BY cr.ID_Full ORDER BY date(cr.AE_Datum) DESC, cr.CR_ID DESC) AS rn
            FROM ChangeRequest cr
            JOIN ChangePOB cp ON cp.CR_ID=cr.CR_ID
        ) WHERE rn=1
    ), POBChangeAgg AS (
        SELECT cr.ID_Full,
               SUM(cp.POB_Laufzeit) AS Sum_POB_Laufzeit,
               SUM(cp.POB_Start) AS Sum_POB_Start
        FROM ChangeRequest cr
        JOIN ChangePOB cp ON cp.CR_ID=cr.CR_ID
        GROUP BY cr.ID_Full
    ), ChangeCostAgg AS (
        SELECT cr.ID_Full,
               ROUND(SUM(CASE WHEN cc.Cost_Type='KP_EQ' THEN cc.Amount END),2) AS Change_KP_EQ,
               ROUND(SUM(CASE WHEN cc.Cost_Type='KP_EQRW' THEN cc.Amount END),2) AS Change_KP_EQRW,
               ROUND(SUM(CASE WHEN cc.Cost_Type='KP_EQZINS' THEN cc.Amount END),2) AS Change_KP_EQZINS,
               ROUND(SUM(CASE WHEN cc.Cost_Type='KP_CS' THEN cc.Amount END),2) AS Change_KP_CS,
               ROUND(SUM(CASE WHEN cc.Cost_Type='AEK_TP' THEN cc.Amount END),2) AS Change_AEK_TP,
               ROUND(SUM(CASE WHEN cc.Cost_Type='AEK_LOK' THEN cc.Amount END),2) AS Change_AEK_LOK,
               ROUND(SUM(CASE WHEN cc.Cost_Type='AEK_CS' THEN cc.Amount END),2) AS Change_AEK_CS,
               ROUND(SUM(CASE WHEN cc.Cost_Type='FLAT_EQ_LZFIN' THEN cc.Amount END),2) AS Change_FLAT_EQ_LZFIN,
               ROUND(SUM(CASE WHEN cc.Cost_Type='FLAT_EQ_LZZAHL' THEN cc.Amount END),2) AS Change_FLAT_EQ_LZZAHL,
               ROUND(SUM(CASE WHEN cc.Cost_Type='FLAT_ZINS' THEN cc.Amount END),2) AS Change_FLAT_ZINS,
               ROUND(SUM(CASE WHEN cc.Cost_Type='FLATRATE' THEN cc.Amount END),2) AS Change_FLATRATE,
               ROUND(SUM(cc.Amount),2) AS Change_Total_Cost
        FROM ChangeRequest cr
        LEFT JOIN ChangeCosts cc ON cc.CR_ID=cr.CR_ID
        GROUP BY cr.ID_Full
    ), CRStats AS (
        SELECT ID_Full,
               COUNT(*) AS CR_Count,
               MAX(date(AE_Datum)) AS Latest_CR_Date
        FROM ChangeRequest
        GROUP BY ID_Full
    )
    SELECT b.ID_Full,
           b.Project_ID,
           b.Position_ID,
           b.Position_Version,
           b.Herkunft,
           b.Position_Type,
           b.Profitcenter,
           b.BL,
           b.Baseline_Device_Name,
           COALESCE(ldc.Aend_Geraet, b.Baseline_Device_Name) AS Latest_Device_Name,
           b.Baseline_Standort,
           COALESCE(lsc.Aend_Standort, b.Baseline_Standort) AS Latest_Standort,
           b.POB_Start AS Baseline_POB_Start,
           b.POB_Laufzeit AS Baseline_POB_Laufzeit,
                     /* Changed POB Start = baseline shifted by month deltas */
                     CASE 
                             WHEN (b.POB_Start IS NOT NULL AND trim(b.POB_Start) <> '') OR pca.Sum_POB_Start IS NOT NULL THEN
                                     printf(
                                         '%04d-%02d-01',
                                         CAST(((bp.BaseYear*12 + bp.BaseMonth - 1 + COALESCE(pca.Sum_POB_Start,0)) / 12) AS INT),
                                         ((bp.BaseYear*12 + bp.BaseMonth - 1 + COALESCE(pca.Sum_POB_Start,0)) % 12) + 1
                                     )
                     END AS Changed_POB_Start,
           (CASE 
                WHEN b.POB_Laufzeit IS NOT NULL OR pca.Sum_POB_Laufzeit IS NOT NULL 
                THEN COALESCE(b.POB_Laufzeit, 0) + COALESCE(pca.Sum_POB_Laufzeit, 0)
            END) AS Changed_POB_Laufzeit,
           pca.Sum_POB_Laufzeit AS Delta_POB_Laufzeit,
           b.POB_UmsatzPV,
           b.POB_Zins,
           b.Base_KP_EQ,
           b.Base_KP_EQRW,
           b.Base_KP_EQZINS,
           b.Base_KP_CS,
           b.Base_AEK_TP,
           b.Base_AEK_LOK,
           b.Base_AEK_CS,
           b.Base_FLATRATE,
           cca.Change_KP_EQ,
           cca.Change_KP_EQRW,
           cca.Change_KP_EQZINS,
           cca.Change_KP_CS,
           cca.Change_AEK_TP,
           cca.Change_AEK_LOK,
           cca.Change_AEK_CS,
           cca.Change_FLAT_EQ_LZFIN,
           cca.Change_FLAT_EQ_LZZAHL,
           cca.Change_FLAT_ZINS,
           cca.Change_FLATRATE,
           cca.Change_Total_Cost,
           crs.CR_Count,
           crs.Latest_CR_Date
    FROM Base b
    LEFT JOIN LatestDeviceChange ldc ON ldc.ID_Full=b.ID_Full
    LEFT JOIN LatestStandortChange lsc ON lsc.ID_Full=b.ID_Full
    LEFT JOIN LatestPOBChange lpc ON lpc.ID_Full=b.ID_Full
    LEFT JOIN POBChangeAgg pca ON pca.ID_Full=b.ID_Full
    LEFT JOIN BaseParts bp ON bp.ID_Full=b.ID_Full
    LEFT JOIN ChangeCostAgg cca ON cca.ID_Full=b.ID_Full
    LEFT JOIN CRStats crs ON crs.ID_Full=b.ID_Full;
    """
    try:
        conn.execute(view_sql)
    except Exception as e:
        print(f"View creation failed: {e}")
    conn.commit()

def create_mes_table(conn):
    """
    Create the MES table used to store monthly metrics imported from MES.csv.

    Columns (all TEXT unless metric columns which are REAL):
    - DB ID
    - Gerät (stored as Device)
    - BL
    - Profit Center
    - Spec
    - Sales Order
    - Sales order item (normalized to remove trailing .0)
    - VBAK-Contract Status
    - FARR-START_DATE (date text in D/M/YYYY)
    - VBAP-Planned Start-Date (date text in D/M/YYYY)
    - Source POB Type (short text)
    - Est. Revenue Date (date text in D/M/YYYY)
    - Order Entry (REAL)
    - Revenue (REAL)
    - Total direct Costs (REAL)
    - Order Backlog (REAL)
    """
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS MES (
                "DB ID" TEXT,
                Device TEXT,
                BL TEXT,
                "Profit Center" TEXT,
                Spec TEXT,
                "Sales Order" TEXT,
                "Sales order item" TEXT,
                "VBAK-Contract Status" TEXT,
                "FARR-START_DATE" TEXT,
                "VBAP-Planned Start-Date" TEXT,
                "Source POB Type" TEXT,
                "IFRS15 ID" TEXT,
                "Est. Revenue Date" TEXT,
                "Period/Year" TEXT,
                "Record Type" TEXT,
                "Order Entry" REAL,
                Revenue REAL,
                "Total direct Costs" REAL,
                "Order Backlog" REAL,
                FOREIGN KEY ("DB ID") REFERENCES DatenbankID(ID_Full)
            );
            """
        )
        # Ensure Period/Year column exists if table pre-dated change
        cur = conn.cursor()
        cur.execute("PRAGMA table_info(MES);")
        cols = [r[1] for r in cur.fetchall()]
        if "Period/Year" not in cols:
            try:
                conn.execute("ALTER TABLE MES ADD COLUMN \"Period/Year\" TEXT;")
            except Exception as e:
                print(f"MES Period/Year add failed: {e}")
        # Ensure Record Type column exists if table pre-dated change
        cur.execute("PRAGMA table_info(MES);")
        cols = [r[1] for r in cur.fetchall()]
        if "Record Type" not in cols:
            try:
                conn.execute("ALTER TABLE MES ADD COLUMN \"Record Type\" TEXT;")
            except Exception as e:
                print(f"MES Record Type add failed: {e}")
        # Ensure Source POB Type column exists for legacy tables
        cur.execute("PRAGMA table_info(MES);")
        cols = [r[1] for r in cur.fetchall()]
        if "Source POB Type" not in cols:
            try:
                conn.execute("ALTER TABLE MES ADD COLUMN \"Source POB Type\" TEXT;")
            except Exception as e:
                print(f"MES Source POB Type add failed: {e}")
        # Ensure IFRS15 ID column exists for legacy tables
        cur.execute("PRAGMA table_info(MES);")
        cols = [r[1] for r in cur.fetchall()]
        if "IFRS15 ID" not in cols:
            try:
                conn.execute("ALTER TABLE MES ADD COLUMN \"IFRS15 ID\" TEXT;")
            except Exception as e:
                print(f"MES IFRS15 ID add failed: {e}")
        # Ensure Est. Revenue Date column exists for legacy tables
        cur.execute("PRAGMA table_info(MES);")
        cols = [r[1] for r in cur.fetchall()]
        if "Est. Revenue Date" not in cols:
            try:
                conn.execute("ALTER TABLE MES ADD COLUMN \"Est. Revenue Date\" TEXT;")
            except Exception as e:
                print(f"MES Est. Revenue Date add failed: {e}")
    except Exception as e:
        print(f"MES table creation failed: {e}")
    conn.commit()

    # View: loose matches for VorMig rows with empty item but matching Sales_Order,
    # accepted only if there is no better exact match and mapping is unambiguous (one mapping per Sales_Order).
    # Ensure idempotent creation to avoid 'already exists' errors on reruns
    try:
        conn.execute("DROP VIEW IF EXISTS v_SalesOrderLooseMatches")
    except Exception:
        pass
    vm_loose_sql = """
    CREATE VIEW v_SalesOrderLooseMatches AS
    WITH EmptyItems AS (
        SELECT v.Sales_Order, v.Sales_Order_Item
        FROM VorMig v
        WHERE v.Sales_Order IS NOT NULL AND trim(IFNULL(v.Sales_Order_Item,'')) = ''
    ), MapCounts AS (
        SELECT Sales_Order, COUNT(*) AS MapCount
        FROM VorMig
        GROUP BY Sales_Order
    ), BetterExactExists AS (
        SELECT ei.Sales_Order,
               CASE WHEN EXISTS (
                   SELECT 1
                   FROM VorMig v2
                   JOIN VorMig s2
                        ON s2.Sales_Order = v2.Sales_Order
                       AND s2.Sales_Order_Item = v2.Sales_Order_Item
                   WHERE v2.Sales_Order = ei.Sales_Order
                     AND trim(IFNULL(v2.Sales_Order_Item,'')) <> ''
               ) THEN 1 ELSE 0 END AS HasExact
        FROM EmptyItems ei
    )
    SELECT ei.Sales_Order,
           '' AS Sales_Order_Item,
           vm.Sales_Order_Item AS Mapped_Item,
           vm.ID_Full,
           mc.MapCount,
           be.HasExact,
           CASE
             WHEN be.HasExact = 1 THEN 'excluded: exact match exists'
             WHEN mc.MapCount > 1 THEN 'ambiguous: multiple mappings for Sales Order'
             ELSE 'accepted: unambiguous SO-only match'
           END AS Match_Reason
    FROM EmptyItems ei
    JOIN VorMig vm ON vm.Sales_Order = ei.Sales_Order
    LEFT JOIN MapCounts mc ON mc.Sales_Order = ei.Sales_Order
    LEFT JOIN BetterExactExists be ON be.Sales_Order = ei.Sales_Order
    WHERE be.HasExact = 0 AND mc.MapCount = 1;
    """
    try:
        conn.execute(vm_loose_sql)
    except Exception as e:
        # Keep this print for unexpected SQL errors (syntax, missing tables, etc.).
        # With DROP VIEW IF EXISTS above, 'already exists' should not occur anymore.
        print(f"Loose match view creation failed: {e}")
    conn.commit()

    # View: normalized missing pairs by comparing normalized SO and Item between vorMig file input and VorMig mapping
    try:
        conn.execute("DROP VIEW IF EXISTS v_VorMigMissingNormalized")
    except Exception:
        pass

    vm_missing_sql = """
    CREATE VIEW v_VorMigMissingNormalized AS
    WITH NormInput AS (
        SELECT
            trim(replace(replace([Sales Order], '\t',' '), '  ', ' ')) AS Sales_Order,
            trim(replace(replace([Sales order item], '\t',' '), '  ', ' ')) AS Sales_Order_Item,
            CASE
              WHEN typeof([Sales order item])='real' AND [Sales order item]=CAST([Sales order item] AS INT) THEN CAST([Sales order item] AS INT)
              ELSE [Sales order item]
            END AS Item_Coerced
        FROM (SELECT * FROM VorMig) -- placeholder if you later stage vorMig input in a table
    ), NormMap AS (
        SELECT
            trim(replace(replace(Sales_Order, '\t',' '), '  ', ' ')) AS Sales_Order,
            trim(replace(replace(Sales_Order_Item, '\t',' '), '  ', ' ')) AS Sales_Order_Item
        FROM VorMig
    )
    SELECT ni.Sales_Order, ni.Sales_Order_Item
    FROM NormInput ni
    LEFT JOIN NormMap nm
      ON ni.Sales_Order = nm.Sales_Order AND ni.Sales_Order_Item = nm.Sales_Order_Item
    WHERE IFNULL(ni.Sales_Order,'') <> ''
      AND IFNULL(ni.Sales_Order_Item,'') <> ''
      AND nm.Sales_Order IS NULL;
    """
    try:
        conn.execute(vm_missing_sql)
    except Exception as e:
        print(f"Normalized missing view creation failed: {e}")
    conn.commit()

def create_plan_costs_per_period_table(conn):
    """
    Create PlanCostsPerPeriod table and indexes.

    Columns:
    - DB_ID (TEXT) FK to DatenbankID(DB_ID)
    - Period/Year (TEXT) in format MM.YYYY
    - Total_Plan_Costs (REAL)
    """
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS PlanCostsPerPeriod (
                DB_ID TEXT NOT NULL,
                "Period/Year" TEXT NOT NULL,
                Total_Plan_Costs REAL NOT NULL,
                FOREIGN KEY (DB_ID) REFERENCES DatenbankID(ID_Full)
            );
            """
        )
        # Helpful indexes
        conn.execute("CREATE INDEX IF NOT EXISTS idx_pc_period ON PlanCostsPerPeriod(""Period/Year"")")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_pc_dbid ON PlanCostsPerPeriod(DB_ID)")
    except sqlite3.DatabaseError as e:
        print(f"PlanCostsPerPeriod table creation failed: {e}")
    conn.commit()

def populate_plan_costs_per_period(conn):
    """
    Populate PlanCostsPerPeriod from existing tables.

    Rules confirmed by user:
    - Period format is MM.YYYY.
    - Base start and duration from POB; apply summed deltas from ChangePOB per ID_Full.
    - Sum Costs.Amount + ChangeCosts.Amount per ID_Full (all types included for now).
    - If final duration <= 0 or missing, skip and log ID.
    - POB_Start input format is DD/MM/YYYY; only month granularity is used.
    """
    cur = conn.cursor()
    # Fetch base data per ID_Full
    try:
        cur.execute(
            """
            SELECT d.ID_Full AS DB_ID,
                   p.POB_Start,
                   p.POB_Laufzeit,
                   IFNULL(cp.Sum_Start, 0) AS Delta_Start,
                   IFNULL(cp.Sum_Laufzeit, 0) AS Delta_Laufzeit,
                   IFNULL(csum.Base_Costs, 0.0) AS Base_Costs,
                   IFNULL(ccsum.Change_Costs, 0.0) AS Change_Costs
            FROM DatenbankID d
            LEFT JOIN POB p ON p.ID_Full = d.ID_Full
            LEFT JOIN (
                SELECT cr.ID_Full,
                       SUM(COALESCE(cpo.POB_Start, 0)) AS Sum_Start,
                       SUM(COALESCE(cpo.POB_Laufzeit, 0)) AS Sum_Laufzeit
                FROM ChangeRequest cr
                LEFT JOIN ChangePOB cpo ON cpo.CR_ID = cr.CR_ID
                GROUP BY cr.ID_Full
            ) AS cp ON cp.ID_Full = d.ID_Full
            LEFT JOIN (
                SELECT ID_Full, SUM(COALESCE(Amount,0)) AS Base_Costs
                FROM Costs
                GROUP BY ID_Full
            ) AS csum ON csum.ID_Full = d.ID_Full
            LEFT JOIN (
                SELECT cr.ID_Full, SUM(COALESCE(cc.Amount,0)) AS Change_Costs
                FROM ChangeRequest cr
                LEFT JOIN ChangeCosts cc ON cc.CR_ID = cr.CR_ID
                GROUP BY cr.ID_Full
            ) AS ccsum ON ccsum.ID_Full = d.ID_Full
            WHERE p.POB_Start IS NOT NULL AND TRIM(p.POB_Start) <> ''
            """
        )
        rows = cur.fetchall()
    except sqlite3.DatabaseError as e:
        print(f"PlanCostsPerPeriod source query failed: {e}")
        return

    def parse_dd_mm_yyyy(s: str):
        try:
            s = s.strip()
            parts = s.split('/')
            if len(parts) != 3:
                return None
            # parts: DD/MM/YYYY
            mm = int(parts[1])
            yyyy = int(parts[2])
            if 1 <= mm <= 12 and 1900 <= yyyy <= 2100:
                return (mm, yyyy)
        except Exception:
            pass
        return None

    def shift_month(mm: int, yyyy: int, delta: int):
        # Return shifted month/year by delta months
        total = (yyyy * 12 + (mm - 1)) + delta
        new_y = total // 12
        new_m = (total % 12) + 1
        return new_m, new_y

    # Clear existing contents to fully rebuild
    try:
        conn.execute("DELETE FROM PlanCostsPerPeriod")
        conn.commit()
    except sqlite3.DatabaseError as e:
        print(f"Failed to clear PlanCostsPerPeriod: {e}")

    ins = conn.cursor()
    for (db_id, pob_start, pob_laufzeit, delta_start, delta_laufzeit, base_costs, change_costs) in rows:
        parsed = parse_dd_mm_yyyy(str(pob_start))
        if parsed is None:
            print(f"PlanCostsPerPeriod skip: invalid POB_Start '{pob_start}' for {db_id}")
            continue
        mm0, yy0 = parsed
        # Apply shifts (delta_start is in months)
        mm1, yy1 = shift_month(mm0, yy0, int(delta_start or 0))
        # Final duration
        try:
            base_dur = int(float(pob_laufzeit)) if pob_laufzeit is not None and str(pob_laufzeit).strip() != '' else None
        except Exception:
            base_dur = None
        final_dur = (base_dur or 0) + int(delta_laufzeit or 0)
        if final_dur is None or final_dur <= 0:
            print(f"PlanCostsPerPeriod error: non-positive duration ({final_dur}) for {db_id}; skipping")
            continue
        total_budget = float((base_costs or 0.0) + (change_costs or 0.0))
        # Ignore IDs with aggregated total plan costs equal to 0
        if round(total_budget, 2) == 0.0:
            continue
        per_month = total_budget / final_dur if final_dur > 0 else 0.0
        # Round to 2 decimal places as requested
        per_month = round(per_month, 2)
        # Insert one row per month
        cur_mm, cur_yy = mm1, yy1
        for k in range(final_dur):
            period = f"{cur_mm}.{cur_yy}"
            try:
                ins.execute(
                    "INSERT INTO PlanCostsPerPeriod (DB_ID, \"Period/Year\", Total_Plan_Costs) VALUES (?, ?, ?)",
                    (db_id, period, per_month)
                )
            except sqlite3.DatabaseError as e:
                print(f"Insert failed for {db_id} {period}: {e}")
            # next month
            cur_mm, cur_yy = shift_month(cur_mm, cur_yy, 1)
    conn.commit()

    # Unified view linking ChangeRequest to VorMigMetrics by ID_Full and month (no grouping)
    # AE_Datum's month is aligned to YYYY-MM-01 for matching. Missing metrics default to 0.00.
    cr_metrics_sql = """
    CREATE VIEW v_ChangeRequestWithMetrics AS
    SELECT
        cr.CR_ID,
        cr.ID_Full,
        cr.CR,
        cr.AE_Datum,
        cr.Kat1,
        cr.Kat2,
        cr.Aend_Geraet,
        cr.Aend_Standort,
        cr.Profitcenter,
        cr.BL,
        cr.COCIR_Segment_VOL,
        cr.COCIR_SEGMENT_STK,
        COALESCE(vm.Order_Entry, 0.00) AS Order_Entry,
        COALESCE(vm.Revenue, 0.00) AS Revenue,
        COALESCE(vm.Total_Direct_Costs, 0.00) AS Total_Direct_Costs,
        COALESCE(vm.Order_Backlog, 0.00) AS Order_Backlog,
        vm.Period AS Metric_Period
    FROM ChangeRequest cr
    LEFT JOIN VorMigMetrics vm
      ON vm.ID_Full = cr.ID_Full
     AND vm.Period = (
            CASE
                WHEN cr.AE_Datum IS NOT NULL AND TRIM(cr.AE_Datum) <> '' THEN
                    substr(cr.AE_Datum, 1, 7) || '-01'
                ELSE NULL
            END
        );
    """
    try:
        conn.execute(cr_metrics_sql)
    except Exception as e:
        print(f"ChangeRequest+Metrics view creation failed: {e}")
    conn.commit()

    # Flat ChangeRequest export view with requested German column names
    cr_flat_sql = """
    CREATE VIEW v_ChangeRequestFlat AS
    WITH CostAgg AS (
        SELECT CR_ID,
               ROUND(SUM(CASE WHEN Cost_Type='KP_EQ' THEN Amount END),2) AS "Änd_KPnetto_EQ",
               ROUND(SUM(CASE WHEN Cost_Type='KP_EQZINS' THEN Amount END),2) AS "Änd_KPnetto_EQZins",
               ROUND(SUM(CASE WHEN Cost_Type='KP_EQRW' THEN Amount END),2) AS "Änd_KPnetto_EQRW",
               ROUND(SUM(CASE WHEN Cost_Type='KP_CS' THEN Amount END),2) AS "Änd_KPnetto_CS",
               ROUND(SUM(CASE WHEN Cost_Type='FLAT_EQ_LZFIN' THEN Amount END),2) AS "ÄA_Flat_EQ_LZFin",
               ROUND(SUM(CASE WHEN Cost_Type='FLAT_EQ_LZZAHL' THEN Amount END),2) AS "ÄA_Flat_EQ_LZZahl",
               ROUND(SUM(CASE WHEN Cost_Type='FLAT_ZINS' THEN Amount END),2) AS "ÄA_Flat_Zins",
               ROUND(SUM(CASE WHEN Cost_Type='FLATRATE' THEN Amount END),2) AS "ÄA_Flatrate",
               ROUND(SUM(CASE WHEN Cost_Type='AEK_TP' THEN Amount END),2) AS "Änd_Kosten_TP",
               ROUND(SUM(CASE WHEN Cost_Type='AEK_LOK' THEN Amount END),2) AS "Änd_Kosten_lok",
               ROUND(SUM(CASE WHEN Cost_Type='AEK_CS' THEN Amount END),2) AS "Änd_Kosten_CS"
        FROM ChangeCosts
        GROUP BY CR_ID
    ), POBAgg AS (
        SELECT CR_ID,
               SUM(COALESCE(POB_Start,0)) AS "Änd_POB_Start",
               SUM(COALESCE(POB_Laufzeit,0)) AS "Änd_POB_Laufzeit"
        FROM ChangePOB
        GROUP BY CR_ID
    )
    SELECT
        cr.CR_ID,
        cr.ID_Full AS ID,
        cr.CR,
        cr.AE_Datum AS "ÄA_Datum",
        cr.Kat1 AS "Änd_Kategorie1",
        cr.Kat2 AS "Änd_Kategorie2",
        cr.Aend_Geraet AS "Änd_Gerät",
        cr.Aend_Standort AS "Änd_Standort",
        p."Änd_POB_Start",
        p."Änd_POB_Laufzeit",
        c."Änd_KPnetto_EQ",
        c."Änd_KPnetto_EQZins",
        c."Änd_KPnetto_EQRW",
        c."Änd_KPnetto_CS",
        c."ÄA_Flat_EQ_LZFin",
        c."ÄA_Flat_EQ_LZZahl",
        c."ÄA_Flat_Zins",
        c."ÄA_Flatrate",
        (SELECT Content FROM ChangeTexts WHERE CR_ID=cr.CR_ID AND Text_Type='TEXT_KUNDE' LIMIT 1) AS "ÄA_Text_Kunde",
        (SELECT Content FROM ChangeTexts WHERE CR_ID=cr.CR_ID AND Text_Type='TEXT_FREIGABE' LIMIT 1) AS "ÄA_Text_Freigabe",
        (SELECT Content FROM ChangeTexts WHERE CR_ID=cr.CR_ID AND Text_Type='TEXT' LIMIT 1) AS "ÄA_Text",
        (SELECT Content FROM ChangeTexts WHERE CR_ID=cr.CR_ID AND Text_Type='KOMM_INT' LIMIT 1) AS "Komm_int",
        (SELECT Content FROM ChangeTexts WHERE CR_ID=cr.CR_ID AND Text_Type='KOMM_EXT' LIMIT 1) AS "Komm_ext",
        (SELECT Content FROM ChangeTexts WHERE CR_ID=cr.CR_ID AND Text_Type='NCC_MELD' LIMIT 1) AS "NCC-Meld",
        cr.Profitcenter AS "Profit Center",
        cr.BL,
        cr.COCIR_Segment_VOL,
        cr.COCIR_SEGMENT_STK
    FROM ChangeRequest cr
    LEFT JOIN CostAgg c ON c.CR_ID=cr.CR_ID
    LEFT JOIN POBAgg p ON p.CR_ID=cr.CR_ID;
    """
    try:
        conn.execute(cr_flat_sql)
    except Exception as e:
        print(f"ChangeRequestFlat view creation failed: {e}")
    conn.commit()

    # View: Device_Info with Profitcenter/BL (from Device_Info_Profitcenter) and
    # occurrence counts of matching Device rows per (Device_Info_ID, Profitcenter, BL)
    try:
        conn.execute("DROP VIEW IF EXISTS v_DeviceInfoByName")
    except Exception:
        pass
    device_info_view_sql = """
    CREATE VIEW v_DeviceInfoByName AS
    SELECT
        di.*,
        dip.Profitcenter AS Profitcenter,
        dip.BL AS BL,
        COUNT(d.ID_Full) AS Occurrences
    FROM Device_Info di
    LEFT JOIN Device_Info_Profitcenter dip ON dip.Device_Info_ID = di.Device_Info_ID
    LEFT JOIN Device d 
        ON d.Device_Info_ID = di.Device_Info_ID 
       AND d.Profitcenter = dip.Profitcenter 
       AND d.BL = dip.BL
    GROUP BY di.Device_Info_ID, Profitcenter, BL;
    """
    try:
        conn.execute(device_info_view_sql)
    except Exception as e:
        print(f"Device_Info view creation failed: {e}")
    conn.commit()
