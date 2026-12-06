-- ============================================================================
-- Raw zóna data lake-u -> staging: dáta skupiny 2 (MQTT di/SKUPINA2/flights, RabbitMQ reader.team9,
-- história zo streamu di.SKUPINA2.history; prijímač scripts/prijimac_skupina2.py).
-- Vstup: datalake/raw/skupina2/flight_sales/dt=*/part-*.jsonl a raw/skupina2/theatre_sales/dt=*/part-*.jsonl
--        (scripts/datalake.py ingest z landing/skupina2/skupina2_*.jsonl). Do kontajnera ich
--        skopíruje  bash dwh/replay_from_lake.sh.
-- Formát: schema_version 1, plochý JSON, ceny v EUR; letenka a vstupenka jedného predaja majú
--         rovnaké bundle_id (letenka do Mníchova + predstavenie Bayerische Staatsoper).
-- Špecifiká skupiny 2 (kapitola 5):
--   - event_id je text 'flight-<n>' / 'theatre-<n>', nie UUID: do martu ide deterministické
--     UUID md5('skupina2/' || event_id), pôvodné event_id ostáva v stĺpci source_event_id;
--   - flight_number chýba pri 2 099 z 8 410 leteniek -> kód aerolinky z čísla letu, inak
--     z názvu prvého dopravcu (codeshare "Austrian Airlines, Lufthansa" -> OS) cez staging.team2_airline_map;
--   - ticket_id NIE JE unikátny (id ponuky, nie predaja), kľúčom je event_id.
-- Idempotentné: tabuľky sa vytvoria nanovo; raw vrstva sa nemení; každé načítanie sa zapíše do staging.load_log.
-- ============================================================================
CREATE SCHEMA IF NOT EXISTS staging;

CREATE TABLE IF NOT EXISTS staging.load_log
(
    load_id     BIGSERIAL PRIMARY KEY,
    loaded_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    loader      TEXT        NOT NULL,
    dataset     TEXT        NOT NULL,
    raw_path    TEXT        NOT NULL,
    files       INT         NOT NULL,
    part_files  TEXT[]      NOT NULL,
    rows_loaded BIGINT      NOT NULL,
    rows_staged BIGINT
);
CREATE TEMP TABLE _f (f TEXT);
CREATE TEMP TABLE _files (dataset TEXT, f TEXT);

-- 1. Raw 1:1 ako jsonb
DROP TABLE IF EXISTS staging.team2_raw;
CREATE TABLE staging.team2_raw
(
    stream  TEXT  NOT NULL,          -- flights_mqtt | theatre_rabbitmq
    doc     JSONB NOT NULL
);
CREATE TEMP TABLE _lines (line TEXT);
COPY _f FROM PROGRAM 'ls -1 /tmp/lake/skupina2/flight_sales/dt=*/part-*.jsonl';
INSERT INTO _files SELECT 'skupina2/flight_sales', replace(f, '/tmp/lake/', 'raw/') FROM _f;
TRUNCATE _f;
COPY _lines FROM PROGRAM 'cat /tmp/lake/skupina2/flight_sales/dt=*/part-*.jsonl' WITH (FORMAT csv, DELIMITER E'\x01', QUOTE E'\x02');
INSERT INTO staging.team2_raw SELECT 'flights_mqtt', line::jsonb FROM _lines;
TRUNCATE _lines;
COPY _f FROM PROGRAM 'ls -1 /tmp/lake/skupina2/theatre_sales/dt=*/part-*.jsonl';
INSERT INTO _files SELECT 'skupina2/theatre_sales', replace(f, '/tmp/lake/', 'raw/') FROM _f;
TRUNCATE _f;
COPY _lines FROM PROGRAM 'cat /tmp/lake/skupina2/theatre_sales/dt=*/part-*.jsonl' WITH (FORMAT csv, DELIMITER E'\x01', QUOTE E'\x02');
INSERT INTO staging.team2_raw SELECT 'theatre_rabbitmq', line::jsonb FROM _lines;

-- 2. Názov dopravcu -> IATA kód (pre letenky bez flight_number; overené na dátach 6. 12. 2026)
DROP TABLE IF EXISTS staging.team2_airline_map;
CREATE TABLE staging.team2_airline_map (airline_name TEXT PRIMARY KEY, airline_code VARCHAR(3) NOT NULL);
INSERT INTO staging.team2_airline_map
VALUES ('Lufthansa', 'LH'), ('Austrian', 'OS'), ('Austrian Airlines', 'OS'), ('Eurowings', 'EW'),
       ('Condor', 'DE'), ('Lufthansa City Airlines', 'VL'), ('easyJet', 'U2'), ('Vueling', 'VY'),
       ('Swiss International Air Lines', 'LX'), ('Pegasus Airlines', 'PC'), ('Brussels Airlines', 'SN'),
       ('LOT Polish Airlines', 'LO'), ('Ajet', 'VF'), ('Ryanair', 'FR'), ('Ryanair UK', 'RK'),
       ('ITA Airways', 'AZ'), ('Air Dolomiti', 'EN'), ('SunExpress', 'XQ'), ('KM Malta Airlines', 'KM'),
       ('SAS Scandinavian', 'SK'), ('Helvetic Airways', '2L'), ('Freebird Airlines', 'FH'),
       ('Air Europa', 'UX'), ('Volotea', 'V7'), ('Air Serbia', 'JU'), ('Wizz Air Malta', 'W4'),
       ('Wizz Air', 'W6'), ('Aer Lingus', 'EI'), ('Tunisair', 'TU'), ('Air Baltic', 'BT'),
       ('Nouvelair', 'BJ'), ('Iberia', 'IB'), ('Norwegian Air Shuttle', 'DY'), ('Turkish Airlines', 'TK'),
       ('Edelweiss Air', 'WK'), ('German Airways', 'ZQ'), ('Transavia France', 'TO');

