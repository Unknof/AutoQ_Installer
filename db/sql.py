# Centralized SQL strings used by importers.

INSERT_PROJECT = "INSERT OR IGNORE INTO Project (Project_ID) VALUES (?)"

INSERT_PROFITCENTER = "INSERT OR IGNORE INTO Profitcenter (Profitcenter, BL) VALUES (?, ?)"

SELECT_DEVICE_INFO_ID = "SELECT Device_Info_ID FROM Device_Info WHERE Name=?"
INSERT_DEVICE_INFO = "INSERT INTO Device_Info (Name) VALUES (?)"

INSERT_DBNK_ID = (
    """
    INSERT OR IGNORE INTO DatenbankID
        (ID_Full, Position_ID, Position_Version, Project_ID, Origin, Position_Type, CustomIdentifier)
    VALUES (?, ?, ?, ?, ?, ?, ?)
    """
)

INSERT_DEVICE = "INSERT OR IGNORE INTO Device (ID_Full, Device_Info_ID, Location) VALUES (?, ?, ?)"

INSERT_DEVICE_INFO_PROFITCENTER = (
    "INSERT OR IGNORE INTO Device_Info_Profitcenter (Device_Info_ID, Profitcenter, BL) VALUES (?, ?, ?)"
)

UPSERT_POB = (
    """
    INSERT INTO POB (ID_Full, POB_Start, POB_Laufzeit, POB_UmsatzPV, POB_Zins)
    VALUES (?, ?, ?, ?, ?)
    ON CONFLICT(ID_Full) DO UPDATE SET
        POB_Start=excluded.POB_Start,
        POB_Laufzeit=excluded.POB_Laufzeit,
        POB_UmsatzPV=excluded.POB_UmsatzPV,
        POB_Zins=excluded.POB_Zins
    """
)

INSERT_COST = "INSERT INTO Costs (ID_Full, Cost_Type, Amount) VALUES (?, ?, ?)"

SELECT_DBNK_EXISTS = "SELECT 1 FROM DatenbankID WHERE ID_Full=?"

INSERT_CHANGEREQUEST = (
    """
    INSERT INTO ChangeRequest (ID_Full, AE_Datum, Kat1, Kat2, Aend_Geraet, Aend_Standort, Profitcenter, BL)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """
)

INSERT_CHANGEPOB = "INSERT INTO ChangePOB (CR_ID, POB_Start, POB_Laufzeit) VALUES (?, ?, ?)"

INSERT_CHANGECOSTS = "INSERT INTO ChangeCosts (CR_ID, Cost_Type, Amount) VALUES (?, ?, ?)"

INSERT_CHANGETEXTS = "INSERT INTO ChangeTexts (CR_ID, Text_Type, Content) VALUES (?, ?, ?)"