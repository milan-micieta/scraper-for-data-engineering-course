-- ============================================================================
-- DÁTOVÝ SKLAD 2: TEATRO ALLA SCALA (schéma dwh) - STAR schéma, PostgreSQL 16
-- Issue #11. Logický návrh: INFORMACNY_BALICEK.md, kap. 3 a 6.
-- ----------------------------------------------------------------------------
-- Zdroj:   staging.lascala + staging.lascala_snapshot_ext (03_load_staging.sql)
-- Typ:     periodická snapshot faktová tabuľka
-- Grain:   1 riadok = 1 predstavenie (event_id) pozorované v 1 behu scrapera
--          (1 riadok zdroja = 1 riadok faktu, UNIQUE (event_id, scraped_at))
-- Konformné dimenzie z martu leteniek (dwh/flights/01_ddl.sql, musia existovať):
--          dim_date (role: predstavenie, zber), dim_time_of_day, dim_location
--          (rola: miesto konania = MIL), dim_lead_time, dim_currency
-- Dimenzia martu: dim_performance (SCD 1 + SCD 2 na starts_at)
-- Mart je v tej istej schéme dwh ako letenky, aby zdieľal fyzicky tie isté
-- dimenzie (drill-across cez dim_date). Pozor: dwh/flights/01_ddl.sql robí
-- DROP SCHEMA dwh CASCADE, po ňom treba tento skript a 02_etl.sql spustiť znova.
-- ============================================================================
SET search_path TO dwh;

DROP TABLE IF EXISTS fact_lascala_snapshot CASCADE;  -- aj pohľady v_ls_* (znova ich vytvorí 10_analyza.sql)
DROP TABLE IF EXISTS dim_performance;

-- ---------------------------------------------------------------------------
-- DIMENZIA MARTU: predstavenie
--   event_id                       SCD 0 (business kľúč)
--   title, category, booking_url   SCD 1 (prepis vo všetkých verziách)
--   starts_at, time_zone           SCD 2 (presun termínu = nová verzia)
--   Hierarchia: kategória -> titul -> predstavenie
-- ---------------------------------------------------------------------------
CREATE TABLE dim_performance
(
    performance_key  SERIAL PRIMARY KEY,
    event_id         VARCHAR(20)  NOT NULL,             -- BK (evtId zo zdroja)
    title            TEXT         NOT NULL,
    category         VARCHAR(100) NOT NULL,
    subscription     VARCHAR(100),                      -- subsDescr z raw_source (abonentný cyklus)
    booking_url      TEXT,
    starts_at        TIMESTAMPTZ  NOT NULL,
    time_zone        VARCHAR(40)  NOT NULL,
    valid_from       TIMESTAMPTZ  NOT NULL,             -- prvý scrape s touto verziou
    valid_to         TIMESTAMPTZ  NOT NULL DEFAULT 'infinity',
    is_current       BOOLEAN      NOT NULL,
    UNIQUE (event_id, valid_from)
);
CREATE INDEX ix_dperf_bk ON dim_performance (event_id, valid_from, valid_to);

-- ---------------------------------------------------------------------------
-- FAKTOVÁ TABUĽKA
-- ---------------------------------------------------------------------------
CREATE TABLE fact_lascala_snapshot
(
    lascala_fact_id         BIGSERIAL PRIMARY KEY,
    -- cudzie kľúče (role)
    performance_key         INTEGER  NOT NULL REFERENCES dim_performance (performance_key),
    perf_date_key           INTEGER  NOT NULL REFERENCES dim_date (date_key),          -- miestny dátum (Rím)
    perf_time_key           SMALLINT NOT NULL REFERENCES dim_time_of_day (time_key),
    scrape_date_key         INTEGER  NOT NULL REFERENCES dim_date (date_key),          -- UTC ako pri letenkách
    scrape_time_key         SMALLINT NOT NULL REFERENCES dim_time_of_day (time_key),
    venue_location_key      SMALLINT NOT NULL REFERENCES dim_location (location_key),  -- konštanta MIL
    currency_key            SMALLINT NOT NULL REFERENCES dim_currency (currency_key),
    lead_time_key           SMALLINT NOT NULL REFERENCES dim_lead_time (lead_time_key),
    -- degenerované dimenzie / lineage
    source_row_id           BIGINT      NOT NULL UNIQUE,                  -- lascala.id
    scraped_at              TIMESTAMPTZ NOT NULL,
    -- miery (ceny neaditívne; NULL v prvých 61 behoch, keď scraper ceny ešte neukladal)
    min_price               NUMERIC(12, 2) CHECK (min_price >= 0),
    max_price               NUMERIC(12, 2) CHECK (max_price >= min_price),
    available_seats         INTEGER NOT NULL CHECK (available_seats >= 0),  -- zdroj, semi-aditívna; historicky evpAvailability (× počet taríf), po oprave scrapera = seats_by_zone
    seats_by_zone           INTEGER NOT NULL CHECK (seats_by_zone >= 0),    -- opravené voľné miesta, semi-aditívna
    zones_open              SMALLINT NOT NULL,                              -- zóny s voľným miestom, semi-aditívna
    is_sold_out             BOOLEAN  NOT NULL,                              -- seats_by_zone = 0
    simulated_sold_tickets  INTEGER  NOT NULL CHECK (simulated_sold_tickets >= 0), -- aditívna (syntetická)
    simulated_sold_price    NUMERIC(12, 2),                                 -- neaditívna (syntetická)
    simulated_revenue_eur   NUMERIC(14, 2),                                 -- aditívna = sold × price
    simulation_capacity     INTEGER                                         -- neaditívna, metadáta
);

CREATE INDEX ix_fls_performance ON fact_lascala_snapshot (performance_key);
CREATE INDEX ix_fls_perf_date   ON fact_lascala_snapshot (perf_date_key);
CREATE INDEX ix_fls_scrape_date ON fact_lascala_snapshot (scrape_date_key);
CREATE INDEX ix_fls_lead_time   ON fact_lascala_snapshot (lead_time_key);
