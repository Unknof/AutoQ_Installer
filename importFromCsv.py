import os
import re
import pandas as pd
from typing import Optional
from utils.normalize import (
    as_str as _as_str,
    normalize_so_item,
    parse_amount,
    parse_int,
    normalize_item as _normalize_item,
    normalize_date as _normalize_date,
    parse_pob_start,
)

from schema_setup import connect_db, create_mes_table
from logging_setup import setup_logging
from db.sql import (
    INSERT_PROJECT, INSERT_PROFITCENTER, SELECT_DEVICE_INFO_ID, INSERT_DEVICE_INFO,
    INSERT_DBNK_ID, INSERT_DEVICE, INSERT_DEVICE_INFO_PROFITCENTER, UPSERT_POB,
    INSERT_COST, SELECT_DBNK_EXISTS, INSERT_CHANGEREQUEST, INSERT_CHANGEPOB,
    INSERT_CHANGECOSTS, INSERT_CHANGETEXTS,
)

# --------------------------
# Helpers
# --------------------------



# --------------------------
# Importers
# --------------------------

def import_basis_csv(conn, path: str):
    logger = setup_logging()
    df = pd.read_csv(path, dtype=str)
    required_cols = ["ID", "AEK_Gerät", "AEK_Standort", "Profit Center", "BL"]
    for col in required_cols:
        if col not in df.columns:
            raise ValueError(f"[ImportFail] Basis/Daten missing required column '{col}' in {path}")
    cur = conn.cursor()
    for _, row in df.iterrows():
        full_id_raw = row.get("ID")
        full_id = _as_str(full_id_raw)
        if not full_id:
            continue
        parts = full_id.split('.')
        if len(parts) < 5:
            print(f"[Basis] Skipping malformed ID '{full_id}'")
            continue
        project_id, position_id, position_version, origin, position_type = parts[0], parts[1], parts[2], parts[3], parts[4]
        device_name = _as_str(row.get("AEK_Gerät"))
        standort = _as_str(row.get("AEK_Standort"))
        profitcenter = _as_str(row.get("Profit Center"))
        bl = _as_str(row.get("BL"))

        # Project
        if project_id:
            cur.execute(INSERT_PROJECT, (project_id,))

        # Profitcenter (kept as a dictionary table even if Device no longer FKs to it)
        if profitcenter and bl:
            cur.execute(INSERT_PROFITCENTER, (profitcenter, bl))

        # Device_Info
        if device_name:
            cur.execute(SELECT_DEVICE_INFO_ID, (device_name,))
            res = cur.fetchone()
            if res:
                device_info_id = res[0]
            else:
                cur.execute(INSERT_DEVICE_INFO, (device_name,))
                device_info_id = cur.lastrowid
        else:
            cur.execute(SELECT_DEVICE_INFO_ID, ("UNNAMED",))
            res = cur.fetchone()
            if res:
                device_info_id = res[0]
            else:
                cur.execute(INSERT_DEVICE_INFO, ("UNNAMED",))
                device_info_id = cur.lastrowid

        # DatenbankID (per latest schema)
        cur.execute(INSERT_DBNK_ID, (full_id, position_id, position_version, project_id, origin, position_type, None))

        # Device (Location mirrors Standort; composite PK prevents dupes)
        cur.execute(INSERT_DEVICE, (full_id, device_info_id, standort))

        # Link Device_Info to Profitcenter only for EQ position types; allow BL to be NULL
        if position_type == 'EQ' and profitcenter:
            try:
                cur.execute(INSERT_DEVICE_INFO_PROFITCENTER, (device_info_id, profitcenter, bl))
            except Exception as e:
                logger.warning(f"[Basis] Failed linking Device_Info_ID {device_info_id} to Profitcenter {profitcenter}/{bl}: {e}")

        # POB (baseline per ID_Full if present)
        pob_start = parse_pob_start(row.get('AEK_POB_Start'))
        pob_laufzeit = parse_int(row.get('AEK_POB_Laufzeit')) if 'AEK_POB_Laufzeit' in df.columns else None
        pob_umsatz = parse_amount(row.get('AEK_POB_UmsatzPV')) if 'AEK_POB_UmsatzPV' in df.columns else None
        pob_zins = parse_amount(row.get('AEK_POBEQ_Zins')) if 'AEK_POBEQ_Zins' in df.columns else None
        if any(v is not None for v in [pob_start, pob_laufzeit, pob_umsatz, pob_zins]):
            # Ensure unique per ID_Full using UPSERT behavior
            cur.execute(UPSERT_POB, (full_id, pob_start, pob_laufzeit, pob_umsatz, pob_zins))

        # Costs (tall)
        def add_cost(col_name: str, cost_type: str):
            if col_name in df.columns:
                amt = parse_amount(row.get(col_name))
                if amt is not None:
                    cur.execute(INSERT_COST, (full_id, cost_type, amt))
        add_cost('AEK_Kosten_TP', 'AEK_TP')
        add_cost('AEK_Kosten_lok', 'AEK_LOK')
        add_cost('AEK_Kosten_CS', 'AEK_CS')
        add_cost('AEK_KPnetto_EQ', 'KP_EQ')
        add_cost('AEK_KPnetto_EQRW', 'KP_EQRW')
        add_cost('AEK_KPnetto_EQZins', 'KP_EQZINS')
        add_cost('AEK_KPnetto_CS', 'KP_CS')
        add_cost('AEK_Flatrate', 'FLATRATE')

    conn.commit()
    logger.info(f"[Basis] Imported {len(df)} rows from {path}")


