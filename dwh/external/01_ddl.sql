-- ============================================================================
-- DÁTOVÝ SKLAD 3: PREDAJE INÝCH TÍMOV (schéma dwh) - STAR schéma, PostgreSQL 16
-- ----------------------------------------------------------------------------
-- Zdroj:   staging.team1_* (dwh/team1/01_load_staging.sql),
--          staging.team2_* (dwh/team2/01_load_staging.sql),
--          staging.team6_* (dwh/team6/01_load_staging.sql)
-- Typ:     transakčné faktové tabuľky
-- Grain:   fact_external_flight_sale  = 1 predaj letenky (udalosť ticket.sold / správa
--                                       flights.sales) od iného tímu, 1 event_id = 1 riadok
--          fact_external_theatre_sale = 1 predaj vstupeniek (theatre_ticket.sold /
--                                       theatre.sales) od iného tímu, 1 event_id = 1 riadok
-- Konformné dimenzie z martu leteniek (dwh/flights/01_ddl.sql, musia existovať):
--          dim_date (role: predaj, odlet / predstavenie), dim_time_of_day,
--          dim_location (role: odkiaľ, kam; doplnia sa letiská), dim_lead_time, dim_currency
-- Dimenzie martu: dim_team, dim_airline, dim_ext_performance
-- Spustenie po letenkách a La Scale (bez DROP SCHEMA, ostatné marty ostávajú):
--   dwh/team6, team1, team2/01_load_staging.sql -> 01_ddl.sql -> 02_etl.sql -> 10_analyza.sql
-- Pozor: dwh/flights/01_ddl.sql robí DROP SCHEMA dwh CASCADE, po ňom treba tento mart znova vytvoriť.
-- ============================================================================
SET search_path TO dwh;

-- CASCADE zmaže aj pohľady v_ext_* (10_analyza.sql ich vytvorí znova)
DROP TABLE IF EXISTS fact_external_flight_sale CASCADE;
DROP TABLE IF EXISTS fact_external_theatre_sale CASCADE;
DROP TABLE IF EXISTS dim_ext_performance;
DROP TABLE IF EXISTS dim_airline;
DROP TABLE IF EXISTS dim_team;

-- ---------------------------------------------------------------------------
-- DIMENZIE MARTU
-- ---------------------------------------------------------------------------

-- Tím (skupina), od ktorého dáta pochádzajú. SCD 1. Obsahuje aj náš tím 9,
-- aby bola dimenzia úplná pre ďalšie zdroje.
CREATE TABLE dim_team
(
    team_key         SMALLINT PRIMARY KEY,               -- = číslo skupiny
    team_code        VARCHAR(20)  NOT NULL UNIQUE,       -- BK: skupina1 | skupina2 | skupina6 | skupina9
    team_name        VARCHAR(60)  NOT NULL,
    flights_channel  VARCHAR(60),                        -- spôsob prenosu leteniek
    theatre_channel  VARCHAR(60),                        -- spôsob prenosu vstupeniek
    is_own           BOOLEAN      NOT NULL,
    has_data         BOOLEAN      NOT NULL               -- prijali sme od tímu dáta
);

-- Letecká spoločnosť (IATA kód). SCD 1.
CREATE TABLE dim_airline
(
    airline_key   SMALLSERIAL PRIMARY KEY,
    airline_code  VARCHAR(3)  NOT NULL UNIQUE,           -- BK: FR, U2, W6 ...
    airline_name  VARCHAR(60) NOT NULL
);

-- Predstavenie iného tímu. Hierarchia: miesto konania -> titul -> predstavenie. SCD 1
-- (popis z posledného predaja). BK = (tím, id predstavenia u tímu).
CREATE TABLE dim_ext_performance
(
    performance_key  SERIAL PRIMARY KEY,
    team_key         SMALLINT     NOT NULL REFERENCES dim_team (team_key),
    performance_bk   VARCHAR(60)  NOT NULL,              -- g1 performance_id, g2 perf_id, g6 external_id
    title            TEXT         NOT NULL,
    venue            VARCHAR(100) NOT NULL,              -- skupina 1 neuvádza -> 'neuvedené'
    starts_at        TIMESTAMP,                          -- začiatok (g2, g6 miestny čas, g1 UTC)
    UNIQUE (team_key, performance_bk)
);

