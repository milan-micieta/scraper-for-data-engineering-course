-- ============================================================================
-- Raw zóna data lake-u -> staging: dáta skupiny 1 (Kafka flights.sales, RabbitMQ theatre.sales.team9).
-- Vstup: datalake/raw/skupina1/flight_sales/dt=*/part-*.jsonl a raw/skupina1/theatre_sales/dt=*/part-*.jsonl
--        (scripts/datalake.py ingest z landing/skupina1/team9_*.jsonl; prefix team9 = názov nášho
--        konzumenta, obsah sú dáta skupiny 1). Do kontajnera ich skopíruje  bash dwh/replay_from_lake.sh.
-- Formát: schema_version 1, plochý JSON bez obálky; mena v správach chýba (kapitola 5.4).
-- Idempotentné: tabuľky sa vytvoria nanovo; raw vrstva sa nemení; každé načítanie sa zapíše do staging.load_log.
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

-- 1. Raw 1:1 ako jsonb (každý riadok JSONL = 1 dokument), aby sa dal staging kedykoľvek prepočítať
DROP TABLE IF EXISTS staging.team1_raw;
CREATE TABLE staging.team1_raw
(
    stream  TEXT  NOT NULL,          -- flights_kafka | theatre_rabbitmq
    doc     JSONB NOT NULL
);
CREATE TEMP TABLE _lines (line TEXT);
-- CSV režim s nepoužívanými znakmi ako oddeľovač/úvodzovky = načítanie celého riadku bez parsovania
COPY _f FROM PROGRAM 'ls -1 /tmp/lake/skupina1/flight_sales/dt=*/part-*.jsonl';
INSERT INTO _files SELECT 'skupina1/flight_sales', replace(f, '/tmp/lake/', 'raw/') FROM _f;
TRUNCATE _f;
COPY _lines FROM PROGRAM 'cat /tmp/lake/skupina1/flight_sales/dt=*/part-*.jsonl' WITH (FORMAT csv, DELIMITER E'\x01', QUOTE E'\x02');
INSERT INTO staging.team1_raw SELECT 'flights_kafka', line::jsonb FROM _lines;
TRUNCATE _lines;
COPY _f FROM PROGRAM 'ls -1 /tmp/lake/skupina1/theatre_sales/dt=*/part-*.jsonl';
INSERT INTO _files SELECT 'skupina1/theatre_sales', replace(f, '/tmp/lake/', 'raw/') FROM _f;
TRUNCATE _f;
COPY _lines FROM PROGRAM 'cat /tmp/lake/skupina1/theatre_sales/dt=*/part-*.jsonl' WITH (FORMAT csv, DELIMITER E'\x01', QUOTE E'\x02');
INSERT INTO staging.team1_raw SELECT 'theatre_rabbitmq', line::jsonb FROM _lines;

-- 2. Typované staging tabuľky (deduplikácia podľa event_id)
DROP TABLE IF EXISTS staging.team1_flight_sale;
CREATE TABLE staging.team1_flight_sale AS
SELECT DISTINCT ON (doc ->> 'event_id')
       (doc ->> 'event_id')::uuid                  AS event_id,
       (doc ->> 'schema_version')::int             AS schema_version,
       (doc ->> 'sold_at')::timestamptz            AS sold_at,
       doc ->> 'flight_id'                         AS flight_id,
       doc ->> 'airline'                           AS carrier,
       doc ->> 'airline_name'                      AS carrier_name,
       doc ->> 'origin_airport'                    AS origin,
       doc ->> 'destination_airport'               AS destination,
       (doc ->> 'departure_at')::timestamptz       AS departure_at,
       (doc ->> 'arrival_at')::timestamptz         AS arrival_at,
       (doc ->> 'price')::numeric                  AS price          -- mena neuvedená
FROM staging.team1_raw
WHERE stream = 'flights_kafka'
ORDER BY doc ->> 'event_id', (doc ->> 'sold_at');
ALTER TABLE staging.team1_flight_sale ADD PRIMARY KEY (event_id);

DROP TABLE IF EXISTS staging.team1_theatre_sale;
CREATE TABLE staging.team1_theatre_sale AS
SELECT DISTINCT ON (doc ->> 'event_id')
       (doc ->> 'event_id')::uuid                  AS event_id,
       (doc ->> 'schema_version')::int             AS schema_version,
       (doc ->> 'sold_at')::timestamptz            AS sold_at,
       doc ->> 'performance_id'                    AS performance_id,
       doc ->> 'performance'                       AS title,
       (doc ->> 'show_start')::timestamptz         AS show_start,
       (doc ->> 'price')::numeric                  AS price          -- mena neuvedená; NULL/0 = bezplatné podujatie
FROM staging.team1_raw
WHERE stream = 'theatre_rabbitmq'
ORDER BY doc ->> 'event_id', (doc ->> 'sold_at');
ALTER TABLE staging.team1_theatre_sale ADD PRIMARY KEY (event_id);

INSERT INTO staging.load_log (loader, dataset, raw_path, files, part_files, rows_loaded, rows_staged)
SELECT 'dwh/team1/01_load_staging.sql', 'skupina1/flight_sales', 'datalake/raw/skupina1/flight_sales', count(*), array_agg(f ORDER BY f),
       (SELECT count(*) FROM staging.team1_raw WHERE stream = 'flights_kafka'), (SELECT count(*) FROM staging.team1_flight_sale)
FROM _files WHERE dataset = 'skupina1/flight_sales';
INSERT INTO staging.load_log (loader, dataset, raw_path, files, part_files, rows_loaded, rows_staged)
SELECT 'dwh/team1/01_load_staging.sql', 'skupina1/theatre_sales', 'datalake/raw/skupina1/theatre_sales', count(*), array_agg(f ORDER BY f),
       (SELECT count(*) FROM staging.team1_raw WHERE stream = 'theatre_rabbitmq'), (SELECT count(*) FROM staging.team1_theatre_sale)
FROM _files WHERE dataset = 'skupina1/theatre_sales';

SELECT 'raw' AS vrstva, stream, count(*) FROM staging.team1_raw GROUP BY stream
UNION ALL SELECT 'staging', 'team1_flight_sale', count(*) FROM staging.team1_flight_sale
UNION ALL SELECT 'staging', 'team1_theatre_sale', count(*) FROM staging.team1_theatre_sale;
