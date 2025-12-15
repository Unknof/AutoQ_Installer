# Tests

This folder contains a lightweight SQL-based test suite for validating data quality in the SQLite database. Each test returns “violating” rows. The runner writes those rows as CSVs — it does not judge pass/fail.

## Workflow (New)

- Output location: Results are written to `db_output/{PROJECT}_testResults/latest`.
- Archiving: Before each run, any existing CSVs in `latest` are archived to a timestamped folder `db_output/{PROJECT}_testResults/old_DDMMYYYY_HHMMSS`.
- Lock check: If previous CSVs in `latest` are open (e.g., in Excel) and locked, the runner lists them and aborts; close the files and re-run.
- Neutral logs: The runner prints per-test lines like `Result: <Test Name> (rows=N) delta=±K` and a final `Overall: DONE`. No PASS/FAIL is printed.
- Exit code: The runner exits with code `0` after completing, except in the lock-check abort scenario.

## Usage

Run all tests for a project:

```powershell
python tests/test-suite.py --db project_data.sqlite --project VOKK
```

List available tests:

```powershell
python tests/test-suite.py --list
```

- Optional: `--threshold` adjusts the percentage used by the “KP_EQ Without Revenue” test (default 10.0).
- Optional: `--refdate` sets the reference date for the “No Past Time Plan Start Date” test (default: today).

## Adding Tests

Edit `tests/test-suite.py` and append a `SqlTest` with a descriptive name and a query that returns the violating rows. Project scoping (`--project`) filters results to IDs belonging to that project when an ID column is present (`DB ID`, `ID_Full`, or `DB_ID`).

Example template:

```python
TESTS.append(
    SqlTest(
        name="Your Test Name",
        query=(
            "SELECT * FROM YourTable WHERE <violation condition>;"
        ),
    )
)
```

## Included Tests

- Sales Order Status Check: Flags `MES` rows where `VBAK-Contract Status` is `P` and `Sales Order` starts with `56`.
- MES DB Profitcenter Mismatch: Compares `MES.Profit Center` to DB mapping (`Device_Info_Profitcenter` via `Device`) and lists mismatches per `DB ID`.
- MES DB ID Multiple Profitcenter Details: For `DB ID`s with more than one `Profit Center` in `MES`, lists all occurrences including `Sales Order` and `Sales order item`.
- MES Device Name: For `Spec='EQ'`, flags device names in `MES` not found in `Device_Info`.
- EQ Device Multi Profitcenter: Flags EQ devices mapped to more than one distinct `(Profitcenter|BL)` combination.
- Device_Info Profitcenter Coverage: Flags EQ device names in use without a mapping in `Device_Info_Profitcenter`.
- Plan Start Date Equals Actual Start Date Check: Flags rows where both `FARR-START_DATE` and `VBAP-Planned Start-Date` are present but not equal.
- Order Backlog Check: For each `DB ID`, checks `SUM(Order Entry) - SUM(Revenue) = SUM(Order Backlog)`; flags deviations.
- Revenue needs Order Entry: Flags `DB ID`s where total `Revenue > 0` but total `Order Entry = 0`.
- Revenue Bigger Than Order Entry: Flags `DB ID`s where total `Revenue > Order Entry`.
- KP_EQ Without Revenue: Sums `AEK_TP` + `AEK_LOK` from both `Costs` and `ChangeCosts` per ID, compares to `MES.Revenue` and flags when costs exceed revenue by more than `--threshold` percent (default 10%).
- ID Consistency Check CR: Flags `ChangeRequest.ID_Full` values not present in `DatenbankID`.
- ID Consistency Check MES: Flags `MES.[DB ID]` values not present in `DatenbankID`.
- No Past Time Plan Start Date: When `FARR-START_DATE` is empty and `VBAP-Planned Start-Date` is present, flags rows where planned start is before the reference date.
- Cost or Revenue on Placeholder: For `Sales Order` starting with `55%` (and optionally explicit IDs via `--placeholders`), flags rows with non-zero `Revenue` or `Total direct Costs` (treats `Record Type='X'` as zero cost).
- Revenue or Costs before Planned Start: Flags rows where period (`Period/Year`) precedes `VBAP-Planned Start-Date` and `Revenue` or `Total direct Costs` is non-zero.
- MES Start Date per ID Integrity: For `DB ID`s with more than one distinct `VBAP-Planned Start-Date`, lists one representative row per variant.
- MES Start Date vs MIKA Start Date: Computes MIKA start from baseline `POB_Start` plus change deltas and flags differences vs `VBAP-Planned Start-Date`/`FARR-START_DATE`.
- Event-based Est Revenue Date vs MIKA: For `Source POB Type='Event-based'`, flags rows where `MES."Est. Revenue Date"` differs from computed MIKA start.
- Est. Revenue Date Integrity Check: Flags `DB ID`s with more than one distinct `MES."Est. Revenue Date"`.

---

## Deutsch (Übersicht & Anleitung)

Dieses Verzeichnis enthält eine SQL-basierte Test-Suite zur Qualitätsprüfung der Datenbank. Jede Abfrage liefert „regelverletzende“ Zeilen. Der Runner schreibt diese Zeilen als CSV – ohne PASS/FAIL-Bewertung.

### Ablauf (Neu)

