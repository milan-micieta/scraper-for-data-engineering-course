-- ============================================================================
-- Analytické dotazy nad martom predajov iných tímov (dwh/external).
-- Otázka: "Ako sa predávajú letenky a vstupenky u iných tímov a ako to súvisí
--          s cenami, ktoré pozorujeme my (letenky do Milána)?"
-- Ceny skupiny 1 sú bez meny (XXX) a vstupenky skupiny 6 v GBP bez kurzu ECB:
-- priemery v pôvodnej mene sa preto nikdy nemiešajú cez meny (GROUP BY mena / tím).
-- Výsledky sú pohľady v_ext_q*, export do CSV: docs/sprava/tools/export_analyza.sh
-- Predpoklad: dwh/flights/10_analyza.sql (pohľad v_daily pre drill-across).
-- ============================================================================
SET search_path TO dwh;

-- A. ROLL-UP: tím -> mesiac odletu -> aerolínia (ROLLUP pridá medzisúčty za tím a spolu)
CREATE OR REPLACE VIEW v_ext_qa_tim_mesiac_aerolinka AS
SELECT t.team_code,
       d.year, d.month,
       a.airline_code,
       CASE WHEN GROUPING(t.team_code) = 1 THEN 'SPOLU'
            WHEN GROUPING(d.year) = 1 THEN 'spolu ' || t.team_code
            WHEN GROUPING(a.airline_code) = 1 THEN max(d.month_name) || ' ' || d.year
            ELSE max(a.airline_name) END                   AS uroven,
       count(*)                                            AS predajov,
       sum(f.pax)                                          AS leteniek,
       string_agg(DISTINCT c.currency_code, ',')           AS mena,
       CASE WHEN count(DISTINCT c.currency_code) = 1        -- cez rôzne meny sa nepriemeruje
            THEN round(avg(f.price_per_pax), 2) END         AS avg_cena_povodna,
       round(avg(f.price_per_pax_eur), 2)                  AS avg_cena_eur,
       round(avg(f.lead_time_key), 1)                      AS avg_predstih_dni
FROM fact_external_flight_sale f
JOIN dim_team t     ON t.team_key = f.team_key
JOIN dim_date d     ON d.date_key = f.departure_date_key
JOIN dim_airline a  ON a.airline_key = f.airline_key
JOIN dim_currency c ON c.currency_key = f.currency_key
GROUP BY ROLLUP (t.team_code, (d.year, d.month), a.airline_code)
ORDER BY t.team_code NULLS LAST, d.year NULLS LAST, d.month NULLS LAST, predajov DESC;

-- B. DRILL-ACROSS cez konformnú dim_date (rola deň odletu), december 2026:
--    naše pozorované ceny do Milána (v_daily) vs. predaje leteniek iných tímov
--    (skupina 6 do Londýna, skupina 1 bez meny, skupina 2 do Mníchova v EUR).
CREATE OR REPLACE VIEW v_ext_qb_drill_across_december AS
WITH nase AS (
    SELECT v.departure_date_key AS date_key, round(avg(v.price_eur), 2) AS nase_avg_eur,
           round(min(v.min_price_eur), 2) AS nase_min_eur
    FROM v_daily v
    GROUP BY v.departure_date_key
), ext AS (
    SELECT f.departure_date_key AS date_key,
           count(*) FILTER (WHERE f.team_key = 6)                       AS g6_predajov,
           sum(f.pax) FILTER (WHERE f.team_key = 6)                     AS g6_leteniek,
           round(avg(f.price_per_pax_eur) FILTER (WHERE f.team_key = 6), 2) AS g6_avg_eur,
           count(*) FILTER (WHERE f.team_key = 1)                       AS g1_predajov,
           round(avg(f.price_per_pax) FILTER (WHERE f.team_key = 1), 2) AS g1_avg_cena_bez_meny,
           count(*) FILTER (WHERE f.team_key = 2)                       AS g2_predajov,
           round(avg(f.price_per_pax_eur) FILTER (WHERE f.team_key = 2), 2) AS g2_avg_eur
    FROM fact_external_flight_sale f
    GROUP BY f.departure_date_key
)
SELECT d.full_date, d.day_name, d.is_weekend, d.holiday_flag,
       n.nase_avg_eur, n.nase_min_eur,
       coalesce(e.g6_predajov, 0) AS g6_predajov, coalesce(e.g6_leteniek, 0) AS g6_leteniek, e.g6_avg_eur,
       coalesce(e.g1_predajov, 0) AS g1_predajov, e.g1_avg_cena_bez_meny,
       coalesce(e.g2_predajov, 0) AS g2_predajov, e.g2_avg_eur