-- ---------------------------------------------------------------------------
-- FAKTOVÉ TABUĽKY
-- ---------------------------------------------------------------------------
CREATE TABLE fact_external_flight_sale
(
    ext_flight_sale_id       BIGSERIAL PRIMARY KEY,
    -- cudzie kľúče (role)
    team_key                 SMALLINT NOT NULL REFERENCES dim_team (team_key),
    sale_date_key            INTEGER  NOT NULL REFERENCES dim_date (date_key),          -- UTC
    sale_time_key            SMALLINT NOT NULL REFERENCES dim_time_of_day (time_key),
    departure_date_key       INTEGER  NOT NULL REFERENCES dim_date (date_key),
    departure_time_key       SMALLINT NOT NULL REFERENCES dim_time_of_day (time_key),
    origin_location_key      SMALLINT NOT NULL REFERENCES dim_location (location_key),
    destination_location_key SMALLINT NOT NULL REFERENCES dim_location (location_key),
    airline_key              SMALLINT NOT NULL REFERENCES dim_airline (airline_key),
    currency_key             SMALLINT NOT NULL REFERENCES dim_currency (currency_key),  -- XXX = neuvedená
    lead_time_key            SMALLINT NOT NULL REFERENCES dim_lead_time (lead_time_key),
    -- degenerované dimenzie / lineage
    event_id                 UUID        NOT NULL,           -- g2: md5('skupina2/' || 'flight-<n>')::uuid
    booking_ref              VARCHAR(40),                    -- g6 booking_id, g1 flight_id, g2 'bundle-<bundle_id>'
    sales_channel            VARCHAR(30),                    -- g6 flight_source, g2 source (eSky.sk, Austrian.com, Aviasales)
    fare_type                VARCHAR(20),                    -- g6
    sold_at                  TIMESTAMPTZ NOT NULL,
    -- miery
    pax                      SMALLINT       NOT NULL CHECK (pax > 0),     -- aditívna; g1, g2 = 1 (1 správa = 1 letenka)
    price_per_pax            NUMERIC(12, 2) NOT NULL CHECK (price_per_pax >= 0),  -- pôvodná mena, neaditívna
    total_price              NUMERIC(14, 2) NOT NULL CHECK (total_price >= 0),    -- pôvodná mena, aditívna v rámci meny
    eur_rate                 NUMERIC(12, 4),                 -- jednotiek meny za 1 EUR; NULL = nevieme prepočítať
    price_per_pax_eur        NUMERIC(12, 2),                 -- neaditívna; NULL pri neznámej mene
    total_price_eur          NUMERIC(14, 2),                 -- aditívna; NULL pri neznámej mene
    UNIQUE (team_key, event_id)
);
CREATE INDEX ix_fefs_sale_date      ON fact_external_flight_sale (sale_date_key);
CREATE INDEX ix_fefs_departure_date ON fact_external_flight_sale (departure_date_key);
CREATE INDEX ix_fefs_origin         ON fact_external_flight_sale (origin_location_key);
CREATE INDEX ix_fefs_destination    ON fact_external_flight_sale (destination_location_key);
CREATE INDEX ix_fefs_airline        ON fact_external_flight_sale (airline_key);
CREATE INDEX ix_fefs_team           ON fact_external_flight_sale (team_key);

CREATE TABLE fact_external_theatre_sale
(
    ext_theatre_sale_id      BIGSERIAL PRIMARY KEY,
    team_key                 SMALLINT NOT NULL REFERENCES dim_team (team_key),
    sale_date_key            INTEGER  NOT NULL REFERENCES dim_date (date_key),          -- UTC
    sale_time_key            SMALLINT NOT NULL REFERENCES dim_time_of_day (time_key),
    perf_date_key            INTEGER  NOT NULL REFERENCES dim_date (date_key),
    performance_key          INTEGER  NOT NULL REFERENCES dim_ext_performance (performance_key),
    currency_key             SMALLINT NOT NULL REFERENCES dim_currency (currency_key),
    lead_time_key            SMALLINT NOT NULL REFERENCES dim_lead_time (lead_time_key),
    -- degenerované dimenzie / lineage
    event_id                 UUID        NOT NULL,
    order_ref                VARCHAR(40),                    -- g6 order_id, g2 'bundle-<bundle_id>' (= booking_ref letenky)
    section                  VARCHAR(40),                    -- g6 Stalls ... Balcony, g2 'kategória <1-8>'
    sold_at                  TIMESTAMPTZ NOT NULL,
    -- miery
    tickets                  SMALLINT       NOT NULL CHECK (tickets > 0),  -- aditívna; g1 = 1 (predpoklad), g2 = 1 miesto
    price_per_ticket         NUMERIC(12, 2) CHECK (price_per_ticket >= 0), -- pôvodná mena; NULL = g1 bez ceny
    total_price              NUMERIC(14, 2) CHECK (total_price >= 0),
    eur_rate                 NUMERIC(12, 4),                 -- NULL: GBP ani neuvedená mena nemá kurz v staging.ecb_rate
    total_price_eur          NUMERIC(14, 2),
    UNIQUE (team_key, event_id)
);
CREATE INDEX ix_fets_sale_date   ON fact_external_theatre_sale (sale_date_key);
CREATE INDEX ix_fets_perf_date   ON fact_external_theatre_sale (perf_date_key);
CREATE INDEX ix_fets_performance ON fact_external_theatre_sale (performance_key);