def import_change_requests_csv(conn, path: str):
    logger = setup_logging()
    df = pd.read_csv(path, dtype=str)
    # Only require ID; ignore CR and LIPP-specific variants (e.g., 'ÄA_#alpha')
    if "ID" not in df.columns:
        raise ValueError(f"[ImportFail] ChangeRequests missing required column ID in {path}")
    cur = conn.cursor()

    def nonempty(s):
        return s is not None and str(s).strip() != '' and str(s).strip().lower() != 'nan'

    def to_int(v):
        try:
            return int(float(str(v).replace(',', '.')))
        except Exception:
            return None

    # cost and text mappings
    cost_map = [
        ("Änd_KPnetto_EQ", "KP_EQ"),
        ("Änd_KPnetto_EQZins", "KP_EQZINS"),
        ("Änd_KPnetto_EQRW", "KP_EQRW"),
        ("Änd_KPnetto_CS", "KP_CS"),
        ("Änd_Kosten_TP", "AEK_TP"),
        ("Änd_Kosten_lok", "AEK_LOK"),
        ("Änd_Kosten_CS", "AEK_CS"),
        ("ÄA_Flat_EQ_LZFin", "FLAT_EQ_LZFIN"),
        ("ÄA_Flat_EQ_LZZahl", "FLAT_EQ_LZZAHL"),
        ("ÄA_Flat_Zins", "FLAT_ZINS"),
        ("ÄA_Flatrate", "FLATRATE"),
    ]
    text_map = [
        ("ÄA_Text_Kunde", "TEXT_KUNDE"),
        ("ÄA_Text_Freigabe", "TEXT_FREIGABE"),
        ("ÄA_Text", "TEXT"),
        ("Komm_int", "KOMM_INT"),
        ("Komm_ext", "KOMM_EXT"),
        ("NCC-Meld", "NCC_MELD"),
    ]

    for _, row in df.iterrows():
        full_id = _as_str(row.get("ID"))
        # Ignore CR; do not require or import it
        if not full_id:
            continue

        # ensure parent exists
        cur.execute(SELECT_DBNK_EXISTS, (full_id,))
        if cur.fetchone() is None:
            continue

        ae_datum = _as_str(row.get("ÄA_Datum"))
        kat1 = _as_str(row.get("Änd_Kategorie1"))
        kat2 = _as_str(row.get("Änd_Kategorie2"))
        aend_geraet = _as_str(row.get("Änd_Gerät"))
        aend_standort = _as_str(row.get("Änd_Standort"))
        profitcenter = _as_str(row.get("Profit Center"))
        bl = _as_str(row.get("BL"))

        # Always insert a new ChangeRequest; set CR to NULL (ignored)
        cur.execute(INSERT_CHANGEREQUEST, (full_id, ae_datum, kat1, kat2, aend_geraet, aend_standort, profitcenter, bl))
        cr_id = cur.lastrowid

        # Change POB
        pob_start = row.get("Änd_POB_Start")
        pob_laufzeit = row.get("Änd_POB_Laufzeit")
        if nonempty(pob_start) or nonempty(pob_laufzeit):
            cur.execute(INSERT_CHANGEPOB, (cr_id, to_int(pob_start), to_int(pob_laufzeit)))

        # Change Costs
        for col, ctype in cost_map:
            if col in df.columns:
                amt = parse_amount(row.get(col))
                if amt is not None and amt != 0.0:
                    cur.execute(INSERT_CHANGECOSTS, (cr_id, ctype, amt))

        # Change Texts
        for col, ttype in text_map:
            if col in df.columns and nonempty(row.get(col)):
                content = str(row.get(col)).strip()
                cur.execute(INSERT_CHANGETEXTS, (cr_id, ttype, content))

    conn.commit()
    logger.info(f"[ChangeRequests] Imported {len(df)} rows from {path}")


