-- ============================================================================
-- INKREMENTÁLNY ETL martu predajov iných tímov (alternatíva k 02_etl.sql).
-- Nie je súčasťou štandardného behu (replay_from_lake.sh volá 02_etl.sql = full
-- reload); slúži ako overený návrh inkrementálneho loadu (kapitola 7.5).
--   - žiadny TRUNCATE: fakty sa iba dopĺňajú, ON CONFLICT (team_key, event_id)
--     DO NOTHING + NOT EXISTS = anti-join na prirodzený kľúč udalosti (event_id je UUID
--     producenta, UNIQUE s tímom v 01_ddl.sql). Opakované spustenie nič nepridá.
--   - watermark na sold_at sa zámerne nepoužíva: udalosti od tímov chodia
--     neusporiadane a staging sa pri každom replayi plní celý, takže
--     "WHERE sold_at > max(sold_at)" by stratil oneskorené udalosti.
--   - dimenzie martu: upsert podľa BK (SCD 1), surrogate kľúče ostávajú stabilné,
--     existujúce fakty na ne ďalej ukazujú.
-- Predpoklad: 02_etl.sql už raz bežal (initial load, číselníky airport_ref, country_ref).
-- ============================================================================
BEGIN;
SET search_path TO dwh;
-- ---------------------------------------------------------------------------

-- D1. Konformné dimenzie: doplnenie letísk a mien (existujúce riadky sa nemenia,
--     VIE/BUD/BTS/KSC z martu leteniek sa zdieľajú). Neznáme letisko dostane ZZ.
-- ---------------------------------------------------------------------------
INSERT INTO dim_location (airport_code, airport_name, city, country_code, country)
SELECT c.code, coalesce(a.airport_name, c.code), coalesce(a.city, c.code),
       coalesce(a.country_code, 'ZZ'), coalesce(cr.country, 'neurčená')
FROM (SELECT origin AS code FROM staging.team6_flight_sale UNION SELECT destination FROM staging.team6_flight_sale
      UNION SELECT origin FROM staging.team1_flight_sale UNION SELECT destination FROM staging.team1_flight_sale
      UNION SELECT origin FROM staging.team2_flight_sale UNION SELECT destination FROM staging.team2_flight_sale) c
LEFT JOIN staging.airport_ref a ON a.airport_code = c.code
LEFT JOIN staging.country_ref cr ON cr.country_code = a.country_code
ORDER BY c.code
ON CONFLICT (airport_code) DO NOTHING;

INSERT INTO dim_currency (currency_code, currency_name)
VALUES ('EUR', 'Euro'), ('GBP', 'Pound sterling'), ('XXX', 'neuvedená (bez poľa currency)')
ON CONFLICT (currency_code) DO NOTHING;

-- D2. Dimenzie martu: upsert podľa BK, kľúč sa nemení (SCD 1)
INSERT INTO dim_airline (airline_code, airline_name)
SELECT c.code, coalesce(n.name, g1.carrier_name, g2.airline_name, c.code)
FROM (SELECT carrier AS code FROM staging.team1_flight_sale UNION SELECT carrier FROM staging.team6_flight_sale
      UNION SELECT carrier FROM staging.team2_flight_sale) c
LEFT JOIN (VALUES ('FR', 'Ryanair'), ('RK', 'Ryanair UK'), ('MW', 'Malta Air'), ('U2', 'easyJet'),
                  ('EC', 'easyJet Europe'), ('W6', 'Wizz Air'), ('W9', 'Wizz Air UK'), ('BA', 'British Airways'),
                  ('LS', 'Jet2'), ('OS', 'Austrian Airlines'), ('BY', 'TUI Airways'), ('QS', 'Smartwings'),
                  ('DE', 'Condor'), ('KL', 'KLM'), ('EI', 'Aer Lingus')) n(code, name) ON n.code = c.code
LEFT JOIN LATERAL (SELECT max(carrier_name) AS carrier_name FROM staging.team1_flight_sale s
                   WHERE s.carrier = c.code) g1 ON TRUE
LEFT JOIN LATERAL (SELECT max(m.airline_name) AS airline_name FROM staging.team2_airline_map m
                   WHERE m.airline_code = c.code) g2 ON TRUE
ORDER BY c.code
ON CONFLICT (airline_code) DO UPDATE SET airline_name = EXCLUDED.airline_name
    WHERE dim_airline.airline_name IS DISTINCT FROM EXCLUDED.airline_name;

-- predstavenia: popis z posledného predaja (SCD 1)
INSERT INTO dim_ext_performance (team_key, performance_bk, title, venue, starts_at)
SELECT DISTINCT ON (performance_key) 6, performance_key, title, venue,
       perf_date + (raw.doc -> 'payload' ->> 'local_time')::time
