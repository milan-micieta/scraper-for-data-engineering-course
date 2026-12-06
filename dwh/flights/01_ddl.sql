-- ============================================================================
-- DÁTOVÝ SKLAD 1: LETENKY (schéma dwh) - STAR schéma, PostgreSQL 16
-- Issue #10. Logický návrh: INFORMACNY_BALICEK.md, kap. 6.
-- ----------------------------------------------------------------------------
-- Zdroj:   staging.flight_prices (kópia operačnej tabuľky flight_prices)
-- Typ:     periodická snapshot faktová tabuľka
-- Grain:   1 riadok = najlacnejšia priama ponuka (zdroj × miesto odletu × deň odletu)
--          pozorovaná v 1 behu scrapera  (1 riadok zdroja = 1 riadok faktu)
-- Konformné dimenzie (zdieľané s La Scala martom): dim_date, dim_time_of_day,
--          dim_location, dim_lead_time, dim_currency
-- Dimenzia martu: dim_source
-- ============================================================================

DROP SCHEMA IF EXISTS dwh CASCADE;
CREATE SCHEMA dwh;
SET search_path TO dwh;

-- ---------------------------------------------------------------------------
-- 1. KONFORMNÉ DIMENZIE
-- ---------------------------------------------------------------------------

-- Dátum (role: deň odletu, deň zberu). SK = YYYYMMDD (čitateľný, stabilný).
CREATE TABLE dim_date
(
    date_key        INTEGER PRIMARY KEY,           -- 20261207
    full_date       DATE        NOT NULL UNIQUE,
    year            SMALLINT    NOT NULL,
    quarter         SMALLINT    NOT NULL,
    month           SMALLINT    NOT NULL,
    month_name      VARCHAR(10) NOT NULL,
    iso_week        SMALLINT    NOT NULL,
    day             SMALLINT    NOT NULL,
    day_of_week     SMALLINT    NOT NULL,           -- 1 = pondelok ... 7 = nedeľa (ISO)
    day_name        VARCHAR(10) NOT NULL,
    is_weekend      BOOLEAN     NOT NULL,
    holiday_flag    BOOLEAN     NOT NULL,           -- štátny sviatok v Taliansku (cieľ ciest)
    holiday_name    VARCHAR(60)
);

-- Čas dňa s presnosťou na minútu (role: čas odletu, čas zberu). SK = HHMM.
CREATE TABLE dim_time_of_day
(
    time_key     SMALLINT PRIMARY KEY,              -- 0620
    hour         SMALLINT    NOT NULL,
    minute       SMALLINT    NOT NULL,
    day_part     VARCHAR(10) NOT NULL               -- noc / ráno / deň / večer
);

-- Lokalita (role: odlet z, prílet do; v La Scala marte miesto konania).
-- Hierarchia krajina -> mesto -> letisko. SCD typ 0.
CREATE TABLE dim_location
(
    location_key  SMALLSERIAL PRIMARY KEY,
    airport_code  CHAR(3)      NOT NULL UNIQUE,     -- IATA kód letiska / mesta (MIL = všetky letiská Milána)
    airport_name  VARCHAR(100) NOT NULL,
    city          VARCHAR(60)  NOT NULL,
    country_code  CHAR(2)      NOT NULL,
    country       VARCHAR(60)  NOT NULL
);

-- Predstih nákupu (dni od zberu do odletu / predstavenia). SCD typ 0.
CREATE TABLE dim_lead_time
(
    lead_time_key SMALLINT PRIMARY KEY,             -- = lead_days
    lead_days     SMALLINT    NOT NULL UNIQUE,
    lead_weeks    SMALLINT    NOT NULL,
    lead_bucket   VARCHAR(10) NOT NULL,             -- <7 d | 7-14 d | 14-30 d | 30-60 d | >60 d
    bucket_order  SMALLINT    NOT NULL
);

-- Mena (ISO 4217). SCD typ 0.
CREATE TABLE dim_currency
(
    currency_key  SMALLSERIAL PRIMARY KEY,
    currency_code CHAR(3)     NOT NULL UNIQUE,
    currency_name VARCHAR(50) NOT NULL
);

-- ---------------------------------------------------------------------------
-- 2. DIMENZIA MARTU
-- ---------------------------------------------------------------------------

-- Zdroj dát. SCD typ 1 (prepis názvu).
CREATE TABLE dim_source
(
    source_key   SMALLSERIAL PRIMARY KEY,
    source_code  VARCHAR(20) NOT NULL UNIQUE,       -- BK: kiwi | ryanair
    source_name  VARCHAR(50) NOT NULL,
    source_type  VARCHAR(20) NOT NULL                -- agregátor | aerolínia
);

-- ---------------------------------------------------------------------------
-- 3. FAKTOVÁ TABUĽKA
-- ---------------------------------------------------------------------------
CREATE TABLE fact_flight_snapshot
(
    flight_fact_id           BIGSERIAL PRIMARY KEY,
    -- cudzie kľúče (role)
    departure_date_key       INTEGER  NOT NULL REFERENCES dim_date (date_key),
    departure_time_key       SMALLINT NOT NULL REFERENCES dim_time_of_day (time_key),
    scrape_date_key          INTEGER  NOT NULL REFERENCES dim_date (date_key),
    scrape_time_key          SMALLINT NOT NULL REFERENCES dim_time_of_day (time_key),
    origin_location_key      SMALLINT NOT NULL REFERENCES dim_location (location_key),
    destination_location_key SMALLINT NOT NULL REFERENCES dim_location (location_key),
    source_key               SMALLINT NOT NULL REFERENCES dim_source (source_key),
    currency_key             SMALLINT NOT NULL REFERENCES dim_currency (currency_key),
    lead_time_key            SMALLINT NOT NULL REFERENCES dim_lead_time (lead_time_key),
    -- degenerované dimenzie / lineage
    source_row_id            BIGINT      NOT NULL UNIQUE,   -- flight_prices.id
    scraped_at               TIMESTAMPTZ NOT NULL,          -- presný čas behu (UTC)
    -- miery
    price                    NUMERIC(12, 2) NOT NULL CHECK (price >= 0),  -- v mene zdroja, neaditívna
    eur_rate                 NUMERIC(12, 4) NOT NULL,                     -- jednotiek meny za 1 EUR (ECB), EUR = 1
    price_eur                NUMERIC(12, 2) NOT NULL CHECK (price_eur >= 0), -- neaditívna (AVG/MIN/MAX)
    simulated_sold_tickets   INTEGER CHECK (simulated_sold_tickets >= 0),    -- aditívna; NULL pred nasadením generátora
    simulated_revenue_eur    NUMERIC(14, 2),                                 -- aditívna = sold × price_eur
    simulation_capacity      INTEGER                                         -- neaditívna, iba informatívna
);

-- Indexy na cudzích kľúčoch (star join) + typické filtre
CREATE INDEX ix_ffs_departure_date ON fact_flight_snapshot (departure_date_key);
CREATE INDEX ix_ffs_scrape_date    ON fact_flight_snapshot (scrape_date_key);
CREATE INDEX ix_ffs_origin         ON fact_flight_snapshot (origin_location_key);
CREATE INDEX ix_ffs_destination    ON fact_flight_snapshot (destination_location_key);
CREATE INDEX ix_ffs_source         ON fact_flight_snapshot (source_key);
CREATE INDEX ix_ffs_lead_time      ON fact_flight_snapshot (lead_time_key);
