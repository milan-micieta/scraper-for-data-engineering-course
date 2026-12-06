-- ============================================================================
-- ETL: staging.lascala -> dwh (STAR schéma La Scala). Issue #11.
-- Idempotentné: dim_performance aj fakt sa plnia nanovo (full reload v jednej
-- transakcii), konformné dimenzie sa iba dopĺňajú (ON CONFLICT DO NOTHING).
-- Predpoklady: dwh/flights/01_ddl.sql + 02_etl.sql (konformné dimenzie),
--              dwh/lascala/03_load_staging.sql, dwh/lascala/01_ddl.sql
-- ============================================================================
BEGIN;
SET search_path TO dwh;

-- ---------------------------------------------------------------------------
-- D1. Konformné dimenzie: overenie / doplnenie riadkov, ktoré mart potrebuje
-- ---------------------------------------------------------------------------
INSERT INTO dim_location (airport_code, airport_name, city, country_code, country)
VALUES ('MIL', 'Milan (all airports; Ryanair = BGY)', 'Milan', 'IT', 'Italy')
ON CONFLICT (airport_code) DO NOTHING;
INSERT INTO dim_currency (currency_code, currency_name)
VALUES ('EUR', 'Euro')
ON CONFLICT (currency_code) DO NOTHING;

-- ---------------------------------------------------------------------------
-- D2. dim_performance: SCD 2 na starts_at (gaps-and-islands), SCD 1 na popis
--     Verzia = súvislý úsek snapshotov s rovnakým (starts_at, time_zone).
--     Popisné atribúty (SCD 1) sa berú z posledného snapshotu predstavenia.
-- ---------------------------------------------------------------------------
TRUNCATE fact_lascala_snapshot, dim_performance RESTART IDENTITY;

INSERT INTO dim_performance (event_id, title, category, subscription, booking_url, starts_at, time_zone,
                             valid_from, valid_to, is_current)
WITH s AS (
    SELECT event_id, scraped_at, starts_at, time_zone,
           CASE WHEN (starts_at, time_zone) IS DISTINCT FROM
                     (lag(starts_at) OVER w, lag(time_zone) OVER w) THEN 1 ELSE 0 END AS is_new
    FROM staging.lascala
    WINDOW w AS (PARTITION BY event_id ORDER BY scraped_at)
), v AS (
    SELECT *, sum(is_new) OVER (PARTITION BY event_id ORDER BY scraped_at) AS version_no
    FROM s
), versions AS (
    SELECT event_id, version_no, min(starts_at) AS starts_at, min(time_zone) AS time_zone,
           min(scraped_at) AS valid_from
    FROM v
    GROUP BY event_id, version_no
), latest AS (                                   -- SCD 1 atribúty z posledného snapshotu
    SELECT DISTINCT ON (event_id) event_id, title, category, booking_url,
           (raw_source::jsonb) ->> 'subsDescr' AS subscription
    FROM staging.lascala
    ORDER BY event_id, scraped_at DESC
)
SELECT ve.event_id, l.title, l.category, l.subscription, l.booking_url, ve.starts_at, ve.time_zone,
       ve.valid_from,
       coalesce(lead(ve.valid_from) OVER (PARTITION BY ve.event_id ORDER BY ve.version_no), 'infinity'),
       lead(ve.valid_from) OVER (PARTITION BY ve.event_id ORDER BY ve.version_no) IS NULL
FROM versions ve
JOIN latest l USING (event_id);

-- ---------------------------------------------------------------------------
-- F1. Fakt: full reload. Transformácie:
--     - dátum/čas predstavenia v miestnom čase (Europe/Rome), zber v UTC (ako letenky)
--     - lead_days = deň predstavenia - deň zberu (snapshoty po začiatku -> 0)
--     - verzia dim_performance platná v čase zberu (SCD 2)
--     - seats_by_zone z rozbaleného XML (opravené voľné miesta)
--     - simulated_revenue_eur = sold × simulated_sold_price
-- ---------------------------------------------------------------------------
INSERT INTO fact_lascala_snapshot
(performance_key, perf_date_key, perf_time_key, scrape_date_key, scrape_time_key,
 venue_location_key, currency_key, lead_time_key, source_row_id, scraped_at,
 min_price, max_price, available_seats, seats_by_zone, zones_open, is_sold_out,
 simulated_sold_tickets, simulated_sold_price, simulated_revenue_eur, simulation_capacity)
SELECT p.performance_key,
       to_char(s.starts_at AT TIME ZONE 'Europe/Rome', 'YYYYMMDD')::int,
       (extract(hour FROM s.starts_at AT TIME ZONE 'Europe/Rome') * 100
           + extract(minute FROM s.starts_at AT TIME ZONE 'Europe/Rome'))::smallint,
       to_char(s.scraped_at AT TIME ZONE 'UTC', 'YYYYMMDD')::int,
       (extract(hour FROM s.scraped_at AT TIME ZONE 'UTC') * 100
           + extract(minute FROM s.scraped_at AT TIME ZONE 'UTC'))::smallint,
       loc.location_key,
       cur.currency_key,
       greatest(0, (s.starts_at AT TIME ZONE 'Europe/Rome')::date - (s.scraped_at AT TIME ZONE 'UTC')::date)::smallint,
       s.id,
       s.scraped_at,
       s.min_price,
       s.max_price,
       s.available_seats,
       e.seats_by_zone,
       e.zones_open,
       e.seats_by_zone = 0,
       s.simulated_sold_tickets,
       s.simulated_sold_price,
       round(s.simulated_sold_tickets * s.simulated_sold_price, 2),
       s.simulation_capacity
