-- ============================================================================
-- Staging La Scala z raw zóny data lake-u (issue #11).
-- Vstup: datalake/raw/lascala/snapshots/dt=*/part-*.csv – záznamy CSV exportu produkčnej tabuľky lascala
--   (landing/lascala/lascala.csv, NULL = literál NULL) rozdelené podľa UTC dňa scraped_at, bajtovo zhodné
--   s exportom, každý part-súbor má hlavičku. Export je na konci useknutý: neúplný posledný záznam
--   (id 134 883) ingest presunul do quarantine/lascala/snapshots/, netreba ho už ručne odrezávať.
--   Do kontajnera: bash dwh/replay_from_lake.sh --lascala  (docker cp do /tmp/lake/ + tento skript;
--   \copy ... FROM PROGRAM beží na strane psql, tu teda v kontajneri).
-- V produkcii sa staging.lascala plní kópiou tabuľky public.lascala.
-- Poradie: dwh/flights (konformné dimenzie) -> 03 -> 01 -> 02 -> 10.
-- Idempotentné: tabuľky sa vytvoria nanovo; raw vrstva sa nemení; načítanie sa zapíše do staging.load_log.
-- ============================================================================
CREATE SCHEMA IF NOT EXISTS staging;

-- Audit načítania (lineage raw -> staging): append-only, loader ho nemaže
CREATE TABLE IF NOT EXISTS staging.load_log
(
    load_id     BIGSERIAL PRIMARY KEY,
    loaded_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    loader      TEXT        NOT NULL,          -- skript, ktorý načítal
    dataset     TEXT        NOT NULL,          -- dataset katalógu data lake-u
    raw_path    TEXT        NOT NULL,
    files       INT         NOT NULL,          -- počet part-súborov raw zóny
    part_files  TEXT[]      NOT NULL,          -- ich cesty (run_id ingestu je v názve súboru)
    rows_loaded BIGINT      NOT NULL,          -- riadkov načítaných z raw
    rows_staged BIGINT                         -- riadkov v typovanej staging tabuľke po deduplikácii
);
CREATE TEMP TABLE _f (f TEXT);
CREATE TEMP TABLE _files (dataset TEXT, f TEXT);

-- 1. Kópia zdroja 1:1 (typy ako v entite LaScala), raw_source ostáva ako text
DROP TABLE IF EXISTS staging.lascala CASCADE;
CREATE TABLE staging.lascala
(
    id                     BIGINT PRIMARY KEY,
    available_seats        INTEGER,
    booking_url            TEXT,
    category               VARCHAR(100),
    currency               CHAR(3),
    event_id               VARCHAR(20) NOT NULL,
    max_price              NUMERIC(12, 2),
    min_price              NUMERIC(12, 2),
    raw_source             TEXT,
    scraped_at             TIMESTAMPTZ NOT NULL,
    simulated_sold_price   NUMERIC(12, 2),
    simulated_sold_tickets INTEGER,
    simulation_capacity    INTEGER,
    simulation_method      VARCHAR(60),
    simulation_seed        VARCHAR(20),
    sold_tickets           INTEGER,
    sold_tickets_status    VARCHAR(20),
    source_url             TEXT,
    starts_at              TIMESTAMPTZ NOT NULL,
    time_zone              VARCHAR(40),
    title                  TEXT NOT NULL,
    UNIQUE (event_id, scraped_at)                      -- grain zdroja
);

COPY _f FROM PROGRAM 'ls -1 /tmp/lake/lascala/snapshots/dt=*/part-*.csv';
INSERT INTO _files SELECT 'lascala/snapshots', replace(f, '/tmp/lake/', 'raw/') FROM _f;
TRUNCATE _f;
-- tail -n +2 vynechá hlavičku každého part-súboru (hlavička je jeden fyzický riadok)
\copy staging.lascala FROM PROGRAM 'tail -q -n +2 /tmp/lake/lascala/snapshots/dt=*/part-*.csv' WITH (FORMAT csv, NULL 'NULL')

-- 2. Rozbalenie raw_source: zóny z XML evpTicketPrices (grain snapshot × zóna).
--    Dôvod: available_seats (= evpAvailability) počíta každé miesto raz za každú
--    tarifu zóny (INTERO, RIDOTTO ...), teda ~2× nadhodnocuje. Skutočné voľné
--    miesta sú súčet atribútu avail cez zóny.
DROP TABLE IF EXISTS staging.lascala_zone;
CREATE TABLE staging.lascala_zone AS
SELECT s.id                                                    AS source_row_id,
       (xpath('/zone/@id', z))[1]::text::int                         AS zone_id,
       (xpath('/zone/@description', z))[1]::text                     AS zone_name,
       (xpath('/zone/@avail', z))[1]::text::int                      AS zone_avail,
       cardinality(xpath('/zone/price', z))                          AS tariffs,
       (SELECT min(p::text::int) / 100.0 FROM unnest(xpath('/zone/price/@price', z)) p) AS min_price,
       (SELECT max(p::text::int) / 100.0 FROM unnest(xpath('/zone/price/@price', z)) p) AS max_price
FROM staging.lascala s
CROSS JOIN LATERAL unnest(xpath('/p/zone',
        xmlparse(CONTENT '<p>' || coalesce((s.raw_source::jsonb) ->> 'evpTicketPrices', '') || '</p>'))) AS z;
CREATE INDEX ON staging.lascala_zone (source_row_id);

-- 3. Agregát za snapshot (vstup pre fakt) + atribúty feedu, ktoré entita neukladá
DROP TABLE IF EXISTS staging.lascala_snapshot_ext;
CREATE TABLE staging.lascala_snapshot_ext AS
SELECT s.id                                              AS source_row_id,
       coalesce(sum(z.zone_avail), 0)::int               AS seats_by_zone,
       coalesce(sum(z.zone_avail * z.tariffs), 0)::int   AS seats_x_tariffs,   -- kontrola = evpAvailability
       count(z.zone_id)::smallint                        AS zones,
       count(z.zone_id) FILTER (WHERE z.zone_avail > 0)::smallint AS zones_open,
       ((s.raw_source::jsonb) ->> 'isSalesStartDay') = '1' AS is_sales_start_day,
       ((s.raw_source::jsonb) ->> 'lastMinute') = '1'      AS is_last_minute
FROM staging.lascala s
LEFT JOIN staging.lascala_zone z ON z.source_row_id = s.id
GROUP BY s.id;
ALTER TABLE staging.lascala_snapshot_ext ADD PRIMARY KEY (source_row_id);

ANALYZE staging.lascala;
ANALYZE staging.lascala_zone;
ANALYZE staging.lascala_snapshot_ext;

INSERT INTO staging.load_log (loader, dataset, raw_path, files, part_files, rows_loaded, rows_staged)
SELECT 'dwh/lascala/03_load_staging.sql', 'lascala/snapshots', 'datalake/raw/lascala/snapshots', count(*), array_agg(f ORDER BY f),
       (SELECT count(*) FROM staging.lascala), (SELECT count(*) FROM staging.lascala)
FROM _files WHERE dataset = 'lascala/snapshots';

SELECT (SELECT count(*) FROM staging.lascala)                                   AS riadkov,
       (SELECT count(*) FROM staging.lascala_zone)                              AS zon,
       (SELECT count(*) FROM staging.lascala_snapshot_ext e JOIN staging.lascala s ON s.id = e.source_row_id
         WHERE e.seats_x_tariffs <> s.available_seats)                          AS evp_nesedi;
