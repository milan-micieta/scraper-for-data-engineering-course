-- ============================================================================
-- ETL: staging.flight_prices -> dwh (STAR schéma leteniek). Issue #10.
-- Idempotentné: dimenzie sa dopĺňajú cez ON CONFLICT, fakt sa plní nanovo
-- (full reload v jednej transakcii). Predpoklady:
--   staging.flight_prices  - kópia zdrojovej tabuľky (pozri 03_load_staging_from_dump.sql)
--   staging.ecb_rate       - denné kurzy ECB (00_ecb_rates.sql)
-- ============================================================================
BEGIN;
SET search_path TO dwh;

-- ---------------------------------------------------------------------------
-- T1. Mapovanie surových názvov miest -> IATA (čistenie: Kiwi 'Vienna, AT',
--     Ryanair 'Vienna', cieľový slug 'milan-italy')
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS staging.location_map
(
    raw_label    VARCHAR(100) PRIMARY KEY,
    airport_code CHAR(3) NOT NULL
);
INSERT INTO staging.location_map (raw_label, airport_code)
VALUES ('Vienna, AT', 'VIE'), ('Vienna', 'VIE'),
       ('Budapest, HU', 'BUD'), ('Budapest', 'BUD'),
       ('Bratislava, SK', 'BTS'), ('Bratislava', 'BTS'),
       ('Kosice, SK', 'KSC'), ('Košice, SK', 'KSC'), ('Kosice', 'KSC'),
       ('milan-italy', 'MIL')
ON CONFLICT (raw_label) DO NOTHING;

-- ---------------------------------------------------------------------------
-- D1. dim_date: 2026-01-01 .. 2027-12-31, talianske štátne sviatky
-- ---------------------------------------------------------------------------
INSERT INTO dim_date
SELECT to_char(d, 'YYYYMMDD')::int,
       d::date,
       extract(year FROM d), extract(quarter FROM d), extract(month FROM d),
       trim(to_char(d, 'Month')), extract(week FROM d), extract(day FROM d),
       extract(isodow FROM d), trim(to_char(d, 'Day')),
       extract(isodow FROM d) IN (6, 7),
       h.name IS NOT NULL, h.name
FROM generate_series('2026-01-01'::date, '2027-12-31'::date, interval '1 day') AS d
LEFT JOIN (VALUES ('01-01', 'Capodanno'), ('01-06', 'Epifania'), ('04-25', 'Festa della Liberazione'),
                  ('05-01', 'Festa del Lavoro'), ('06-02', 'Festa della Repubblica'),
                  ('08-15', 'Ferragosto'), ('11-01', 'Ognissanti'), ('12-08', 'Immacolata Concezione'),
                  ('12-25', 'Natale'), ('12-26', 'Santo Stefano')) AS h(md, name)
       ON to_char(d, 'MM-DD') = h.md
ON CONFLICT (date_key) DO NOTHING;
-- pohyblivý sviatok: Veľkonočný pondelok (Pasquetta)
UPDATE dim_date SET holiday_flag = TRUE, holiday_name = 'Lunedì dell''Angelo'
WHERE full_date IN ('2026-04-06', '2027-03-29');

-- ---------------------------------------------------------------------------
-- D2. dim_time_of_day: 1 440 minút
-- ---------------------------------------------------------------------------
INSERT INTO dim_time_of_day
SELECT (h * 100 + m)::smallint, h, m,
       CASE WHEN h < 6 THEN 'noc' WHEN h < 12 THEN 'ráno' WHEN h < 18 THEN 'deň' ELSE 'večer' END
FROM generate_series(0, 23) h, generate_series(0, 59) m
ON CONFLICT (time_key) DO NOTHING;

-- ---------------------------------------------------------------------------
-- D3. dim_lead_time: 0 .. 400 dní
-- ---------------------------------------------------------------------------
INSERT INTO dim_lead_time
SELECT d, d, d / 7,
       CASE WHEN d < 7 THEN '<7 d' WHEN d < 14 THEN '7-14 d' WHEN d < 30 THEN '14-30 d'
            WHEN d <= 60 THEN '30-60 d' ELSE '>60 d' END,
       CASE WHEN d < 7 THEN 1 WHEN d < 14 THEN 2 WHEN d < 30 THEN 3 WHEN d <= 60 THEN 4 ELSE 5 END