FROM staging.team6_theatre_event e
JOIN staging.team6_raw raw ON raw.stream = 'theatre_sse' AND (raw.doc ->> 'event_id')::uuid = e.event_id
WHERE e.event_type = 'theatre_ticket.sold'
ORDER BY performance_key, occurred_at DESC
ON CONFLICT (team_key, performance_bk) DO UPDATE
    SET title = EXCLUDED.title, venue = EXCLUDED.venue, starts_at = EXCLUDED.starts_at
    WHERE (dim_ext_performance.title, dim_ext_performance.venue, dim_ext_performance.starts_at)
          IS DISTINCT FROM (EXCLUDED.title, EXCLUDED.venue, EXCLUDED.starts_at);

INSERT INTO dim_ext_performance (team_key, performance_bk, title, venue, starts_at)
SELECT DISTINCT ON (performance_id) 1, performance_id, title, 'neuvedené', show_start AT TIME ZONE 'UTC'
FROM staging.team1_theatre_sale
ORDER BY performance_id, sold_at DESC
ON CONFLICT (team_key, performance_bk) DO UPDATE
    SET title = EXCLUDED.title, venue = EXCLUDED.venue, starts_at = EXCLUDED.starts_at
    WHERE (dim_ext_performance.title, dim_ext_performance.venue, dim_ext_performance.starts_at)
          IS DISTINCT FROM (EXCLUDED.title, EXCLUDED.venue, EXCLUDED.starts_at);

INSERT INTO dim_ext_performance (team_key, performance_bk, title, venue, starts_at)
SELECT DISTINCT ON (performance_id) 2, performance_id, title, venue, starts_local
FROM staging.team2_theatre_sale
ORDER BY performance_id, sold_at DESC
ON CONFLICT (team_key, performance_bk) DO UPDATE
    SET title = EXCLUDED.title, venue = EXCLUDED.venue, starts_at = EXCLUDED.starts_at
    WHERE (dim_ext_performance.title, dim_ext_performance.venue, dim_ext_performance.starts_at)
          IS DISTINCT FROM (EXCLUDED.title, EXCLUDED.venue, EXCLUDED.starts_at);

-- F1. Fakt letenky: iba nové udalosti
INSERT INTO fact_external_flight_sale
(team_key, sale_date_key, sale_time_key, departure_date_key, departure_time_key,
 origin_location_key, destination_location_key, airline_key, currency_key, lead_time_key,
 event_id, booking_ref, sales_channel, fare_type, sold_at,
 pax, price_per_pax, total_price, eur_rate, price_per_pax_eur, total_price_eur)
WITH s AS (
    SELECT 6 AS team_key, event_id, occurred_at AS sold_at, departure_date AS dep_date, departure_time AS dep_time,
           origin, destination, carrier, currency, booking_id AS booking_ref, flight_source AS sales_channel,
           fare_type, pax, fare_per_pax AS price_per_pax, total
    FROM staging.team6_flight_sale
    UNION ALL
    SELECT 1, event_id, sold_at, (departure_at AT TIME ZONE 'UTC')::date, (departure_at AT TIME ZONE 'UTC')::time,
           origin, destination, carrier, 'XXX', flight_id, NULL, NULL, 1, price, price
    FROM staging.team1_flight_sale
    UNION ALL
    -- skupina 2: 1 správa = 1 letenka; booking_ref = bundle_id (párovanie so vstupenkou), odlet v miestnom čase
    SELECT 2, event_id, sold_at, departure_local::date, departure_local::time,
           origin, destination, carrier, 'EUR', 'bundle-' || bundle_id, source, NULL, 1, price_eur, price_eur
    FROM staging.team2_flight_sale
)
SELECT s.team_key,
       to_char(s.sold_at AT TIME ZONE 'UTC', 'YYYYMMDD')::int,
       (extract(hour FROM s.sold_at AT TIME ZONE 'UTC') * 100 + extract(minute FROM s.sold_at AT TIME ZONE 'UTC'))::smallint,
       to_char(s.dep_date, 'YYYYMMDD')::int,
       (extract(hour FROM s.dep_time) * 100 + extract(minute FROM s.dep_time))::smallint,
       lo.location_key, ld.location_key, al.airline_key, cur.currency_key,
       (s.dep_date - (s.sold_at AT TIME ZONE 'UTC')::date)::smallint,
       s.event_id, s.booking_ref, s.sales_channel, s.fare_type, s.sold_at,
       s.pax, s.price_per_pax, s.total,
       r.rate, round(s.price_per_pax / r.rate, 2), round(s.total / r.rate, 2)
