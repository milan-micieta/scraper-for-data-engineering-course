-- Rozdelenie syntetického predaja leteniek (issue #5). Schéma tut z dumpu sql_optimalizacia.
SET search_path TO tut;
\echo '== celkovo (riadky so simuláciou)'
SELECT source, count(*) riadkov, sum(simulated_sold_tickets) predanych, round(avg(simulated_sold_tickets),3) avg_na_snapshot,
       max(simulated_sold_tickets) max_na_snapshot, max(simulation_capacity) kapacita
FROM flight_prices WHERE simulated_sold_tickets IS NOT NULL GROUP BY 1;
\echo '== histogram simulated_sold_tickets (koše)'
SELECT CASE WHEN simulated_sold_tickets <= 3 THEN simulated_sold_tickets::text
            WHEN simulated_sold_tickets <= 10 THEN '4-10' WHEN simulated_sold_tickets <= 50 THEN '11-50' ELSE '>50' END kos,
       count(*) FROM flight_prices WHERE simulated_sold_tickets IS NOT NULL GROUP BY 1 ORDER BY min(simulated_sold_tickets);
\echo '== veľké hodnoty vs. interval od predchádzajúceho snapshotu tej istej ponuky'
WITH x AS (SELECT simulated_sold_tickets s,
                  scraped_at - lag(scraped_at) OVER (PARTITION BY source, origin, departure_time ORDER BY scraped_at) gap
           FROM flight_prices)
SELECT s > 10 AS nad_10, count(*), round((percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM gap)/3600))::numeric, 2) median_gap_h
FROM x WHERE s IS NOT NULL GROUP BY 1;
\echo '== priemer predaja na snapshot podľa dní do odletu (iba hodinový režim od 14.10.)'
SELECT (departure_time::date - (scraped_at AT TIME ZONE 'UTC')::date) / 10 * 10 AS dni_od,
       count(*) snapshotov, round(avg(simulated_sold_tickets),3) avg_predaj
FROM flight_prices WHERE simulated_sold_tickets IS NOT NULL AND scraped_at >= '2026-10-14 12:00+00'
GROUP BY 1 ORDER BY 1;
\echo '== kumulatívny predaj na ponuku vs. kapacita 189 (prekročenia)'
WITH f AS (SELECT source, origin, departure_time, sum(simulated_sold_tickets) s FROM flight_prices GROUP BY 1,2,3)
SELECT source, count(*) ponuk, round(avg(s),1) avg_kum, max(s) max_kum, count(*) FILTER (WHERE s > 189) nad_kapacitou FROM f GROUP BY 1;
