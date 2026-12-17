# Reference Schema ER Diagram (3NF)

```mermaid
erDiagram
    COMPANY ||--o{ OFFICE : "has"
    COMPANY ||--o{ BUS : "operates"
    OFFICE ||--o{ PLAN : "manages"
    CARRIER ||--o{ BUS : "supplies"
    PLAN_TYPE ||--o{ PLAN : "classifies"
    TRANSPORT_TYPE ||--o{ PLAN : "governs"
    PLAN ||--o{ PLAN_ZONE : "uses"
    ZONE ||--o{ PLAN_ZONE : "assigned_as"
    BUS ||--o{ BUS_PLAN : "assigned_to"
    PLAN ||--o{ BUS_PLAN : "schedules"

    COMPANY {
        serial company_id PK
        text company_name UK "NOT NULL"
    }
    OFFICE {
        serial office_id PK
        int company_id FK "NOT NULL"
        text office_number "NOT NULL, UK(company_id, office_number)"
    }
    CARRIER {
        serial carrier_id PK
        text carrier_code UK
        text carrier_name_en UK "NOT NULL"
    }
    BUS {
        bigint b_id PK "CHECK > 0"
        int company_id FK "NOT NULL"
        int carrier_id FK
        text plate "NOT NULL"
        text category "NOT NULL"
        int seats "NOT NULL, CHECK >= 0"
        boolean is_synthetic "NOT NULL"
    }
    PLAN_TYPE {
        serial plan_type_id PK
        text plan_type_name UK "NOT NULL"
    }
    TRANSPORT_TYPE {
        serial transport_type_id PK
        text transport_type_name UK "NOT NULL"
        int default_trips "NOT NULL, CHECK > 0"
    }
    ZONE {
        serial zone_id PK
        text zone_kind "NOT NULL, CHECK(parking|pickup|entrance|dropoff)"
        text zone_name "NOT NULL"
        geometry geom "SRID 4326, NOT NULL"
        geometry geom_utm "SRID 32637, NOT NULL"
        geometry key_point "Point 4326, NOT NULL"
        geometry key_point_utm "Point 32637, NOT NULL"
        text geom_hash "NOT NULL"
    }
    PLAN {
        uuid plan_id PK
        int owner_office_id FK "NOT NULL"
        int plan_type_id FK "NOT NULL"
        int transport_type_id FK "NOT NULL"
        text phase "NOT NULL"
        int number_of_buses "NOT NULL, CHECK >= 0"
        int allocated_haj "NOT NULL, CHECK >= 0"
        time timing_start_at "NOT NULL"
        smallint timing_start_at_hijri "NOT NULL, CHECK 1..30"
        time timing_end_at "NOT NULL"
        smallint timing_end_at_hijri "NOT NULL, CHECK 1..30"
        geometry path_geom "LineString 4326"
        geometry path_geom_utm "LineString 32637"
        geometry internal_path "LineString 4326"
        geometry internal_path_utm "LineString 32637"
        timestamp updated_at
    }
    PLAN_ZONE {
        uuid plan_id PK,FK
        text role PK "CHECK(get_parking|set_parking|pickup|entrance|dropoff)"
        int zone_id FK "NOT NULL"
    }
    BUS_PLAN {
        bigint b_id PK,FK,UK
        uuid plan_id PK,FK
        text bus_key UK "NOT NULL"
        int trips "NOT NULL, CHECK > 0"
    }
```
