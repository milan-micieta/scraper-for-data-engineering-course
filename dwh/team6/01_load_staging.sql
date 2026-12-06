-- ============================================================================
-- Raw zóna data lake-u -> staging: dáta skupiny 6 (issue #9).
-- Vstup: datalake/raw/skupina6/flight_sales/dt=*/part-*.jsonl a raw/skupina6/theatre_events/dt=*/part-*.jsonl
--        (nemenné part-súbory, vytvára ich scripts/datalake.py ingest z landing zóny; riadky sú bajtovo
--        zhodné s tým, čo zapísal prijímač). Súbory musia byť dostupné serveru Postgres v /tmp/lake/,
--        celé to robí  bash dwh/replay_from_lake.sh  (docker cp + tento skript).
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
DROP TABLE IF EXISTS staging.team6_raw;
CREATE TABLE staging.team6_raw
(
    stream  TEXT  NOT NULL,          -- flights_rest | theatre_sse
    doc     JSONB NOT NULL
);
CREATE TEMP TABLE _lines (line TEXT);
-- CSV režim s nepoužívanými znakmi ako oddeľovač/úvodzovky = načítanie celého riadku bez parsovania
COPY _f FROM PROGRAM 'ls -1 /tmp/lake/skupina6/flight_sales/dt=*/part-*.jsonl';
INSERT INTO _files SELECT 'skupina6/flight_sales', replace(f, '/tmp/lake/', 'raw/') FROM _f;
TRUNCATE _f;
COPY _lines FROM PROGRAM 'cat /tmp/lake/skupina6/flight_sales/dt=*/part-*.jsonl' WITH (FORMAT csv, DELIMITER E'\x01', QUOTE E'\x02');
INSERT INTO staging.team6_raw SELECT 'flights_rest', line::jsonb FROM _lines;
TRUNCATE _lines;
COPY _f FROM PROGRAM 'ls -1 /tmp/lake/skupina6/theatre_events/dt=*/part-*.jsonl';
INSERT INTO _files SELECT 'skupina6/theatre_events', replace(f, '/tmp/lake/', 'raw/') FROM _f;
TRUNCATE _f;
COPY _lines FROM PROGRAM 'cat /tmp/lake/skupina6/theatre_events/dt=*/part-*.jsonl' WITH (FORMAT csv, DELIMITER E'\x01', QUOTE E'\x02');
INSERT INTO staging.team6_raw SELECT 'theatre_sse', line::jsonb FROM _lines;

-- 2. Typované staging tabuľky (deduplikácia podľa event_id)
DROP TABLE IF EXISTS staging.team6_flight_sale;
CREATE TABLE staging.team6_flight_sale AS
SELECT DISTINCT ON (doc ->> 'event_id')
       (doc ->> 'event_id')::uuid                          AS event_id,
       (doc ->> 'pub_seq')::bigint                         AS pub_seq,
       (doc ->> 'occurred_at')::timestamptz                AS occurred_at,
       doc -> 'payload' ->> 'booking_id'                   AS booking_id,
       doc -> 'payload' ->> 'flight_key'                   AS flight_key,
       doc -> 'payload' ->> 'flight_source'                AS flight_source,
       doc -> 'payload' ->> 'carrier'                      AS carrier,
       doc -> 'payload' ->> 'origin'                       AS origin,
       doc -> 'payload' ->> 'destination'                  AS destination,
       (doc -> 'payload' ->> 'departure_date')::date       AS departure_date,
       (doc -> 'payload' ->> 'departure_time')::time       AS departure_time,
       (doc -> 'payload' ->> 'pax')::int                   AS pax,
       doc -> 'payload' ->> 'fare_type'                    AS fare_type,
       (doc -> 'payload' ->> 'fare_per_pax')::numeric      AS fare_per_pax,
       (doc -> 'payload' ->> 'total')::numeric             AS total,
       doc -> 'payload' ->> 'currency'                     AS currency,
       (doc -> 'payload' ->> 'observed_price')::numeric    AS observed_price,
       (doc -> 'payload' ->> 'seats_total')::int           AS seats_total,
       (doc -> 'payload' ->> 'seats_sold_after')::int      AS seats_sold_after,
       doc -> 'payload' ->> 'trigger'                      AS sale_trigger
FROM staging.team6_raw
WHERE stream = 'flights_rest'
ORDER BY doc ->> 'event_id';
ALTER TABLE staging.team6_flight_sale ADD PRIMARY KEY (event_id);

DROP TABLE IF EXISTS staging.team6_theatre_event;
CREATE TABLE staging.team6_theatre_event AS
SELECT DISTINCT ON (doc ->> 'event_id')
       (doc ->> 'event_id')::uuid                          AS event_id,
       (doc ->> 'stream_seq')::bigint                      AS stream_seq,
       doc ->> 'event_type'                                AS event_type,
       doc ->> 'data_origin'                               AS data_origin,
       doc ->> 'entity_key'                                AS performance_key,
       (doc ->> 'occurred_at')::timestamptz                AS occurred_at,
       doc -> 'payload' ->> 'venue'                        AS venue,
       doc -> 'payload' ->> 'title'                        AS title,
       (doc -> 'payload' ->> 'local_date')::date           AS perf_date,
       (doc -> 'payload' ->> 'tickets')::int               AS tickets,
       (doc -> 'payload' ->> 'price_per_ticket')::numeric  AS price_per_ticket,
       (doc -> 'payload' ->> 'total')::numeric             AS total,
       doc -> 'payload' ->> 'currency'                     AS currency,
       doc -> 'payload' ->> 'section'                      AS section
FROM staging.team6_raw
WHERE stream = 'theatre_sse'
ORDER BY doc ->> 'event_id';
ALTER TABLE staging.team6_theatre_event ADD PRIMARY KEY (event_id);

INSERT INTO staging.load_log (loader, dataset, raw_path, files, part_files, rows_loaded, rows_staged)
SELECT 'dwh/team6/01_load_staging.sql', 'skupina6/flight_sales', 'datalake/raw/skupina6/flight_sales', count(*), array_agg(f ORDER BY f),
       (SELECT count(*) FROM staging.team6_raw WHERE stream = 'flights_rest'), (SELECT count(*) FROM staging.team6_flight_sale)
FROM _files WHERE dataset = 'skupina6/flight_sales';
INSERT INTO staging.load_log (loader, dataset, raw_path, files, part_files, rows_loaded, rows_staged)
SELECT 'dwh/team6/01_load_staging.sql', 'skupina6/theatre_events', 'datalake/raw/skupina6/theatre_events', count(*), array_agg(f ORDER BY f),
       (SELECT count(*) FROM staging.team6_raw WHERE stream = 'theatre_sse'), (SELECT count(*) FROM staging.team6_theatre_event)
FROM _files WHERE dataset = 'skupina6/theatre_events';

SELECT 'raw' AS vrstva, stream, count(*) FROM staging.team6_raw GROUP BY stream
UNION ALL SELECT 'staging', 'team6_flight_sale', count(*) FROM staging.team6_flight_sale
UNION ALL SELECT 'staging', 'team6_theatre_event', count(*) FROM staging.team6_theatre_event;