FROM dim_date d
LEFT JOIN nase n ON n.date_key = d.date_key
LEFT JOIN ext e  ON e.date_key = d.date_key
WHERE d.year = 2026 AND d.month = 12
ORDER BY d.full_date;

-- C. DRILL-ACROSS cez konformnú dim_location (rola miesto odletu): rovnaké letiská odletu
--    (VIE, BUD, BTS, KSC) - my do Milána (pozorovaná ponuka), skupina 6 do Londýna a
--    skupina 2 do Mníchova (predaj). Riadok = letisko, kde máme aspoň jeden cudzí predaj.
CREATE OR REPLACE VIEW v_ext_qc_spolocne_letiska AS
WITH nase AS (
    SELECT v.origin_location_key AS location_key, round(avg(v.price_eur), 2) AS nase_avg_eur,
           round(min(v.min_price_eur), 2) AS nase_min_eur, count(DISTINCT v.departure_date_key) AS nase_dni_odletu
    FROM v_daily v
    GROUP BY v.origin_location_key
), ext AS (
    SELECT f.origin_location_key AS location_key,
           count(*) FILTER (WHERE f.team_key = 6)                            AS g6_predajov,
           sum(f.pax) FILTER (WHERE f.team_key = 6)                          AS g6_leteniek,
           round(avg(f.price_per_pax_eur) FILTER (WHERE f.team_key = 6), 2)  AS g6_avg_eur,
           min(f.price_per_pax_eur) FILTER (WHERE f.team_key = 6)            AS g6_min_eur,
           round(avg(f.lead_time_key) FILTER (WHERE f.team_key = 6), 1)      AS g6_avg_predstih_dni,
           count(*) FILTER (WHERE f.team_key = 2)                            AS g2_predajov,
           round(avg(f.price_per_pax_eur) FILTER (WHERE f.team_key = 2), 2)  AS g2_avg_eur,
           min(f.price_per_pax_eur) FILTER (WHERE f.team_key = 2)            AS g2_min_eur,
           round(avg(f.lead_time_key) FILTER (WHERE f.team_key = 2), 1)      AS g2_avg_predstih_dni
    FROM fact_external_flight_sale f
    WHERE f.team_key IN (2, 6)
    GROUP BY f.origin_location_key
)
SELECT l.airport_code, l.city, l.country,
       n.nase_avg_eur, n.nase_min_eur, n.nase_dni_odletu,
       e.g6_predajov, e.g6_leteniek, e.g6_avg_eur, e.g6_min_eur, e.g6_avg_predstih_dni,
       e.g2_predajov, e.g2_avg_eur, e.g2_min_eur, e.g2_avg_predstih_dni
FROM dim_location l
JOIN nase n ON n.location_key = l.location_key
JOIN ext e  ON e.location_key = l.location_key
ORDER BY e.g6_predajov + e.g2_predajov DESC;

-- D. ROLL-UP vstupenky: tím -> mesiac predstavenia -> titul (v pôvodnej mene tímu)
CREATE OR REPLACE VIEW v_ext_qd_divadlo AS
SELECT t.team_code, d.year, d.month, p.title,
       CASE WHEN GROUPING(t.team_code) = 1 THEN 'SPOLU'
            WHEN GROUPING(d.year) = 1 THEN 'spolu ' || t.team_code
            WHEN GROUPING(p.title) = 1 THEN max(d.month_name) || ' ' || d.year
            ELSE p.title END                               AS uroven,
       count(*)                                            AS predajov,
       sum(f.tickets)                                      AS vstupeniek,
       string_agg(DISTINCT c.currency_code, ',')           AS mena,
       CASE WHEN count(DISTINCT c.currency_code) = 1        -- cez rôzne meny sa nesčítava ani nepriemeruje
            THEN round(sum(f.total_price) / nullif(sum(f.tickets) FILTER (WHERE f.total_price IS NOT NULL), 0), 2)
            END                                            AS avg_cena_vstupenky,
       CASE WHEN count(DISTINCT c.currency_code) = 1 THEN sum(f.total_price) END AS trzba_povodna_mena,
       count(DISTINCT f.performance_key)                   AS predstaveni