def import_mapping_csv(conn, path: str):
    # Removed: Not used in the current shipping workflow
    raise NotImplementedError("import_mapping_csv has been removed from the shipping build")


def import_vormig_metrics_csv(conn, path: str):
    # Removed: Not used in the current shipping workflow
    raise NotImplementedError("import_vormig_metrics_csv has been removed from the shipping build")


def import_mes_csv(conn, path: str):
    logger = setup_logging()
    # Ensure table exists
    create_mes_table(conn)
    df = pd.read_csv(path, dtype=str)
    # Columns we expect to map
    cols = {
        "DB ID": "DB ID",
        "Gerät": "Gerät",
        "BL": "BL",
        "Profit Center": "Profit Center",
        "Spec": "Spec",
        "Sales Order": "Sales Order",
        "Sales order item": "Sales order item",
        "VBAK-Contract Status": "VBAK-Contract Status",
        "FARR-START_DATE": "FARR-START_DATE",
        "VBAP-Planned Start-Date": "VBAP-Planned Start-Date",
        "IFRS15 ID": "IFRS15 ID",
        "Period/Year": "Period/Year",
        "Order Entry": "Order Entry",
        "Revenue": "Revenue",
        "Total direct Costs": "Total direct Costs",
        "Order Backlog": "Order Backlog",
    }
    missing_required = [c for c in cols if c not in df.columns]
    # Record Type is optional; warn if missing but do not skip import
    has_record_type = "Record Type" in df.columns
    # Source POB Type is optional; populate when present
    has_source_pob_type = "Source POB Type" in df.columns
    # IFRS15 ID is required; enforce presence via cols above
    # Est. Revenue Date is optional; populate when present
    has_est_revenue_date = "Est. Revenue Date" in df.columns
    if not has_record_type:
        # just note via print, continue import
        pass
    if missing_required:
        raise ValueError(f"[ImportFail] MES missing required columns in {path}: {missing_required}")

    cur = conn.cursor()
    inserted = 0
    for _, r in df.iterrows():
        db_id = _as_str(r.get("DB ID"))
        device = _as_str(r.get("Gerät"))
        bl = _as_str(r.get("BL"))
        profit_center = _as_str(r.get("Profit Center"))
        spec = _as_str(r.get("Spec"))
        sales_order = _as_str(r.get("Sales Order"))
        sales_item = _normalize_item(r.get("Sales order item")) or ''
        vbak_status = _as_str(r.get("VBAK-Contract Status"))
        farr_start = _normalize_date(r.get("FARR-START_DATE"))
        vbap_planned_start = _normalize_date(r.get("VBAP-Planned Start-Date"))
        source_pob_type = _as_str(r.get("Source POB Type")) if has_source_pob_type else None
        ifrs15_id = _as_str(r.get("IFRS15 ID"))
        est_revenue_date = _normalize_date(r.get("Est. Revenue Date")) if has_est_revenue_date else None
        # Keep raw fiscal period string (e.g. '1.2020') without conversion
        period_year = _as_str(r.get("Period/Year"))
        record_type = _as_str(r.get("Record Type")) if has_record_type else None
        order_entry = parse_amount(r.get("Order Entry"))
        revenue = parse_amount(r.get("Revenue"))
        tdc = parse_amount(r.get("Total direct Costs"))
        backlog = parse_amount(r.get("Order Backlog"))

        cur.execute(
            """
            INSERT INTO MES (
                "DB ID", Device, BL, "Profit Center", Spec, "Sales Order", "Sales order item",
                "VBAK-Contract Status", "FARR-START_DATE", "VBAP-Planned Start-Date", "Source POB Type", "IFRS15 ID", "Est. Revenue Date", "Period/Year", "Record Type",
                "Order Entry", Revenue, "Total direct Costs", "Order Backlog"
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                db_id, device, bl, profit_center, spec, sales_order, sales_item,
                vbak_status, farr_start, vbap_planned_start, source_pob_type, ifrs15_id, est_revenue_date, period_year, record_type,
                order_entry, revenue, tdc, backlog
            )
        )
        inserted += 1
    conn.commit()
    logger.info(f"[MES] Imported {inserted} rows from {path}")




# --------------------------
# Orchestrator
# --------------------------

def import_from_folder(db_path: str = "project_data.sqlite", source_dir: str = "TestData"):
    logger = setup_logging()
    conn = connect_db(db_path)
    # Project mode (temporary): import only Daten/Basis, ChangeRequests, MES from given folder
    basis_or_daten_path = None
    cr_path = None
    mes_path = None
    # find files by common names (case-insensitive)
    for name in os.listdir(source_dir):
        low = name.lower()
        p = os.path.join(source_dir, name)
        if not os.path.isfile(p) or not low.endswith('.csv'):
            continue
        if low == 'basis.csv' or low == 'daten.csv':
            basis_or_daten_path = p
        elif low == 'changerequests.csv':
            cr_path = p
        elif low == 'mes.csv':
            mes_path = p

    if basis_or_daten_path:
        try:
            conn.execute("BEGIN")
            import_basis_csv(conn, basis_or_daten_path)
            conn.commit()
        except Exception as e:
            conn.rollback()
            logger.error(f"[ImportFail] Basis/Daten import failed: {e}")
            raise
    else:
        conn.close()
        raise FileNotFoundError(f"[ImportFail] Basis/Daten CSV not found in {source_dir}")

    if cr_path:
        try:
            conn.execute("BEGIN")
            import_change_requests_csv(conn, cr_path)
            conn.commit()
        except Exception as e:
            conn.rollback()
            logger.error(f"[ImportFail] ChangeRequests import failed: {e}")
            raise
    else:
        conn.close()
        raise FileNotFoundError(f"[ImportFail] ChangeRequests.csv not found in {source_dir}")

    # Temporarily skip VorMig mapping/metrics (Uel.csv/Mapping.csv and VorMig.csv)
    # Intentionally silent to avoid noisy logs.

    # Planned costs removed from workflow

    if mes_path:
        try:
            conn.execute("BEGIN")
            import_mes_csv(conn, mes_path)
            conn.commit()
        except Exception as e:
            conn.rollback()
            logger.error(f"[ImportFail] MES import failed: {e}")
            raise
    else:
        conn.close()
        raise FileNotFoundError(f"[ImportFail] MES.csv not found in {source_dir}")

    conn.close()
    logger.info("Done.")


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Import DB data from CSV folder')
    parser.add_argument('--db', default='project_data.sqlite', help='SQLite DB path')
    parser.add_argument('--src', default='TestData', help='Source folder containing CSVs')
    args = parser.parse_args()
    import_from_folder(db_path=args.db, source_dir=args.src)
