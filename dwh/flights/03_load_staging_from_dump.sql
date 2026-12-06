-- ============================================================================
-- Staging z dumpu (lokálne prostredie bez produkčnej DB). Issue #10.
-- V produkcii sa staging.flight_prices plní kópiou tabuľky public.flight_prices.
-- Poradie spustenia:
--   1. sql_optimalizacia/00_schema.sql + 01_data.sql   (schéma tut, 351 913 riadkov)
--   2. dwh/flights/03_load_staging_from_dump.sql        (tento súbor)
--   3. dwh/flights/00_ecb_rates.sql                     (kurzy ECB)
--   4. dwh/flights/01_ddl.sql                           (STAR schéma)
--   5. dwh/flights/02_etl.sql                           (ETL + kontroly)
-- ============================================================================
CREATE SCHEMA IF NOT EXISTS staging;
DROP TABLE IF EXISTS staging.flight_prices;
CREATE TABLE staging.flight_prices AS
SELECT id, origin, destination, departure_time, price, currency, source, scraped_at,
       simulated_sold_tickets, simulation_capacity, simulation_seed, simulation_method
FROM tut.flight_prices;
ALTER TABLE staging.flight_prices ADD PRIMARY KEY (id);
ANALYZE staging.flight_prices;