FROM fact_external_theatre_sale f
JOIN dim_team t            ON t.team_key = f.team_key
JOIN dim_date d            ON d.date_key = f.perf_date_key
JOIN dim_ext_performance p ON p.performance_key = f.performance_key
JOIN dim_currency c        ON c.currency_key = f.currency_key
GROUP BY ROLLUP (t.team_code, (d.year, d.month), p.title)
ORDER BY t.team_code NULLS LAST, d.year NULLS LAST, d.month NULLS LAST, vstupeniek DESC;

-- E. DRILL-DOWN cez konformnú dim_lead_time: predstih nákupu -> cena (v rámci tímu a meny),
--    porovnanie s naším pravidlom "kedy kúpiť" (8.6)
CREATE OR REPLACE VIEW v_ext_qe_predstih AS
SELECT t.team_code, c.currency_code AS mena, l.bucket_order, l.lead_bucket,
       count(*) AS predajov, sum(f.pax) AS leteniek,
       round(avg(f.price_per_pax), 2) AS avg_cena_povodna,
       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY f.price_per_pax)::numeric, 2) AS median_cena_povodna
FROM fact_external_flight_sale f
JOIN dim_team t      ON t.team_key = f.team_key
JOIN dim_currency c  ON c.currency_key = f.currency_key
JOIN dim_lead_time l ON l.lead_time_key = f.lead_time_key
GROUP BY t.team_code, c.currency_code, l.bucket_order, l.lead_bucket
ORDER BY t.team_code, l.bucket_order;

-- F. DRILL-ACROSS dvoch faktov skupiny 2 cez degenerovanú dimenziu bundle (booking_ref = order_ref):
--    balík letenka do Mníchova + vstupenka Bayerische Staatsoper, roll-up na mesto odletu.
--    Koľko z ceny výletu tvorí let a koľko predstavenie.
CREATE OR REPLACE VIEW v_ext_qf_balik_skupina2 AS
SELECT coalesce(l.city, 'SPOLU')                                   AS odkial,
       count(*)                                                    AS balikov,
       round(avg(f.price_per_pax_eur), 2)                          AS avg_letenka_eur,
       round(avg(t.total_price_eur), 2)                            AS avg_vstupenka_eur,
       round(avg(f.price_per_pax_eur + t.total_price_eur), 2)      AS avg_balik_eur,
       round(100 * sum(t.total_price_eur) / sum(f.price_per_pax_eur + t.total_price_eur), 1) AS podiel_vstupenky_pct,
       round(avg(t.lead_time_key), 1)                              AS avg_predstih_dni
FROM fact_external_flight_sale f
JOIN fact_external_theatre_sale t ON t.team_key = 2 AND t.order_ref = f.booking_ref
JOIN dim_location l ON l.location_key = f.origin_location_key
WHERE f.team_key = 2
GROUP BY ROLLUP (l.city)
HAVING count(*) >= 100 OR GROUPING(l.city) = 1
ORDER BY GROUPING(l.city), balikov DESC;

-- ============================================================================
-- Zjednotené analytické pohľady A - E naprieč VŠETKÝMI tímami (T9 + sk. 1, 2, 6)
-- Spoločný pohľad v_all_flights_daily spája naše pozorované ceny do Milána (v_daily)
-- s predajmi leteniek ostatných tímov (fact_external_flight_sale).
-- Ceny v EUR a bez meny (skupina 1 = XXX) sa nikdy nemiešajú do jedného priemeru.
-- ============================================================================
CREATE OR REPLACE VIEW v_all_flights_daily AS
SELECT 'team9'::text     AS team_code,
       'Miláno'::text    AS destinacia,
       'EUR'::text       AS mena,
       v.departure_date_key,
       v.origin_location_key,
       v.lead_time_key,
       s.source_name     AS zdroj_alebo_tim,
       v.price_eur       AS price_eur,
       v.price_eur       AS price_orig,
       v.min_price_eur   AS min_price_eur