-- 3. Typované staging tabuľky (deduplikácia podľa event_id)
DROP TABLE IF EXISTS staging.team2_flight_sale;
CREATE TABLE staging.team2_flight_sale AS
SELECT DISTINCT ON (doc ->> 'event_id')
       md5('skupina2/' || (doc ->> 'event_id'))::uuid    AS event_id,
       doc ->> 'event_id'                               AS source_event_id,
       (doc ->> 'bundle_id')::bigint                    AS bundle_id,
       (doc ->> 'schema_version')::int                  AS schema_version,
       (doc ->> 'sold_at')::timestamptz                 AS sold_at,
       doc ->> 'source'                                 AS source,              -- eSky.sk | Austrian.com | Aviasales
       doc ->> 'airline'                                AS carrier_name,        -- pri codeshare zoznam dopravcov
       coalesce(substring(doc ->> 'flight_number' FROM '^([A-Z0-9]{2})'),
                m.airline_code)                         AS carrier,
       doc ->> 'flight_number'                          AS flight_number,
       doc ->> 'from'                                   AS origin,
       doc ->> 'to'                                     AS destination,
       (doc ->> 'departure_local')::timestamp           AS departure_local,     -- miestny čas letiska odletu
       (doc ->> 'arrival')::timestamptz                 AS arrival_at,
       (doc ->> 'stops')::smallint                      AS stops,
       doc ->> 'ticket_id'                              AS ticket_id,           -- nie je unikátne
       (doc ->> 'price_eur')::numeric                   AS price_eur
FROM staging.team2_raw
LEFT JOIN staging.team2_airline_map m ON m.airline_name = trim(split_part(doc ->> 'airline', ',', 1))
WHERE stream = 'flights_mqtt'
ORDER BY doc ->> 'event_id', (doc ->> 'sold_at');
ALTER TABLE staging.team2_flight_sale ADD PRIMARY KEY (event_id);

DROP TABLE IF EXISTS staging.team2_theatre_sale;
CREATE TABLE staging.team2_theatre_sale AS
SELECT DISTINCT ON (doc ->> 'event_id')
       md5('skupina2/' || (doc ->> 'event_id'))::uuid    AS event_id,
       doc ->> 'event_id'                               AS source_event_id,
       (doc ->> 'bundle_id')::bigint                    AS bundle_id,
       (doc ->> 'schema_version')::int                  AS schema_version,
       (doc ->> 'sold_at')::timestamptz                 AS sold_at,
       doc ->> 'perf_id'                                AS performance_id,
       doc ->> 'title'                                  AS title,
       doc ->> 'venue'                                  AS venue,
       doc ->> 'type'                                   AS perf_type,           -- Oper, Konzert, Ballett ...
       ((doc ->> 'starts_at')::timestamptz AT TIME ZONE 'Europe/Berlin') AS starts_local,  -- miestny čas Mníchova
       (doc ->> 'category')::smallint                   AS category,            -- 1 = najdrahšia
       (doc ->> 'seat_no')::int                         AS seat_no,
       (doc ->> 'price_eur')::numeric                   AS price_eur
FROM staging.team2_raw
WHERE stream = 'theatre_rabbitmq'
ORDER BY doc ->> 'event_id', (doc ->> 'sold_at');
ALTER TABLE staging.team2_theatre_sale ADD PRIMARY KEY (event_id);

INSERT INTO staging.load_log (loader, dataset, raw_path, files, part_files, rows_loaded, rows_staged)
SELECT 'dwh/team2/01_load_staging.sql', 'skupina2/flight_sales', 'datalake/raw/skupina2/flight_sales', count(*), array_agg(f ORDER BY f),
       (SELECT count(*) FROM staging.team2_raw WHERE stream = 'flights_mqtt'), (SELECT count(*) FROM staging.team2_flight_sale)
FROM _files WHERE dataset = 'skupina2/flight_sales';
INSERT INTO staging.load_log (loader, dataset, raw_path, files, part_files, rows_loaded, rows_staged)
SELECT 'dwh/team2/01_load_staging.sql', 'skupina2/theatre_sales', 'datalake/raw/skupina2/theatre_sales', count(*), array_agg(f ORDER BY f),
       (SELECT count(*) FROM staging.team2_raw WHERE stream = 'theatre_rabbitmq'), (SELECT count(*) FROM staging.team2_theatre_sale)
FROM _files WHERE dataset = 'skupina2/theatre_sales';

SELECT 'raw' AS vrstva, stream, count(*) FROM staging.team2_raw GROUP BY stream
UNION ALL SELECT 'staging', 'team2_flight_sale', count(*) FROM staging.team2_flight_sale
UNION ALL SELECT 'staging', 'team2_flight_sale bez kódu aerolinky', count(*) FROM staging.team2_flight_sale WHERE carrier IS NULL
UNION ALL SELECT 'staging', 'team2_theatre_sale', count(*) FROM staging.team2_theatre_sale;