FROM s
JOIN dim_location lo ON lo.airport_code = s.origin
JOIN dim_location ld ON ld.airport_code = s.destination
JOIN dim_airline al  ON al.airline_code = s.carrier
JOIN dim_currency cur ON cur.currency_code = s.currency
CROSS JOIN LATERAL (
    SELECT CASE WHEN cur.currency_code = 'EUR' THEN 1::numeric
                ELSE (SELECT e.units_per_eur FROM staging.ecb_rate e
                      WHERE e.currency_code = cur.currency_code
                        AND e.rate_date <= (s.sold_at AT TIME ZONE 'UTC')::date
                      ORDER BY e.rate_date DESC LIMIT 1) END AS rate
) r
WHERE NOT EXISTS (SELECT 1 FROM fact_external_flight_sale x            -- anti-join: nextval sa nevolá pre staré riadky
                  WHERE x.team_key = s.team_key AND x.event_id = s.event_id)
ON CONFLICT (team_key, event_id) DO NOTHING;

-- F2. Fakt vstupenky: iba nové udalosti
INSERT INTO fact_external_theatre_sale
(team_key, sale_date_key, sale_time_key, perf_date_key, performance_key, currency_key, lead_time_key,
 event_id, order_ref, section, sold_at, tickets, price_per_ticket, total_price, eur_rate, total_price_eur)
WITH s AS (
    SELECT 6 AS team_key, e.event_id, e.occurred_at AS sold_at, e.perf_date, e.performance_key AS perf_bk,
           e.currency, raw.doc -> 'payload' ->> 'order_id' AS order_ref, e.section,
           e.tickets, e.price_per_ticket, e.total
    FROM staging.team6_theatre_event e
    JOIN staging.team6_raw raw ON raw.stream = 'theatre_sse' AND (raw.doc ->> 'event_id')::uuid = e.event_id
    WHERE e.event_type = 'theatre_ticket.sold'
    UNION ALL
    SELECT 1, event_id, sold_at, (show_start AT TIME ZONE 'UTC')::date, performance_id,
           'XXX', NULL, NULL, 1, price, price
    FROM staging.team1_theatre_sale
    UNION ALL
    -- skupina 2: 1 správa = 1 miesto; order_ref = bundle_id, section = cenová kategória (1 = najdrahšia)
    SELECT 2, event_id, sold_at, starts_local::date, performance_id,
           'EUR', 'bundle-' || bundle_id, 'kategória ' || category, 1, price_eur, price_eur
    FROM staging.team2_theatre_sale
)
SELECT s.team_key,
       to_char(s.sold_at AT TIME ZONE 'UTC', 'YYYYMMDD')::int,
       (extract(hour FROM s.sold_at AT TIME ZONE 'UTC') * 100 + extract(minute FROM s.sold_at AT TIME ZONE 'UTC'))::smallint,
       to_char(s.perf_date, 'YYYYMMDD')::int,
       p.performance_key, cur.currency_key,
       (s.perf_date - (s.sold_at AT TIME ZONE 'UTC')::date)::smallint,
       s.event_id, s.order_ref, s.section, s.sold_at, s.tickets, s.price_per_ticket, s.total,
       r.rate, round(s.total / r.rate, 2)
FROM s
JOIN dim_ext_performance p ON p.team_key = s.team_key AND p.performance_bk = s.perf_bk
JOIN dim_currency cur ON cur.currency_code = s.currency
CROSS JOIN LATERAL (
    SELECT CASE WHEN cur.currency_code = 'EUR' THEN 1::numeric
                ELSE (SELECT e.units_per_eur FROM staging.ecb_rate e
                      WHERE e.currency_code = cur.currency_code
                        AND e.rate_date <= (s.sold_at AT TIME ZONE 'UTC')::date
                      ORDER BY e.rate_date DESC LIMIT 1) END AS rate
) r
WHERE NOT EXISTS (SELECT 1 FROM fact_external_theatre_sale x            -- anti-join: nextval sa nevolá pre staré riadky
                  WHERE x.team_key = s.team_key AND x.event_id = s.event_id)
ON CONFLICT (team_key, event_id) DO NOTHING;

ANALYZE fact_external_flight_sale;
ANALYZE fact_external_theatre_sale;

-- QA pred COMMIT: po inkremente musí fakt pokrývať celý staging (nič sa nestratilo
-- ani nezdvojilo), inak ROLLBACK.
DO $qa$
BEGIN
    IF (SELECT count(*) FROM staging.team1_flight_sale) + (SELECT count(*) FROM staging.team6_flight_sale)
           + (SELECT count(*) FROM staging.team2_flight_sale)
           <> (SELECT count(*) FROM fact_external_flight_sale)
       OR (SELECT count(*) FROM staging.team1_theatre_sale) + (SELECT count(*) FROM staging.team2_theatre_sale)
           + (SELECT count(*) FROM staging.team6_theatre_event WHERE event_type = 'theatre_ticket.sold')
           <> (SELECT count(*) FROM fact_external_theatre_sale)
    THEN
        RAISE EXCEPTION 'QA inkrement: počet faktov <> staging, load sa vracia (ROLLBACK)';
    END IF;
    RAISE NOTICE 'QA inkrement: OK';
END
$qa$;

COMMIT;