- Ausgabepfad: Ergebnisse werden in `db_output/{PROJEKT}_testResults/latest` geschrieben.
- Archivierung: Vor jedem Lauf werden bestehende CSVs in `latest` nach `db_output/{PROJEKT}_testResults/old_DDMMYYYY_HHMMSS` archiviert.
- Sperrprüfung: Sind vorherige CSVs in `latest` geöffnet (z. B. in Excel) und gesperrt, listet der Runner diese Dateien auf und bricht ab. Bitte schließen und erneut starten.
- Neutrale Logs: Pro Test wird `Result: <Testname> (rows=N) delta=±K` ausgegeben; am Ende `Overall: DONE`. Keine PASS/FAIL-Ausgabe.
- Exit-Code: Der Runner beendet mit Code `0`, außer im Abbruchfall durch die Sperrprüfung.

### Verwendung

Alle Tests für ein Projekt ausführen:

```powershell
python tests/test-suite.py --db project_data.sqlite --project VOKK
```

Liste der verfügbaren Tests:

```powershell
python tests/test-suite.py --list
```

- Optional: `--threshold` passt den Prozentsatz für „KP_EQ Without Revenue“ an (Standard 10.0).
- Optional: `--refdate` setzt das Referenzdatum für „No Past Time Plan Start Date“ (Standard: heute).

### Tests (Auswahl)

- Sales Order Status Check: Meldet `MES`-Zeilen mit `VBAK-Contract Status='P'` und `Sales Order` beginnend mit `56`. -> 55er nummerband auch
- MES DB Profitcenter Mismatch: Vergleicht `MES.Profit Center` mit der DB-Zuordnung (`Device_Info_Profitcenter` über `Device`); listet Abweichungen pro `DB ID`.
- MES DB ID Multiple Profitcenter Details: Für `DB ID`s mit mehreren `Profit Center` in `MES`; listet alle Vorkommen inkl. `Sales Order`/`Sales order item`.
- MES Device Name: Für `Spec='EQ'`; meldet Gerätenamen in `MES`, die in `Device_Info` fehlen.
- EQ Device Multi Profitcenter: Meldet EQ-Geräte mit mehr als einer `(Profitcenter|BL)`-Kombination. <- macht wenig sinn -> test löschen
- Device_Info Profitcenter Coverage: EQ-Gerätenamen im Einsatz ohne Eintrag in `Device_Info_Profitcenter`. -> test löschen
- Plan Start Date Equals Actual Start Date Check: Meldet Zeilen, bei denen `FARR-START_DATE` und `VBAP-Planned Start-Date` beide vorhanden, aber ungleich sind. -> Monatweise vergleichen
- Order Backlog Check: Prüft pro `DB ID`, ob `SUM(Order Entry) - SUM(Revenue) = SUM(Order Backlog)`; meldet Abweichungen.
- Revenue needs Order Entry: Meldet `DB ID`s mit Gesamt-`Revenue > 0` und `Order Entry = 0`.
- Revenue Bigger Than Order Entry: Meldet `DB ID`s mit `Revenue > Order Entry`. -> Differenz kleiner 1 Euro
- KP_EQ Without Revenue: Summiert `AEK_TP` + `AEK_LOK` aus `Costs` und `ChangeCosts` je ID, vergleicht mit `MES.Revenue` und meldet Fälle über `--threshold` (Standard 10%).
-> Stattdessen Total direct costs > als revenue
-> Dann filtern via whitelist
- ID Consistency Check CR: Meldet `ChangeRequest.ID_Full`-Werte, die in `DatenbankID` fehlen.
- ID Consistency Check MES: Meldet `MES.[DB ID]`-Werte, die in `DatenbankID` fehlen.
- No Past Time Plan Start Date: Wenn `FARR-START_DATE` leer und `VBAP-Planned Start-Date` vorhanden; meldet Zeilen mit geplantem Start vor Referenzdatum.
- Cost or Revenue on Placeholder: Für `Sales Order` mit `55%` (optional explizite IDs via `--placeholders`); meldet Zeilen mit `Revenue` oder `Total direct Costs` ≠ 0 (behandelt `Record Type='X'` als 0-Kosten).
- Revenue or Costs before Planned Start: Meldet Zeilen mit Periode (`Period/Year`) vor `VBAP-Planned Start-Date` und `Revenue` oder `Total direct Costs` ≠ 0.
- MES Start Date per ID Integrity: Für `DB ID`s mit mehr als einem `VBAP-Planned Start-Date`; gibt je Variante eine repräsentative Zeile aus. -> macht keinen Sinn, löschen
- MES Start Date vs MIKA Start Date: Berechnet MIKA-Start aus Basis-`POB_Start` plus Änderungen; meldet Abweichungen zu `VBAP-Planned Start-Date`/`FARR-START_DATE`. 
-> auf leasing filtern? Source POB Type OPLS und SLLS
- Event-based Est Revenue Date vs MIKA: Für `Source POB Type='Event-based'`; meldet Abweichungen zwischen `MES."Est. Revenue Date"` und berechnetem MIKA-Start.
- Est. Revenue Date Integrity Check: Meldet `DB ID`s mit mehr als einem `MES."Est. Revenue Date"`.
- VBAP-Planned Start-Date vs MIKA Plan Datum check, wenn FARR-START_DATE = Emtpy für Source POB Type = time-based