FROM staging.lascala s
JOIN staging.lascala_snapshot_ext e ON e.source_row_id = s.id
JOIN dim_performance p ON p.event_id = s.event_id
                      AND s.scraped_at >= p.valid_from AND s.scraped_at < p.valid_to
JOIN dim_location loc ON loc.airport_code = 'MIL'
JOIN dim_currency cur ON cur.currency_code = s.currency;

ANALYZE dim_performance;
ANALYZE fact_lascala_snapshot;

-- ---------------------------------------------------------------------------
-- QA: kontroly VNÚTRI transakcie, pred COMMIT. Zlyhanie -> RAISE EXCEPTION ->
-- ROLLBACK (ostane predchádzajúci úspešný load). INNER JOIN na
-- staging.lascala_snapshot_ext a na verziu dim_performance by riadok bez páru
-- ticho zahodil; zachytí to kontrola počtu riadkov.
-- ---------------------------------------------------------------------------
DO $qa$
DECLARE
    r      RECORD;
    n_fail INT := 0;
BEGIN
    FOR r IN
        SELECT 'riadky zdroj = fakt' AS kontrola,
               (SELECT count(*) FROM staging.lascala) = (SELECT count(*) FROM fact_lascala_snapshot) AS ok,
               'zdroj ' || (SELECT count(*) FROM staging.lascala) || ', fakt '
                   || (SELECT count(*) FROM fact_lascala_snapshot)
                   || ', bez XML agregátu ' || (SELECT count(*) FROM staging.lascala s
                                               WHERE NOT EXISTS (SELECT 1 FROM staging.lascala_snapshot_ext e
                                                                 WHERE e.source_row_id = s.id)) AS detail
        UNION ALL
        SELECT 'suma simulovaného predaja',
               (SELECT sum(simulated_sold_tickets) FROM staging.lascala)
                   = (SELECT sum(simulated_sold_tickets) FROM fact_lascala_snapshot), NULL
        UNION ALL
        -- min_price je NULL v prvých 61 behoch: porovnanie súm aj počtu ne-NULL hodnôt
        SELECT 'suma a počet min_price',
               (SELECT (sum(min_price), count(min_price)) FROM staging.lascala)
                   = (SELECT (sum(min_price), count(min_price)) FROM fact_lascala_snapshot), NULL
        UNION ALL
        SELECT 'každé predstavenie má práve 1 aktuálnu verziu',
               (SELECT count(DISTINCT event_id) FROM staging.lascala)
                   = (SELECT count(*) FROM dim_performance WHERE is_current)
               AND NOT EXISTS (SELECT 1 FROM dim_performance GROUP BY event_id
                               HAVING count(*) FILTER (WHERE is_current) <> 1), NULL
    LOOP
        RAISE NOTICE '% %', rpad(r.kontrola, 46),
            CASE WHEN r.ok THEN 'OK' ELSE 'CHYBA ' || coalesce(r.detail, '') END;
        IF r.ok IS NOT TRUE THEN n_fail := n_fail + 1; END IF;
    END LOOP;
    IF n_fail > 0 THEN
        RAISE EXCEPTION 'QA La Scala: % kontrol(y) zlyhalo, load sa vracia (ROLLBACK)', n_fail;
    END IF;
END
$qa$;

COMMIT;

-- Informatívne (nie sú podmienkou loadu): definícia available_seats (kapitola 2.5).
-- Historické riadky majú evpAvailability = Σ zóna.avail × počet taríf (chyba zdroja); scraper
-- po oprave ukladá Σ zóna.avail (každá zóna raz) = seats_by_zone. Riadok zodpovedá jednej
-- z dvoch definícií; podozrivé sú iba riadky, ktoré nesedia ani s jednou.
SET search_path TO dwh;
SELECT 'informatívne: available_seats = Σ zóna.avail × počet taríf (stará definícia)' AS kontrola,
       (SELECT count(*) FROM staging.lascala s JOIN staging.lascala_snapshot_ext e ON e.source_row_id = s.id
        WHERE s.available_seats = e.seats_x_tariffs AND s.available_seats <> e.seats_by_zone)::text AS vysledok
UNION ALL
SELECT 'informatívne: available_seats = Σ zóna.avail (nová definícia, = seats_by_zone)',
       (SELECT count(*) FROM staging.lascala s JOIN staging.lascala_snapshot_ext e ON e.source_row_id = s.id
        WHERE s.available_seats = e.seats_by_zone)::text
UNION ALL
SELECT 'informatívne: available_seats nesedí so žiadnou definíciou',
       (SELECT count(*) FROM staging.lascala s JOIN staging.lascala_snapshot_ext e ON e.source_row_id = s.id
        WHERE s.available_seats NOT IN (e.seats_by_zone, e.seats_x_tariffs))::text;
