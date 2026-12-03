-- Štatistiky zberu leteniek (issue #3). Spustenie nad dumpom sql_optimalizacia (schéma tut):
--   psql -f sql_optimalizacia/00_schema.sql; psql -f sql_optimalizacia/01_data.sql; psql -f docs/sprava/sql/01_zber_leteniek_statistiky.sql
SET search_path TO tut;
\echo '== origin per source'
SELECT source, origin, count(*) riadkov, count(DISTINCT departure_time) letov, min(price) min_p, round(avg(price),2) avg_p, max(price) max_p FROM flight_prices GROUP BY 1,2 ORDER BY 1,2;
\echo '== currency / destination'
SELECT source, currency, destination, count(*) FROM flight_prices GROUP BY 1,2,3;
\echo '== departure range, horizon'
SELECT source, min(departure_time)::date, max(departure_time)::date,
       min(departure_time::date - (scraped_at AT TIME ZONE 'UTC')::date) min_dni, max(departure_time::date - (scraped_at AT TIME ZONE 'UTC')::date) max_dni FROM flight_prices GROUP BY 1;
\echo '== scrape runs: Kiwi = distinct minute, gaps between runs'
WITH runs AS (SELECT source, date_trunc('minute', scraped_at) m FROM flight_prices GROUP BY 1,2),
g AS (SELECT source, m, m - lag(m) OVER (PARTITION BY source ORDER BY m) gap FROM runs)
SELECT source, count(*) behov, percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch from gap)/60) median_min,
       count(*) FILTER (WHERE gap > interval '3 hours') vypadky_nad_3h, max(gap) max_gap FROM g GROUP BY 1;
\echo '== daily: runs per day and rows per day'
WITH r AS (SELECT source, (scraped_at AT TIME ZONE 'UTC')::date d, count(*) rows_, count(DISTINCT date_trunc('hour', scraped_at)) hodin FROM flight_prices GROUP BY 1,2)
SELECT d, max(rows_) FILTER (WHERE source='kiwi') kiwi_rows, max(hodin) FILTER (WHERE source='kiwi') kiwi_hodin,
          max(rows_) FILTER (WHERE source='ryanair') ry_rows, max(hodin) FILTER (WHERE source='ryanair') ry_hodin FROM r GROUP BY d ORDER BY d;
\echo '== Kiwi starts of runs: minute of hour distribution'
SELECT extract(minute from scraped_at)::int mi, count(*) FROM flight_prices WHERE source='kiwi' GROUP BY 1 ORDER BY 2 DESC LIMIT 8;
\echo '== snapshots per flight'
WITH f AS (SELECT source, count(*) c FROM flight_prices GROUP BY source, origin, destination, departure_time)
SELECT source, count(*) letov, min(c), percentile_cont(0.5) WITHIN GROUP (ORDER BY c) med, max(c) FROM f GROUP BY 1;
\echo '== simulation columns'
SELECT source, count(*) FILTER (WHERE simulated_sold_tickets IS NULL) nulls, min(scraped_at) FILTER (WHERE simulated_sold_tickets IS NOT NULL) sim_od, string_agg(DISTINCT simulation_method, ',') FROM flight_prices GROUP BY 1;
\echo '== duplicates same flight same scrape'
SELECT count(*) FROM (SELECT 1 FROM flight_prices GROUP BY source, origin, departure_time, scraped_at HAVING count(*)>1) x;
\echo '== same-day multiple departures per origin (Kiwi cheapest-per-country check)'
SELECT source, max(c) FROM (SELECT source, origin, date_trunc('minute',scraped_at) s, departure_time::date d, count(*) c FROM flight_prices GROUP BY 1,2,3,4) x GROUP BY 1;
\echo '== snapshots of one flight per hour, by period'
WITH f AS (SELECT source, origin, departure_time, date_trunc('hour', scraped_at) h, count(*) c FROM flight_prices GROUP BY 1,2,3,4)
SELECT source, CASE WHEN h < '2026-10-13 12:00+00' THEN 'do 13.10.' ELSE 'od 14.10.' END obdobie,
       round(avg(c),2) snapshotov_letu_za_hodinu, max(c) FROM f WHERE h < '2026-10-13 00:00+00' OR h >= '2026-10-14 12:00+00' GROUP BY 1,2 ORDER BY 1,2;
\echo '== first hour with <=1 snapshot per flight (switch time)'
WITH f AS (SELECT date_trunc('hour', scraped_at) h, max(c) mx FROM (SELECT origin, departure_time, scraped_at, count(*) OVER (PARTITION BY origin, departure_time, date_trunc('hour', scraped_at)) c FROM flight_prices WHERE source='kiwi') x GROUP BY 1)
SELECT h, mx FROM f WHERE h BETWEEN '2026-10-13 00:00+00' AND '2026-10-14 23:00+00' ORDER BY h;
\echo '== duration of one hourly Kiwi run (first..last scraped_at within hour), after switch'
WITH r AS (SELECT date_trunc('hour', scraped_at) h, min(scraped_at) a, max(scraped_at) b FROM flight_prices WHERE source='kiwi' AND scraped_at >= '2026-10-15' GROUP BY 1)
SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch from b-a)/60) median_min_kiwi FROM r;
WITH r AS (SELECT date_trunc('hour', scraped_at) h, min(scraped_at) a, max(scraped_at) b FROM flight_prices WHERE source='ryanair' AND scraped_at >= '2026-10-15' GROUP BY 1)
SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch from b-a)/60) median_min_ryanair FROM r;
\echo '== outages > 2h'
WITH runs AS (SELECT source, scraped_at s FROM flight_prices GROUP BY 1,2), g AS (SELECT source, s, s - lag(s) OVER (PARTITION BY source ORDER BY s) gap FROM runs)
SELECT source, s - gap od, s do_, gap FROM g WHERE gap > interval '2 hours' ORDER BY 1,2;
\echo '== missing origin per departure day (coverage)'
SELECT source, origin, count(DISTINCT departure_time::date) dni_s_ponukou FROM flight_prices GROUP BY 1,2 ORDER BY 1,2;
