-- =====================================================================
-- 00_schema.sql  –  Schéma pre tutoriál: Heuristická optimalizácia SQL
-- Tím T10 (Mičieta, Michaleková, Mikolaj)
-- ---------------------------------------------------------------------
-- Jediná tabuľka flight_prices: snapshoty cien leteniek do Milána.
-- Scraper každé 2 minúty stiahne ponuky z Kiwi a Ryanair a každú ponuku
-- uloží ako nový riadok (let + cena + čas scrapu) -> história ceny v čase.
-- Vytvárame aj oba indexy, ktoré mala tabuľka v našom projekte, aby
-- tutoriál optimalizoval dotazy v reálnych podmienkach.
-- =====================================================================
DROP SCHEMA IF EXISTS tut CASCADE;
CREATE SCHEMA tut;
SET search_path TO tut;

CREATE TABLE flight_prices (
    id                     bigserial PRIMARY KEY,
    origin                 varchar(100)   NOT NULL,   -- 'Vienna, AT' (Kiwi) / 'Vienna' (Ryanair)
    destination            varchar(100)   NOT NULL,   -- 'milan-italy'
    departure_time         timestamp      NOT NULL,   -- miestny čas odletu
    price                  numeric(12,2)  NOT NULL,
    currency               varchar(10),
    source                 varchar(20),               -- 'kiwi' | 'ryanair'
    scraped_at             timestamptz    NOT NULL,   -- čas scrapu (UTC)
    simulated_sold_tickets int,                       -- simulovaný predaj; NULL pri starších riadkoch
    simulation_capacity    int,
    simulation_seed        varchar(255),
    simulation_method      varchar(255)
);

-- indexy z nášho projektu: vyhľadanie letov podľa cieľa a času odletu, a podľa času scrapu
CREATE INDEX idx_flight_prices_route      ON flight_prices (destination, departure_time, scraped_at);
CREATE INDEX idx_flight_prices_scraped_at ON flight_prices (scraped_at);