FROM v_daily v
JOIN dim_source s ON s.source_key = v.source_key
UNION ALL
SELECT t.team_code,
       CASE t.team_code WHEN 'skupina2' THEN 'Mníchov' ELSE 'Londýn' END AS destinacia,
       c.currency_code   AS mena,
       f.departure_date_key,
       f.origin_location_key,
       f.lead_time_key,
       t.team_code       AS zdroj_alebo_tim,
       f.price_per_pax_eur AS price_eur,
       f.price_per_pax   AS price_orig,
       f.price_per_pax_eur AS min_price_eur
FROM fact_external_flight_sale f
JOIN dim_team t     ON t.team_key = f.team_key
JOIN dim_currency c ON c.currency_key = f.currency_key;

-- A (všetky tímy): ROLL-UP tím -> rok -> mesiac odletu
CREATE OR REPLACE VIEW v_all_qa_mesiac AS
SELECT a.team_code, a.destinacia, a.mena, d.year, d.month,
       CASE WHEN GROUPING(d.year) = 1 THEN 'spolu ' || a.team_code
            WHEN GROUPING(d.month) = 1 THEN 'spolu rok ' || d.year
            ELSE max(d.month_name) END            AS uroven,
       round(avg(a.price_eur), 2)                 AS avg_price_eur,
       round(avg(a.price_orig), 2)                AS avg_price_orig,
       count(*)                                   AS zaznamov
FROM v_all_flights_daily a
JOIN dim_date d ON d.date_key = a.departure_date_key
GROUP BY a.team_code, a.destinacia, a.mena, ROLLUP (d.year, d.month)
ORDER BY a.team_code, d.year NULLS LAST, d.month NULLS LAST;

-- B (všetky tímy): DRILL-DOWN december 1. - 14. 12. po dňoch vedľa seba
CREATE OR REPLACE VIEW v_all_qb_december_den AS
SELECT d.full_date, d.day_name, d.is_weekend, d.holiday_flag,
       round(avg(a.price_eur) FILTER (WHERE a.team_code = 'team9'), 2)     AS t9_milano_eur,
       round(min(a.min_price_eur) FILTER (WHERE a.team_code = 'team9'), 2) AS t9_min_eur,
       round(avg(a.price_eur) FILTER (WHERE a.team_code = 'skupina6'), 2)  AS g6_londyn_eur,
       round(avg(a.price_eur) FILTER (WHERE a.team_code = 'skupina2'), 2)  AS g2_mnichov_eur,
       round(avg(a.price_orig) FILTER (WHERE a.team_code = 'skupina1'), 2) AS g1_londyn_xxx
FROM v_all_flights_daily a
JOIN dim_date d ON d.date_key = a.departure_date_key
WHERE d.year = 2026 AND d.month = 12 AND d.day <= 14
GROUP BY d.full_date, d.day_name, d.is_weekend, d.holiday_flag
ORDER BY d.full_date;

-- C (všetky EUR tímy na spoločných letiskách): 5. 12. vs 7. 12. -> letisko -> tím/zdroj
CREATE OR REPLACE VIEW v_all_qc_den_mesto_zdroj AS
SELECT d.full_date, o.airport_code, a.team_code, a.destinacia, a.zdroj_alebo_tim,
       round(avg(a.price_eur), 2)     AS avg_price_eur,
       round(min(a.min_price_eur), 2) AS min_price_eur,
       count(*)                       AS zaznamov
FROM v_all_flights_daily a
JOIN dim_date d     ON d.date_key = a.departure_date_key
JOIN dim_location o ON o.location_key = a.origin_location_key
WHERE d.full_date IN ('2026-12-05', '2026-12-07')
  AND o.airport_code IN ('VIE', 'BUD', 'BTS')
  AND a.mena = 'EUR'
GROUP BY d.full_date, o.airport_code, a.team_code, a.destinacia, a.zdroj_alebo_tim
ORDER BY d.full_date, o.airport_code, a.team_code, a.zdroj_alebo_tim;

-- D (všetky tímy): predstih nákupu v týždňoch pre odlety 5. 12. a 7. 12.
CREATE OR REPLACE VIEW v_all_qd_kedy_kupit AS
SELECT a.team_code, a.destinacia, a.mena, d.full_date, l.lead_weeks,
       round(avg(a.price_eur), 2)  AS avg_price_eur,
       round(avg(a.price_orig), 2) AS avg_price_orig,
       count(*)                    AS zaznamov
