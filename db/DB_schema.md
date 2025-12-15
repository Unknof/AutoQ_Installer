erDiagram
    Project {
        TEXT Project_ID PK "CHECK length(Project_ID)=4"
        TEXT Region
    }

    Profitcenter {
        TEXT Profitcenter PK
        TEXT BL PK
    }

    Device_Info {
        INTEGER Device_Info_ID PK "AUTOINCREMENT"
        TEXT Name UK
    }

    Device_Info_Profitcenter {
        INTEGER Device_Info_ID PK,FK
        TEXT Profitcenter PK,FK
        TEXT BL PK,FK
    }

    DatenbankID {
        TEXT ID_Full PK
        TEXT Position_ID
        TEXT Position_Version
        TEXT Project_ID FK
        TEXT Origin
        TEXT Position_Type
        TEXT CustomIdentifier
    }

    Device {
        TEXT ID_Full PK,FK
        INTEGER Device_Info_ID PK,FK
        TEXT Location
    }

    POB {
        INTEGER POB_ID PK "AUTOINCREMENT"
        TEXT ID_Full FK UK
        TEXT POB_Start
        INTEGER POB_Laufzeit
        REAL POB_UmsatzPV
        REAL POB_Zins
    }

    Costs {
        INTEGER Cost_ID PK "AUTOINCREMENT"
        TEXT ID_Full FK
        TEXT Cost_Type "CHECK IN ('AEK_TP','AEK_LOK','AEK_CS','KP_EQ','KP_EQRW','KP_EQZINS','KP_CS','FLATRATE')"
        REAL Amount
        TEXT As_Of
    }

    ChangeRequest {
        INTEGER CR_ID PK "AUTOINCREMENT"
        TEXT ID_Full FK
        TEXT AE_Datum
        TEXT Kat1
        TEXT Kat2
        TEXT Aend_Geraet
        TEXT Aend_Standort
        TEXT Profitcenter
        TEXT BL
    }

    ChangePOB {
        INTEGER ChangePOB_ID PK "AUTOINCREMENT"
        INTEGER CR_ID FK
        INTEGER POB_Start
        INTEGER POB_Laufzeit
    }

    ChangeCosts {
        INTEGER ChangeCost_ID PK "AUTOINCREMENT"
        INTEGER CR_ID FK
        TEXT Cost_Type "CHECK IN ('KP_EQ','KP_EQZINS','KP_EQRW','KP_CS','AEK_TP','AEK_LOK','AEK_CS','FLAT_EQ_LZFIN','FLAT_EQ_LZZAHL','FLAT_ZINS','FLATRATE')"
        REAL Amount
    }

    ChangeTexts {
        INTEGER ChangeText_ID PK "AUTOINCREMENT"
        INTEGER CR_ID FK
        TEXT Text_Type "CHECK IN ('TEXT_KUNDE','TEXT_FREIGABE','TEXT','KOMM_INT','KOMM_EXT','NCC_MELD')"
        TEXT Content
    }

    MES {
        TEXT DB_ID FK
        TEXT Device
        TEXT BL
        TEXT Profit_Center
        TEXT Spec
        TEXT Sales_Order
        TEXT Sales_order_item
        TEXT VBAK_Contract_Status
        TEXT FARR_START_DATE
        TEXT VBAP_Planned_Start_Date
        TEXT Source_POB_Type
        TEXT IFRS15_ID
        TEXT Est_Revenue_Date
        TEXT Period_Year
        TEXT Record_Type
        REAL Order_Entry
        REAL Revenue
        REAL Total_direct_Costs
        REAL Order_Backlog
    }

    %% Relationships
    Project ||--o{ DatenbankID : "Project_ID → Project.Project_ID"
    Profitcenter ||--o{ Device_Info_Profitcenter : "Profitcenter, BL"
    Device_Info ||--o{ Device_Info_Profitcenter : "Device_Info_ID"
    DatenbankID ||--o{ Device : "ID_Full"
    Device_Info ||--o{ Device : "Device_Info_ID"
    DatenbankID ||--o| POB : "ID_Full (unique)"
    DatenbankID ||--o{ Costs : "ID_Full"
    DatenbankID ||--o{ ChangeRequest : "ID_Full"
    ChangeRequest ||--o{ ChangePOB : "CR_ID"
    ChangeRequest ||--o{ ChangeCosts : "CR_ID"
    ChangeRequest ||--o{ ChangeTexts : "CR_ID"
    DatenbankID ||--o{ MES : "\"DB ID\" → DatenbankID.ID_Full"