FROM generate_series(0, 400) d
ON CONFLICT (lead_time_key) DO NOTHING;

-- ---------------------------------------------------------------------------
-- D4. dim_location, dim_currency, dim_source (statické číselníky)
-- ---------------------------------------------------------------------------
INSERT INTO dim_location (airport_code, airport_name, city, country_code, country)
VALUES ('VIE', 'Vienna International (Schwechat)', 'Vienna', 'AT', 'Austria'),
       ('BUD', 'Budapest Ferenc Liszt International', 'Budapest', 'HU', 'Hungary'),
       ('BTS', 'Bratislava M. R. Štefánik', 'Bratislava', 'SK', 'Slovakia'),
       ('KSC', 'Košice International', 'Košice', 'SK', 'Slovakia'),
       ('MIL', 'Milan (all airports; Ryanair = BGY)', 'Milan', 'IT', 'Italy')
ON CONFLICT (airport_code) DO NOTHING;

INSERT INTO dim_currency (currency_code, currency_name)
VALUES ('EUR', 'Euro'), ('HUF', 'Hungarian forint')
ON CONFLICT (currency_code) DO NOTHING;

INSERT INTO dim_source (source_code, source_name, source_type)
VALUES ('kiwi', 'Kiwi.com', 'agregátor'), ('ryanair', 'Ryanair', 'aerolínia')
ON CONFLICT (source_code) DO UPDATE SET source_name = EXCLUDED.source_name;  -- SCD 1

-- ---------------------------------------------------------------------------
-- F1. Fakt: full reload. Transformácie:
--     - roly dátumu/času z departure_time (miestny čas) a scraped_at (UTC)
--     - lead_days = deň odletu - deň zberu (UTC)
--     - prepočet na EUR posledným kurzom ECB <= deň zberu (LATERAL)
--     - simulated_revenue_eur = sold × price_eur
-- ---------------------------------------------------------------------------
TRUNCATE fact_flight_snapshot RESTART IDENTITY;

INSERT INTO fact_flight_snapshot
(departure_date_key, departure_time_key, scrape_date_key, scrape_time_key,
 origin_location_key, destination_location_key, source_key, currency_key, lead_time_key,
 source_row_id, scraped_at, price, eur_rate, price_eur,
 simulated_sold_tickets, simulated_revenue_eur, simulation_capacity)
SELECT to_char(s.departure_time, 'YYYYMMDD')::int,
       (extract(hour FROM s.departure_time) * 100 + extract(minute FROM s.departure_time))::smallint,
       to_char(s.scraped_at AT TIME ZONE 'UTC', 'YYYYMMDD')::int,
       (extract(hour FROM s.scraped_at AT TIME ZONE 'UTC') * 100
           + extract(minute FROM s.scraped_at AT TIME ZONE 'UTC'))::smallint,
       lo.location_key,
       ld.location_key,
       src.source_key,
       cur.currency_key,
       (s.departure_time::date - (s.scraped_at AT TIME ZONE 'UTC')::date)::smallint,
       s.id,
       s.scraped_at,
       s.price,
       r.rate,
       round(s.price / r.rate, 2),
       s.simulated_sold_tickets,
       round(s.simulated_sold_tickets * s.price / r.rate, 2),
       s.simulation_capacity
FROM staging.flight_prices s
JOIN staging.location_map mo ON mo.raw_label = btrim(s.origin)   -- Ryanair: "Budapest " s medzerou
JOIN dim_location lo ON lo.airport_code = mo.airport_code
JOIN staging.location_map md ON md.raw_label = btrim(s.destination)
JOIN dim_location ld ON ld.airport_code = md.airport_code
JOIN dim_source src ON src.source_code = s.source
JOIN dim_currency cur ON cur.currency_code = coalesce(s.currency, 'EUR')
CROSS JOIN LATERAL (
    SELECT CASE WHEN cur.currency_code = 'EUR' THEN 1::numeric
                ELSE (SELECT e.units_per_eur FROM staging.ecb_rate e
                      WHERE e.currency_code = cur.currency_code
                        AND e.rate_date <= (s.scraped_at AT TIME ZONE 'UTC')::date
                      ORDER BY e.rate_date DESC LIMIT 1) END AS rate
) r;