FROM v_all_flights_daily a
JOIN dim_date d      ON d.date_key = a.departure_date_key
JOIN dim_lead_time l ON l.lead_time_key = a.lead_time_key
WHERE d.full_date IN ('2026-12-05', '2026-12-07')
GROUP BY a.team_code, a.destinacia, a.mena, d.full_date, l.lead_weeks
ORDER BY a.team_code, d.full_date, l.lead_weeks DESC;

-- E (všetky tímy): kôš predstihu × deň v týždni (CUBE v rámci každého tímu a meny)
CREATE OR REPLACE VIEW v_all_qe_predstih_den_tyzdna AS
SELECT a.team_code, a.destinacia, a.mena,
       l.bucket_order, l.lead_bucket, d.day_of_week, d.day_name,
       round(avg(a.price_eur), 2)  AS avg_price_eur,
       round(avg(a.price_orig), 2) AS avg_price_orig,
       count(*)                    AS zaznamov
FROM v_all_flights_daily a
JOIN dim_lead_time l ON l.lead_time_key = a.lead_time_key
JOIN dim_date d      ON d.date_key = a.departure_date_key
GROUP BY a.team_code, a.destinacia, a.mena, CUBE ((l.bucket_order, l.lead_bucket), (d.day_of_week, d.day_name))
ORDER BY a.team_code, l.bucket_order NULLS LAST, d.day_of_week NULLS LAST;

-- G (všetky tímy): cena letenky pred odletom (kôš predstihu) × deň s predstavením vs. bez predstavenia.
-- Počty predajov cudzích tímov sú generované, preto porovnávame iba cenu letenky a reálne termíny predstavení.
CREATE OR REPLACE VIEW v_all_qg_cena_predstavenia_predstih AS
WITH perf_days AS (
    SELECT 'team9'::text AS team_code, perf_date_key AS date_key
    FROM fact_lascala_snapshot GROUP BY 1, 2
    UNION
    SELECT t.team_code, f.perf_date_key
    FROM fact_external_theatre_sale f
    JOIN dim_team t ON t.team_key = f.team_key
    GROUP BY 1, 2
)
SELECT a.team_code, a.destinacia, a.mena,
       l.bucket_order, l.lead_bucket,
       CASE WHEN GROUPING(l.bucket_order) = 1 THEN 'SPOLU' ELSE l.lead_bucket END AS uroven,
       count(DISTINCT a.departure_date_key) FILTER (WHERE p.date_key IS NOT NULL) AS dni_s_predstavenim,
       round(avg(a.price_orig) FILTER (WHERE p.date_key IS NOT NULL), 2)          AS cena_s_predstavenim,
       count(DISTINCT a.departure_date_key) FILTER (WHERE p.date_key IS NULL)     AS dni_bez_predstavenia,
       round(avg(a.price_orig) FILTER (WHERE p.date_key IS NULL), 2)              AS cena_bez_predstavenia,
       round(
           avg(a.price_orig) FILTER (WHERE p.date_key IS NOT NULL)
           - avg(a.price_orig) FILTER (WHERE p.date_key IS NULL), 2
       )                                                                          AS rozdiel_s_minus_bez
FROM v_all_flights_daily a
JOIN dim_lead_time l ON l.lead_time_key = a.lead_time_key
LEFT JOIN perf_days p ON p.team_code = a.team_code AND p.date_key = a.departure_date_key
GROUP BY a.team_code, a.destinacia, a.mena, ROLLUP ((l.bucket_order, l.lead_bucket))
ORDER BY a.team_code, l.bucket_order NULLS LAST;

SELECT * FROM v_ext_qa_tim_mesiac_aerolinka WHERE airline_code IS NULL;
SELECT * FROM v_ext_qb_drill_across_december;
SELECT * FROM v_ext_qc_spolocne_letiska;
SELECT * FROM v_ext_qd_divadlo WHERE title IS NULL;
SELECT * FROM v_ext_qe_predstih;
SELECT * FROM v_ext_qf_balik_skupina2;
SELECT * FROM v_all_qa_mesiac WHERE month IS NOT NULL;
SELECT * FROM v_all_qb_december_den;
SELECT * FROM v_all_qc_den_mesto_zdroj;
