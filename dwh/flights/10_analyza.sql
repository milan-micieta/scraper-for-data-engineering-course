-- ============================================================================
-- Analytické dotazy nad dwh: drill-down / roll-up (issue #12)
-- Príbeh: "7. 12. 2026 otvára La Scala sezónu (Prima, Sant'Ambrogio).
--          Kedy, odkiaľ a u koho kúpiť letenku do Milána?"
-- ----------------------------------------------------------------------------
-- Váženie: pred 13. 10. 15:00 UTC sa scrapovalo ~4× za hodinu, potom 1×.
-- Aby prvý týždeň neprevážil, každá miera sa najprv spriemeruje za
-- (deň zberu × deň odletu × miesto odletu × zdroj) - pohľad v_daily -
-- a až potom agreguje. Každý deň zberu má tak rovnakú váhu.
-- Výsledky sú pohľady v_q*, export do CSV: docs/sprava/tools/export_analyza.sh
-- ============================================================================
SET search_path TO dwh;

CREATE OR REPLACE VIEW v_daily AS
SELECT f.scrape_date_key, f.departure_date_key, f.origin_location_key, f.source_key,
       min(f.lead_time_key)  AS lead_time_key,   -- v rámci dňa zberu konštantné
       avg(f.price_eur)      AS price_eur,
       min(f.price_eur)      AS min_price_eur
FROM fact_flight_snapshot f
GROUP BY 1, 2, 3, 4;

-- A. ROLL-UP: rok -> mesiac odletu (najvyššia úroveň). ROLLUP pridá medzisúčet za rok a celkový súčet.
CREATE OR REPLACE VIEW v_qa_mesiac AS
SELECT d.year, d.month,
       CASE WHEN GROUPING(d.year) = 1 THEN 'SPOLU'
            WHEN GROUPING(d.month) = 1 THEN 'spolu rok ' || d.year
            ELSE max(d.month_name) END AS uroven,
       round(avg(v.price_eur), 2) AS avg_price_eur,
       count(*)                   AS dni_pozorovani
FROM v_daily v
JOIN dim_date d ON d.date_key = v.departure_date_key
GROUP BY ROLLUP (d.year, d.month)
ORDER BY d.year NULLS LAST, d.month NULLS LAST;

-- B. DRILL-DOWN: december -> deň odletu (1. - 14. 12.), s príznakom víkendu a sviatku
CREATE OR REPLACE VIEW v_qb_december_den AS
SELECT d.full_date, d.day_name, d.is_weekend, d.holiday_flag,
       round(avg(v.price_eur), 2)     AS avg_price_eur,
       round(min(v.min_price_eur), 2) AS min_price_eur
FROM v_daily v
JOIN dim_date d ON d.date_key = v.departure_date_key
WHERE d.year = 2026 AND d.month = 12 AND d.day <= 14
GROUP BY d.full_date, d.day_name, d.is_weekend, d.holiday_flag
ORDER BY d.full_date;

-- C. DRILL-DOWN: deň odletu (5. 12. vs 7. 12.) -> mesto odletu -> zdroj; ROLLUP dáva medzisúčty
CREATE OR REPLACE VIEW v_qc_den_mesto_zdroj AS
SELECT d.full_date,
       o.airport_code,
       s.source_name,
       round(avg(v.price_eur), 2)     AS avg_price_eur,
       round(min(v.min_price_eur), 2) AS min_price_eur
FROM v_daily v
JOIN dim_date d     ON d.date_key = v.departure_date_key
JOIN dim_location o ON o.location_key = v.origin_location_key
JOIN dim_source s   ON s.source_key = v.source_key
WHERE d.full_date IN ('2026-12-05', '2026-12-07')
GROUP BY d.full_date, ROLLUP (o.airport_code, s.source_name)
ORDER BY d.full_date, o.airport_code NULLS FIRST, s.source_name NULLS FIRST;

-- D. DRILL-DOWN v čase nákupu: týždne do odletu (pre 5. 12. a 7. 12.); lead_weeks = lead_days / 7 (celé týždne), od_dni / do_dni = rozsah dní v skupine
CREATE OR REPLACE VIEW v_qd_kedy_kupit AS
SELECT d.full_date, l.lead_weeks, min(l.lead_days) AS od_dni, max(l.lead_days) AS do_dni,
       round(avg(v.price_eur), 2)     AS avg_price_eur,
       round(min(v.min_price_eur), 2) AS min_price_eur
FROM v_daily v
JOIN dim_date d      ON d.date_key = v.departure_date_key
JOIN dim_lead_time l ON l.lead_time_key = v.lead_time_key
WHERE d.full_date IN ('2026-12-05', '2026-12-07')
GROUP BY d.full_date, l.lead_weeks
ORDER BY d.full_date, l.lead_weeks DESC;

-- E. ROLL-UP na všeobecné pravidlo (všetky odlety): kôš predstihu × deň v týždni odletu
CREATE OR REPLACE VIEW v_qe_predstih_den_tyzdna AS
SELECT l.bucket_order, l.lead_bucket, d.day_of_week, d.day_name,
       round(avg(v.price_eur), 2) AS avg_price_eur
FROM v_daily v
JOIN dim_lead_time l ON l.lead_time_key = v.lead_time_key
JOIN dim_date d      ON d.date_key = v.departure_date_key
GROUP BY CUBE ((l.bucket_order, l.lead_bucket), (d.day_of_week, d.day_name))
ORDER BY l.bucket_order NULLS LAST, d.day_of_week NULLS LAST;

SELECT * FROM v_qa_mesiac;
SELECT * FROM v_qb_december_den;
SELECT * FROM v_qc_den_mesto_zdroj;
SELECT * FROM v_qd_kedy_kupit;
SELECT * FROM v_qe_predstih_den_tyzdna;
