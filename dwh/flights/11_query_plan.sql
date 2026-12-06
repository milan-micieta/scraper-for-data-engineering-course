-- ============================================================================
-- Komplexný dotaz (5 tabuliek) a jeho plány vykonania (issue #14)
-- Otázka: priemerná a minimálna cena v EUR pri odletoch 5.–9. 12. 2026
--         podľa letiska odletu, predajcu a koša predstihu nákupu.
-- Spustenie: psql -f 11_query_plan.sql   (výstup: dwh/flights/plans/*.txt)
-- Varianty P1–P2 sú v transakcii s ROLLBACK, schéma sa nemení.
-- ============================================================================
SET search_path TO dwh;
SET max_parallel_workers_per_gather = 0;   -- deterministický, čitateľný plán
ANALYZE fact_flight_snapshot;

\echo '=== P1: bez indexov na cudzích kľúčoch faktu (selekcia cez dim_date) ==='
BEGIN;
DROP INDEX ix_ffs_departure_date, ix_ffs_origin, ix_ffs_source, ix_ffs_lead_time;
EXPLAIN (ANALYZE, BUFFERS, COSTS, TIMING)
SELECT d.full_date, o.airport_code, s.source_name, l.lead_bucket,
       count(*) AS snapshotov, round(avg(f.price_eur), 2) AS avg_eur, min(f.price_eur) AS min_eur
FROM fact_flight_snapshot f
JOIN dim_date      d ON d.date_key      = f.departure_date_key
JOIN dim_location  o ON o.location_key  = f.origin_location_key
JOIN dim_source    s ON s.source_key    = f.source_key
JOIN dim_lead_time l ON l.lead_time_key = f.lead_time_key
WHERE d.full_date BETWEEN '2026-12-05' AND '2026-12-09'
GROUP BY d.full_date, o.airport_code, s.source_name, l.bucket_order, l.lead_bucket
ORDER BY d.full_date, avg_eur;
ROLLBACK;

\echo '=== P2: s indexmi na cudzích kľúčoch (selekcia cez dim_date) ==='
EXPLAIN (ANALYZE, BUFFERS, COSTS, TIMING)
SELECT d.full_date, o.airport_code, s.source_name, l.lead_bucket,
       count(*) AS snapshotov, round(avg(f.price_eur), 2) AS avg_eur, min(f.price_eur) AS min_eur
FROM fact_flight_snapshot f
JOIN dim_date      d ON d.date_key      = f.departure_date_key
JOIN dim_location  o ON o.location_key  = f.origin_location_key
JOIN dim_source    s ON s.source_key    = f.source_key
JOIN dim_lead_time l ON l.lead_time_key = f.lead_time_key
WHERE d.full_date BETWEEN '2026-12-05' AND '2026-12-09'
GROUP BY d.full_date, o.airport_code, s.source_name, l.bucket_order, l.lead_bucket
ORDER BY d.full_date, avg_eur;

\echo '=== P3: s indexmi + skorá selekcia priamo na kľúči faktu ==='
EXPLAIN (ANALYZE, BUFFERS, COSTS, TIMING)
SELECT d.full_date, o.airport_code, s.source_name, l.lead_bucket,
       count(*) AS snapshotov, round(avg(f.price_eur), 2) AS avg_eur, min(f.price_eur) AS min_eur
FROM fact_flight_snapshot f
JOIN dim_date      d ON d.date_key      = f.departure_date_key
JOIN dim_location  o ON o.location_key  = f.origin_location_key
JOIN dim_source    s ON s.source_key    = f.source_key
JOIN dim_lead_time l ON l.lead_time_key = f.lead_time_key
WHERE f.departure_date_key BETWEEN 20261205 AND 20261209
GROUP BY d.full_date, o.airport_code, s.source_name, l.bucket_order, l.lead_bucket
ORDER BY d.full_date, avg_eur;

-- ============================================================================
-- Doplnok (iba čítanie, bez ANALYZE/DDL): prečo Bitmap Heap Scan číta 79 % stránok
-- a či by pomohol BRIN. Výstup: dwh/flights/plans/11_query_plan_stats.txt
-- ============================================================================
\echo '=== S1: fyzické poradie faktu (pg_stats.correlation) ==='
SELECT attname, n_distinct, round(correlation::numeric, 3) AS correlation
FROM pg_stats
WHERE schemaname = 'dwh' AND tablename = 'fact_flight_snapshot'
  AND attname IN ('scraped_at', 'scrape_date_key', 'departure_date_key', 'source_key', 'origin_location_key', 'lead_time_key')
ORDER BY correlation DESC;

\echo '=== S2: stránky faktu so zhodou pre odlety 5.-9. 12. ==='
SELECT count(DISTINCT (ctid::text::point)[0]) AS stranok, count(*) AS riadkov,
       count(DISTINCT scrape_date_key) AS dni_zberu,
       (SELECT relpages FROM pg_class WHERE oid = 'fact_flight_snapshot'::regclass) AS stranok_spolu
FROM fact_flight_snapshot
WHERE departure_date_key BETWEEN 20261205 AND 20261209;

\echo '=== S3: simulácia BRIN na departure_date_key (rozsahy po 128 stránok) ==='
SELECT count(*) AS rozsahov,
       sum(CASE WHEN min_k <= 20261209 AND max_k >= 20261205 THEN 1 ELSE 0 END) AS rozsahov_zhoda,
       round(avg(to_date(max_k::text, 'YYYYMMDD') - to_date(min_k::text, 'YYYYMMDD')), 1) AS priem_rozpatie_dni
FROM (SELECT (ctid::text::point)[0]::int / 128 AS rng, min(departure_date_key) AS min_k, max(departure_date_key) AS max_k
      FROM fact_flight_snapshot GROUP BY 1) x;

\echo '=== S4: P3 bez bitmapového/indexového prístupu (odhad ceny alternatívy) ==='
SET enable_bitmapscan = off;
SET enable_indexscan = off;
EXPLAIN
SELECT d.full_date, o.airport_code, s.source_name, l.lead_bucket,
       count(*) AS snapshotov, round(avg(f.price_eur), 2) AS avg_eur, min(f.price_eur) AS min_eur
FROM fact_flight_snapshot f
JOIN dim_date      d ON d.date_key      = f.departure_date_key
JOIN dim_location  o ON o.location_key  = f.origin_location_key
JOIN dim_source    s ON s.source_key    = f.source_key
JOIN dim_lead_time l ON l.lead_time_key = f.lead_time_key
WHERE f.departure_date_key BETWEEN 20261205 AND 20261209
GROUP BY d.full_date, o.airport_code, s.source_name, l.bucket_order, l.lead_bucket
ORDER BY d.full_date, avg_eur;
RESET enable_bitmapscan;
RESET enable_indexscan;
