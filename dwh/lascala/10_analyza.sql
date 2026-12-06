-- ============================================================================
-- Analytické dotazy nad martom La Scala (issues #11, #12)
-- Príbeh nadväzuje na letenky (dwh/flights/10_analyza.sql): "Prima della Scala
-- 7. 12. 2026 - dá sa na ňu ešte kúpiť lístok a čo ponúka La Scala okolo nej?"
-- ----------------------------------------------------------------------------
-- Voľné miesta = seats_by_zone (Σ zóna.avail z XML). Zdrojový available_seats
-- počíta miesto raz za každú tarifu zóny, preto sa v analýze nepoužíva.
-- Voľné miesta sú semi-aditívne: sčítavajú sa cez predstavenia v jednom čase,
-- cez čas sa iba priemerujú. Ceny sú neaditívne (avg / min / max).
-- Výsledky sú pohľady v_ls_q*, export do CSV:
--   docker exec -i t10-dwh-pg psql -U postgres -d ticketlake -c "\copy (SELECT * FROM dwh.v_ls_qa_mesiac_kategoria) TO STDOUT WITH CSV HEADER"
-- ============================================================================
SET search_path TO dwh;

-- Posledné pozorovanie každého predstavenia (stav pri konci zberu alebo pri začiatku predstavenia)
CREATE OR REPLACE VIEW v_ls_last AS
SELECT DISTINCT ON (p.event_id) f.*, p.event_id, p.title, p.category
FROM fact_lascala_snapshot f
JOIN dim_performance p USING (performance_key)
ORDER BY p.event_id, f.scraped_at DESC;

-- Denný priemer za predstavenie (rovnaká váha každého dňa zberu, aj keď behov je za deň 37 – 100)
CREATE OR REPLACE VIEW v_ls_daily AS
SELECT f.scrape_date_key, p.event_id, p.category,
       min(f.perf_date_key)           AS perf_date_key,
       min(f.lead_time_key)           AS lead_time_key,
       avg(f.seats_by_zone)           AS seats,
       avg(f.min_price)               AS min_price,
       avg(f.max_price)               AS max_price,
       bool_and(f.is_sold_out)        AS sold_out_all_day
FROM fact_lascala_snapshot f
JOIN dim_performance p USING (performance_key)
GROUP BY f.scrape_date_key, p.event_id, p.category;

-- A. ROLL-UP / DRILL-DOWN: rok -> mesiac predstavenia -> kategória (stav pri poslednom pozorovaní)
CREATE OR REPLACE VIEW v_ls_qa_mesiac_kategoria AS
SELECT d.year, d.month,
       CASE WHEN GROUPING(d.year) = 1 THEN 'SPOLU'
            WHEN GROUPING(d.month) = 1 THEN 'spolu rok ' || d.year
            WHEN GROUPING(l.category) = 1 THEN 'spolu ' || max(d.month_name)
            ELSE l.category END                                  AS uroven,
       count(*)                                                  AS predstaveni,
       count(*) FILTER (WHERE l.is_sold_out)                     AS vypredanych,
       sum(l.seats_by_zone)                                      AS volnych_miest,
       round(avg(l.min_price), 2)                                AS avg_min_price,
       round(avg(l.max_price), 2)                                AS avg_max_price,
       max(l.max_price)                                          AS max_max_price
FROM v_ls_last l
JOIN dim_date d ON d.date_key = l.perf_date_key
GROUP BY ROLLUP (d.year, d.month, l.category)
ORDER BY d.year NULLS LAST, d.month NULLS LAST, l.category NULLS FIRST;

-- B. DRILL-DOWN v čase predaja: dni do začiatku -> kategória. Pevná kohorta predstavení,
--    ktoré sme sledovali každý deň 0 .. 7 dní pred začiatkom (inak by sa medzi dňami
--    menila skladba predstavení).
CREATE OR REPLACE VIEW v_ls_qb_dni_do_zaciatku AS
WITH cohort AS (
    SELECT event_id
    FROM v_ls_daily
    WHERE lead_time_key BETWEEN 0 AND 7
    GROUP BY event_id
    HAVING count(DISTINCT lead_time_key) = 8
)
SELECT v.category, lt.lead_days,
       count(*)                                        AS predstaveni,
       round(avg(v.seats), 1)                          AS avg_volnych_miest,
       count(*) FILTER (WHERE v.sold_out_all_day)      AS vypredanych,
       round(avg(v.min_price), 2)                      AS avg_min_price
FROM v_ls_daily v
JOIN cohort c USING (event_id)
JOIN dim_lead_time lt ON lt.lead_time_key = v.lead_time_key
WHERE lt.lead_days <= 7
GROUP BY ROLLUP (v.category), lt.lead_days
ORDER BY v.category NULLS LAST, lt.lead_days DESC;

-- C. DRILL-ACROSS cez konformnú dim_date: letenky do Milána (dwh.v_daily z martu leteniek)
--    a predstavenia v La Scale v ten istý deň, 1. - 14. 12. 2026
CREATE OR REPLACE VIEW v_ls_qc_drill_across AS
WITH flights AS (
    SELECT v.departure_date_key AS date_key, round(avg(v.price_eur), 2) AS let_avg_eur,
           round(min(v.min_price_eur), 2) AS let_min_eur
    FROM v_daily v
    GROUP BY v.departure_date_key
), scala AS (
    SELECT l.perf_date_key AS date_key,
           count(*)                                             AS predstaveni,
           string_agg(DISTINCT l.title, '; ')                   AS tituly,
           min(l.min_price)                                     AS scala_min_eur,
           max(l.max_price)                                     AS scala_max_eur,
           sum(l.seats_by_zone)                                 AS volnych_miest,
           count(*) FILTER (WHERE l.is_sold_out)                AS vypredanych
    FROM v_ls_last l
    GROUP BY l.perf_date_key
)
SELECT d.full_date, d.day_name, d.holiday_flag,
       f.let_avg_eur, f.let_min_eur,
       coalesce(s.predstaveni, 0) AS predstaveni, s.tituly, s.scala_min_eur, s.scala_max_eur,
       s.volnych_miest, s.vypredanych
FROM dim_date d
LEFT JOIN flights f ON f.date_key = d.date_key
LEFT JOIN scala s   ON s.date_key = d.date_key
WHERE d.full_date BETWEEN '2026-12-01' AND '2026-12-14'
ORDER BY d.full_date;

-- D. Kontrola simulácie: simulovaný predaj (z available_seats) vs. pokles voľných miest
--    podľa zón, po kategóriách. Poklesy > 300 miest za jeden beh = stiahnutie zóny z predaja.
CREATE OR REPLACE VIEW v_ls_qd_simulacia AS
WITH d AS (
    SELECT p.category, f.simulated_sold_tickets, f.simulated_revenue_eur,
           lag(f.seats_by_zone) OVER w - f.seats_by_zone AS pokles
    FROM fact_lascala_snapshot f
    JOIN dim_performance p USING (performance_key)
    WINDOW w AS (PARTITION BY p.event_id ORDER BY f.scraped_at)
)
SELECT coalesce(category, 'SPOLU')                                   AS kategoria,
       sum(simulated_sold_tickets)                                   AS sim_predanych,
       round(sum(simulated_revenue_eur))                             AS sim_trzba_eur,
       sum(greatest(pokles, 0))                                      AS pokles_miest_zony,
       sum(greatest(pokles, 0)) FILTER (WHERE pokles <= 300)         AS pokles_bez_skokov,
       count(*) FILTER (WHERE pokles > 300)                          AS skokov_nad_300,
       -sum(least(pokles, 0))                                        AS narast_miest
FROM d
GROUP BY ROLLUP (category)
ORDER BY category NULLS LAST;

SELECT * FROM v_ls_qa_mesiac_kategoria;
SELECT * FROM v_ls_qb_dni_do_zaciatku;
SELECT * FROM v_ls_qc_drill_across;
SELECT * FROM v_ls_qd_simulacia;