ANALYZE fact_flight_snapshot;

-- ---------------------------------------------------------------------------
-- QA: kontroly kvality VNÚTRI transakcie, pred COMMIT. Zlyhaná kontrola vyhodí
-- RAISE EXCEPTION -> transakcia sa vráti (ROLLBACK) a v dwh ostanú dáta
-- z posledného úspešného behu; psql -v ON_ERROR_STOP=1 skončí s kódom 3.
-- INNER JOIN na staging.location_map / dim_source / dim_currency nenamapovaný
-- riadok ticho zahodí (tak kedysi zmizlo 61 268 riadkov "Budapest "), preto
-- kontrola 1 porovnáva počty a pri chybe vypíše nenamapované surové hodnoty.
-- ---------------------------------------------------------------------------
DO $qa$
DECLARE
    r      RECORD;
    n_fail INT := 0;
BEGIN
    FOR r IN
        SELECT 'riadky zdroj = fakt' AS kontrola,
               (SELECT count(*) FROM staging.flight_prices) = (SELECT count(*) FROM fact_flight_snapshot) AS ok,
               (SELECT 'stratené joinom: ' || ((SELECT count(*) FROM staging.flight_prices)
                                             - (SELECT count(*) FROM fact_flight_snapshot))
                       || ', nenamapované: ' || coalesce(string_agg(quote_literal(x.v), ', '), '-')
                FROM (SELECT s.origin AS v FROM staging.flight_prices s
                      WHERE NOT EXISTS (SELECT 1 FROM staging.location_map m WHERE m.raw_label = btrim(s.origin))
                      UNION
                      SELECT s.destination FROM staging.flight_prices s
                      WHERE NOT EXISTS (SELECT 1 FROM staging.location_map m WHERE m.raw_label = btrim(s.destination))
                      UNION
                      SELECT 'source=' || s.source FROM staging.flight_prices s
                      WHERE NOT EXISTS (SELECT 1 FROM dim_source d WHERE d.source_code = s.source)
                      UNION
                      SELECT 'currency=' || s.currency FROM staging.flight_prices s
                      WHERE NOT EXISTS (SELECT 1 FROM dim_currency c
                                        WHERE c.currency_code = coalesce(s.currency, 'EUR'))) x) AS detail
        UNION ALL
        SELECT 'suma ceny v pôvodnej mene',
               (SELECT sum(price) FROM staging.flight_prices) = (SELECT sum(price) FROM fact_flight_snapshot), NULL
        UNION ALL
        SELECT 'suma simulovaného predaja',
               (SELECT coalesce(sum(simulated_sold_tickets), 0) FROM staging.flight_prices)
                   = (SELECT coalesce(sum(simulated_sold_tickets), 0) FROM fact_flight_snapshot), NULL
        UNION ALL
        -- chýbajúci kurz je NULL, nie 1: NULL zastaví už NOT NULL na eur_rate, kontrola je druhá poistka
        SELECT 'každá ne-EUR cena má kurz ECB',
               NOT EXISTS (SELECT 1 FROM fact_flight_snapshot f JOIN dim_currency c USING (currency_key)
                           WHERE c.currency_code <> 'EUR' AND (f.eur_rate IS NULL OR f.eur_rate = 1)), NULL
    LOOP
        RAISE NOTICE '% %', rpad(r.kontrola, 32),
            CASE WHEN r.ok THEN 'OK' ELSE 'CHYBA ' || coalesce(r.detail, '') END;
        IF r.ok IS NOT TRUE THEN n_fail := n_fail + 1; END IF;   -- NULL (napr. prázdny zdroj) = chyba
    END LOOP;
    IF n_fail > 0 THEN
        RAISE EXCEPTION 'QA letenky: % kontrol(y) zlyhalo, load sa vracia (ROLLBACK)', n_fail;
    END IF;
END
$qa$;

COMMIT;
