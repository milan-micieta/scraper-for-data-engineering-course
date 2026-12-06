-- ============================================================================
-- ETL: staging.team1_* + staging.team2_* + staging.team6_* -> dwh (mart predajov iných tímov).
-- Idempotentné: konformné dimenzie sa iba dopĺňajú (ON CONFLICT DO NOTHING),
-- dimenzie martu a fakty sa plnia nanovo (full reload v jednej transakcii).
-- Predpoklady: dwh/flights/01_ddl.sql + 02_etl.sql (konformné dimenzie, staging.ecb_rate),
--              dwh/team1/, dwh/team2/ a dwh/team6/01_load_staging.sql, dwh/external/01_ddl.sql
-- Prepočet na EUR: EUR = 1, inak posledný kurz ECB <= deň predaja zo staging.ecb_rate.
--   staging.ecb_rate má iba HUF, preto GBP (vstupenky skupiny 6) a neuvedená mena
--   skupiny 1 (XXX) ostávajú v pôvodnej mene a stĺpce *_eur sú NULL.
-- ============================================================================
BEGIN;
SET search_path TO dwh;

-- ---------------------------------------------------------------------------
-- T1. Referenčný číselník letísk (IATA -> mesto, krajina) pre všetky letiská
--     v dátach skupín 1, 2 a 6. Letiská Londýna (Paríža) majú mesto London (Paris) pre roll-up na mesto.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS staging.airport_ref
(
    airport_code CHAR(3) PRIMARY KEY,
    airport_name VARCHAR(100) NOT NULL,
    city         VARCHAR(60)  NOT NULL,
    country_code CHAR(2)      NOT NULL
);
INSERT INTO staging.airport_ref (airport_code, airport_name, city, country_code)
VALUES ('STN', 'London Stansted', 'London', 'GB'), ('LGW', 'London Gatwick', 'London', 'GB'),
       ('LTN', 'London Luton', 'London', 'GB'), ('LHR', 'London Heathrow', 'London', 'GB'),
       ('SEN', 'London Southend', 'London', 'GB'),
       ('EDI', 'Edinburgh', 'Edinburgh', 'GB'), ('GLA', 'Glasgow', 'Glasgow', 'GB'),
       ('BFS', 'Belfast International', 'Belfast', 'GB'), ('NQY', 'Newquay Cornwall', 'Newquay', 'GB'),
       ('DUB', 'Dublin', 'Dublin', 'IE'), ('ORK', 'Cork', 'Cork', 'IE'), ('NOC', 'Ireland West Knock', 'Knock', 'IE'),
       ('SNN', 'Shannon', 'Shannon', 'IE'), ('KIR', 'Kerry', 'Kerry', 'IE'),
       ('AMS', 'Amsterdam Schiphol', 'Amsterdam', 'NL'), ('EIN', 'Eindhoven', 'Eindhoven', 'NL'),
       ('FRA', 'Frankfurt am Main', 'Frankfurt', 'DE'), ('HHN', 'Frankfurt-Hahn', 'Hahn', 'DE'),
       ('NUE', 'Nuremberg', 'Nuremberg', 'DE'), ('BER', 'Berlin Brandenburg', 'Berlin', 'DE'),
       ('FKB', 'Karlsruhe/Baden-Baden', 'Karlsruhe', 'DE'), ('CGN', 'Cologne Bonn', 'Cologne', 'DE'),
       ('FMM', 'Memmingen', 'Memmingen', 'DE'), ('BRE', 'Bremen', 'Bremen', 'DE'), ('HAM', 'Hamburg', 'Hamburg', 'DE'),
       ('FMO', 'Münster Osnabrück', 'Münster', 'DE'), ('LBC', 'Lübeck', 'Lübeck', 'DE'),
       ('VIE', 'Vienna International (Schwechat)', 'Vienna', 'AT'), ('SZG', 'Salzburg', 'Salzburg', 'AT'),
       ('LNZ', 'Linz', 'Linz', 'AT'), ('KLU', 'Klagenfurt', 'Klagenfurt', 'AT'),
       ('PRG', 'Prague Václav Havel', 'Prague', 'CZ'), ('BRQ', 'Brno', 'Brno', 'CZ'), ('OSR', 'Ostrava', 'Ostrava', 'CZ'),
       ('BUD', 'Budapest Ferenc Liszt International', 'Budapest', 'HU'),
       ('BTS', 'Bratislava M. R. Štefánik', 'Bratislava', 'SK'), ('KSC', 'Košice International', 'Košice', 'SK'),
       ('KRK', 'Kraków', 'Kraków', 'PL'), ('WMI', 'Warsaw Modlin', 'Warsaw', 'PL'), ('WRO', 'Wrocław', 'Wrocław', 'PL'),
       ('LUZ', 'Lublin', 'Lublin', 'PL'), ('RZE', 'Rzeszów', 'Rzeszów', 'PL'), ('POZ', 'Poznań', 'Poznań', 'PL'),
       ('GDN', 'Gdańsk', 'Gdańsk', 'PL'), ('BZG', 'Bydgoszcz', 'Bydgoszcz', 'PL'), ('KTW', 'Katowice', 'Katowice', 'PL'),
       ('SZZ', 'Szczecin', 'Szczecin', 'PL'), ('LCJ', 'Łódź', 'Łódź', 'PL'), ('SZY', 'Olsztyn-Mazury', 'Olsztyn', 'PL'),
       ('MXP', 'Milan Malpensa', 'Milan', 'IT'), ('BGY', 'Milan Bergamo', 'Milan', 'IT'),
       ('CIA', 'Rome Ciampino', 'Rome', 'IT'), ('BRI', 'Bari', 'Bari', 'IT'), ('BLQ', 'Bologna', 'Bologna', 'IT'),
       ('PMO', 'Palermo', 'Palermo', 'IT'), ('PSR', 'Pescara', 'Pescara', 'IT'), ('PSA', 'Pisa', 'Pisa', 'IT'),
       ('AOI', 'Ancona', 'Ancona', 'IT'), ('CAG', 'Cagliari', 'Cagliari', 'IT'), ('CTA', 'Catania', 'Catania', 'IT'),
       ('TRN', 'Turin', 'Turin', 'IT'), ('VCE', 'Venice Marco Polo', 'Venice', 'IT'), ('TSF', 'Treviso', 'Treviso', 'IT'),
       ('GOA', 'Genoa', 'Genoa', 'IT'), ('TRS', 'Trieste', 'Trieste', 'IT'), ('PEG', 'Perugia', 'Perugia', 'IT'),
       ('NAP', 'Naples', 'Naples', 'IT'), ('BDS', 'Brindisi', 'Brindisi', 'IT'), ('VRN', 'Verona', 'Verona', 'IT'),
       ('SUF', 'Lamezia Terme', 'Lamezia Terme', 'IT'), ('PMF', 'Parma', 'Parma', 'IT'), ('AHO', 'Alghero', 'Alghero', 'IT'),
       ('RMI', 'Rimini', 'Rimini', 'IT'), ('REG', 'Reggio Calabria', 'Reggio Calabria', 'IT'),
       ('QSR', 'Salerno', 'Salerno', 'IT'), ('OLB', 'Olbia', 'Olbia', 'IT'), ('FRL', 'Forlì', 'Forlì', 'IT'),
       ('MAD', 'Madrid Barajas', 'Madrid', 'ES'), ('AGP', 'Málaga', 'Málaga', 'ES'), ('BCN', 'Barcelona', 'Barcelona', 'ES'),
       ('LPA', 'Gran Canaria', 'Las Palmas', 'ES'), ('ACE', 'Lanzarote', 'Arrecife', 'ES'), ('ALC', 'Alicante', 'Alicante', 'ES'),
       ('PMI', 'Palma de Mallorca', 'Palma', 'ES'), ('SVQ', 'Seville', 'Seville', 'ES'), ('TFS', 'Tenerife South', 'Tenerife', 'ES'),
       ('RMU', 'Murcia', 'Murcia', 'ES'), ('ZAZ', 'Zaragoza', 'Zaragoza', 'ES'), ('VLC', 'Valencia', 'Valencia', 'ES'),
       ('FUE', 'Fuerteventura', 'Fuerteventura', 'ES'), ('SDR', 'Santander', 'Santander', 'ES'), ('GRO', 'Girona', 'Girona', 'ES'),
       ('SCQ', 'Santiago de Compostela', 'Santiago de Compostela', 'ES'), ('REU', 'Reus', 'Reus', 'ES'),
       ('CDT', 'Castellón', 'Castellón', 'ES'), ('IBZ', 'Ibiza', 'Ibiza', 'ES'), ('MAH', 'Menorca', 'Mahón', 'ES'),
       ('LEI', 'Almería', 'Almería', 'ES'),
       ('OPO', 'Porto', 'Porto', 'PT'), ('FAO', 'Faro', 'Faro', 'PT'), ('LIS', 'Lisbon', 'Lisbon', 'PT'), ('FNC', 'Madeira', 'Funchal', 'PT'),
       ('NTE', 'Nantes', 'Nantes', 'FR'), ('MRS', 'Marseille Provence', 'Marseille', 'FR'), ('TLS', 'Toulouse', 'Toulouse', 'FR'),
       ('BIQ', 'Biarritz', 'Biarritz', 'FR'), ('NCE', 'Nice Côte d''Azur', 'Nice', 'FR'), ('LIG', 'Limoges', 'Limoges', 'FR'),
       ('EGC', 'Bergerac', 'Bergerac', 'FR'), ('LDE', 'Tarbes-Lourdes', 'Lourdes', 'FR'), ('PIS', 'Poitiers', 'Poitiers', 'FR'),
       ('LRH', 'La Rochelle', 'La Rochelle', 'FR'), ('CCF', 'Carcassonne', 'Carcassonne', 'FR'), ('BZR', 'Béziers', 'Béziers', 'FR'),
       ('TUF', 'Tours', 'Tours', 'FR'), ('PGF', 'Perpignan', 'Perpignan', 'FR'), ('BVE', 'Brive', 'Brive', 'FR'),
       ('GNB', 'Grenoble Alpes-Isère', 'Grenoble', 'FR'),
       ('BSL', 'EuroAirport Basel-Mulhouse', 'Basel', 'CH'), ('LUX', 'Luxembourg', 'Luxembourg', 'LU'),
       -- skupina 2 (lety do Mníchova); BSZ (Ajet, Aviasales) je chybný kód zdroja -> ostáva neurčené (ZZ)
       ('MUC', 'Munich Franz Josef Strauss', 'Munich', 'DE'), ('DUS', 'Düsseldorf', 'Düsseldorf', 'DE'),
       ('STR', 'Stuttgart', 'Stuttgart', 'DE'), ('CDG', 'Paris Charles de Gaulle', 'Paris', 'FR'),
       ('ORY', 'Paris Orly', 'Paris', 'FR'), ('BVA', 'Paris Beauvais', 'Paris', 'FR'),
       ('SXB', 'Strasbourg', 'Strasbourg', 'FR'), ('LCY', 'London City', 'London', 'GB'),
       ('MAN', 'Manchester', 'Manchester', 'GB'), ('WAW', 'Warsaw Chopin', 'Warsaw', 'PL'),
       ('FCO', 'Rome Fiumicino', 'Rome', 'IT'), ('LIN', 'Milan Linate', 'Milan', 'IT'),
       ('BIO', 'Bilbao', 'Bilbao', 'ES'), ('VGO', 'Vigo', 'Vigo', 'ES'), ('GVA', 'Geneva', 'Geneva', 'CH'),
       ('BGO', 'Bergen', 'Bergen', 'NO'), ('TOS', 'Tromsø', 'Tromsø', 'NO'),
       ('SAW', 'Istanbul Sabiha Gökçen', 'Istanbul', 'TR'), ('AYT', 'Antalya', 'Antalya', 'TR'),
       ('BEG', 'Belgrade Nikola Tesla', 'Belgrade', 'RS'), ('PRN', 'Pristina', 'Pristina', 'XK'),
       ('RMO', 'Chișinău', 'Chișinău', 'MD'), ('KUT', 'Kutaisi', 'Kutaisi', 'GE'), ('TBS', 'Tbilisi', 'Tbilisi', 'GE'),
       ('TUN', 'Tunis-Carthage', 'Tunis', 'TN'), ('HRG', 'Hurghada', 'Hurghada', 'EG'),
       ('SSH', 'Sharm El Sheikh', 'Sharm El Sheikh', 'EG'),
       ('CPH', 'Copenhagen', 'Copenhagen', 'DK'), ('AAR', 'Aarhus', 'Aarhus', 'DK'),
       ('ARN', 'Stockholm Arlanda', 'Stockholm', 'SE'), ('GOT', 'Gothenburg Landvetter', 'Gothenburg', 'SE'),
       ('MMX', 'Malmö', 'Malmö', 'SE'), ('VST', 'Stockholm Västerås', 'Västerås', 'SE'),
       ('OSL', 'Oslo Gardermoen', 'Oslo', 'NO'), ('TRF', 'Sandefjord Torp', 'Sandefjord', 'NO'),
       ('HEL', 'Helsinki-Vantaa', 'Helsinki', 'FI'), ('RVN', 'Rovaniemi', 'Rovaniemi', 'FI'),
       ('TLL', 'Tallinn', 'Tallinn', 'EE'), ('RIX', 'Riga', 'Riga', 'LV'),
       ('VNO', 'Vilnius', 'Vilnius', 'LT'), ('KUN', 'Kaunas', 'Kaunas', 'LT'), ('PLQ', 'Palanga', 'Palanga', 'LT'),
       ('ATH', 'Athens', 'Athens', 'GR'), ('SKG', 'Thessaloniki', 'Thessaloniki', 'GR'), ('RHO', 'Rhodes', 'Rhodes', 'GR'),
       ('CHQ', 'Chania', 'Chania', 'GR'), ('CFU', 'Corfu', 'Corfu', 'GR'), ('KGS', 'Kos', 'Kos', 'GR'),
       ('ZTH', 'Zakynthos', 'Zakynthos', 'GR'), ('JTR', 'Santorini', 'Santorini', 'GR'), ('EFL', 'Kefalonia', 'Kefalonia', 'GR'),
       ('ZAG', 'Zagreb', 'Zagreb', 'HR'), ('DBV', 'Dubrovnik', 'Dubrovnik', 'HR'), ('PUY', 'Pula', 'Pula', 'HR'), ('ZAD', 'Zadar', 'Zadar', 'HR'),
       ('OTP', 'Bucharest Otopeni', 'Bucharest', 'RO'), ('CLJ', 'Cluj-Napoca', 'Cluj-Napoca', 'RO'),
       ('SOF', 'Sofia', 'Sofia', 'BG'), ('PDV', 'Plovdiv', 'Plovdiv', 'BG'), ('BOJ', 'Burgas', 'Burgas', 'BG'),
       ('MLA', 'Malta International', 'Valletta', 'MT'), ('PFO', 'Paphos', 'Paphos', 'CY'),
       ('TIA', 'Tirana', 'Tirana', 'AL'), ('TGD', 'Podgorica', 'Podgorica', 'ME'), ('SJJ', 'Sarajevo', 'Sarajevo', 'BA'),
       ('DLM', 'Dalaman', 'Dalaman', 'TR'), ('BJV', 'Milas-Bodrum', 'Bodrum', 'TR'),
       ('AGA', 'Agadir', 'Agadir', 'MA'), ('RAK', 'Marrakesh Menara', 'Marrakesh', 'MA'), ('RBA', 'Rabat-Salé', 'Rabat', 'MA'),
       ('FEZ', 'Fès-Saïs', 'Fez', 'MA'), ('TNG', 'Tangier', 'Tangier', 'MA'), ('ESU', 'Essaouira', 'Essaouira', 'MA')
ON CONFLICT (airport_code) DO NOTHING;

CREATE TABLE IF NOT EXISTS staging.country_ref
(
    country_code CHAR(2) PRIMARY KEY,
    country      VARCHAR(60) NOT NULL
);
INSERT INTO staging.country_ref
VALUES ('GB', 'United Kingdom'), ('IE', 'Ireland'), ('NL', 'Netherlands'), ('DE', 'Germany'), ('AT', 'Austria'),
       ('CZ', 'Czechia'), ('HU', 'Hungary'), ('SK', 'Slovakia'), ('PL', 'Poland'), ('IT', 'Italy'), ('ES', 'Spain'),
       ('PT', 'Portugal'), ('FR', 'France'), ('CH', 'Switzerland'), ('LU', 'Luxembourg'), ('DK', 'Denmark'),
       ('SE', 'Sweden'), ('NO', 'Norway'), ('FI', 'Finland'), ('EE', 'Estonia'), ('LV', 'Latvia'), ('LT', 'Lithuania'),
       ('GR', 'Greece'), ('HR', 'Croatia'), ('RO', 'Romania'), ('BG', 'Bulgaria'), ('MT', 'Malta'), ('CY', 'Cyprus'),
       ('AL', 'Albania'), ('ME', 'Montenegro'), ('BA', 'Bosnia and Herzegovina'), ('TR', 'Turkey'), ('MA', 'Morocco'),
       ('RS', 'Serbia'), ('XK', 'Kosovo'), ('MD', 'Moldova'), ('GE', 'Georgia'), ('TN', 'Tunisia'), ('EG', 'Egypt'),
       ('ZZ', 'neurčená')
ON CONFLICT (country_code) DO NOTHING;

-- ---------------------------------------------------------------------------
-- D1. Konformné dimenzie: doplnenie letísk a mien (existujúce riadky sa nemenia,
--     VIE/BUD/BTS/KSC z martu leteniek sa zdieľajú). Neznáme letisko dostane ZZ.
-- ---------------------------------------------------------------------------
INSERT INTO dim_location (airport_code, airport_name, city, country_code, country)
SELECT c.code, coalesce(a.airport_name, c.code), coalesce(a.city, c.code),
       coalesce(a.country_code, 'ZZ'), coalesce(cr.country, 'neurčená')
FROM (SELECT origin AS code FROM staging.team6_flight_sale UNION SELECT destination FROM staging.team6_flight_sale
      UNION SELECT origin FROM staging.team1_flight_sale UNION SELECT destination FROM staging.team1_flight_sale
      UNION SELECT origin FROM staging.team2_flight_sale UNION SELECT destination FROM staging.team2_flight_sale) c
LEFT JOIN staging.airport_ref a ON a.airport_code = c.code
LEFT JOIN staging.country_ref cr ON cr.country_code = a.country_code
ORDER BY c.code
ON CONFLICT (airport_code) DO NOTHING;

INSERT INTO dim_currency (currency_code, currency_name)
VALUES ('EUR', 'Euro'), ('GBP', 'Pound sterling'), ('XXX', 'neuvedená (bez poľa currency)')
ON CONFLICT (currency_code) DO NOTHING;

-- ---------------------------------------------------------------------------
-- D2. Dimenzie martu
-- ---------------------------------------------------------------------------
TRUNCATE fact_external_flight_sale, fact_external_theatre_sale, dim_ext_performance, dim_airline RESTART IDENTITY;

INSERT INTO dim_team (team_key, team_code, team_name, flights_channel, theatre_channel, is_own, has_data)
VALUES (1, 'skupina1', 'Skupina 1', 'Kafka flights.sales', 'RabbitMQ theatre.sales.team9', FALSE, TRUE),
       (2, 'skupina2', 'Skupina 2', 'MQTT di/SKUPINA2/flights', 'RabbitMQ reader.team9 + stream', FALSE, TRUE),
       (6, 'skupina6', 'Skupina 6', 'REST (ticket.sold v2)', 'SSE (theatre_ticket.sold)', FALSE, TRUE),
       (9, 'skupina9', 'Skupina 9 (náš tím)', 'PostgreSQL flight_prices', 'PostgreSQL lascala', TRUE, TRUE)
ON CONFLICT (team_key) DO UPDATE                                        -- SCD 1
    SET team_code = EXCLUDED.team_code, team_name = EXCLUDED.team_name,
        flights_channel = EXCLUDED.flights_channel, theatre_channel = EXCLUDED.theatre_channel,
        is_own = EXCLUDED.is_own, has_data = EXCLUDED.has_data;

INSERT INTO dim_airline (airline_code, airline_name)
SELECT c.code, coalesce(n.name, g1.carrier_name, g2.airline_name, c.code)
FROM (SELECT carrier AS code FROM staging.team1_flight_sale UNION SELECT carrier FROM staging.team6_flight_sale
      UNION SELECT carrier FROM staging.team2_flight_sale) c
LEFT JOIN (VALUES ('FR', 'Ryanair'), ('RK', 'Ryanair UK'), ('MW', 'Malta Air'), ('U2', 'easyJet'),
                  ('EC', 'easyJet Europe'), ('W6', 'Wizz Air'), ('W9', 'Wizz Air UK'), ('BA', 'British Airways'),
                  ('LS', 'Jet2'), ('OS', 'Austrian Airlines'), ('BY', 'TUI Airways'), ('QS', 'Smartwings'),
                  ('DE', 'Condor'), ('KL', 'KLM'), ('EI', 'Aer Lingus')) n(code, name) ON n.code = c.code
LEFT JOIN LATERAL (SELECT max(carrier_name) AS carrier_name FROM staging.team1_flight_sale s
                   WHERE s.carrier = c.code) g1 ON TRUE
LEFT JOIN LATERAL (SELECT max(m.airline_name) AS airline_name FROM staging.team2_airline_map m
                   WHERE m.airline_code = c.code) g2 ON TRUE
ORDER BY c.code;

-- predstavenia: popis z posledného predaja (SCD 1)
INSERT INTO dim_ext_performance (team_key, performance_bk, title, venue, starts_at)
SELECT DISTINCT ON (performance_key) 6, performance_key, title, venue,
       perf_date + (raw.doc -> 'payload' ->> 'local_time')::time
FROM staging.team6_theatre_event e
JOIN staging.team6_raw raw ON raw.stream = 'theatre_sse' AND (raw.doc ->> 'event_id')::uuid = e.event_id
WHERE e.event_type = 'theatre_ticket.sold'
ORDER BY performance_key, occurred_at DESC;

INSERT INTO dim_ext_performance (team_key, performance_bk, title, venue, starts_at)
SELECT DISTINCT ON (performance_id) 1, performance_id, title, 'neuvedené', show_start AT TIME ZONE 'UTC'
FROM staging.team1_theatre_sale
ORDER BY performance_id, sold_at DESC;

INSERT INTO dim_ext_performance (team_key, performance_bk, title, venue, starts_at)
SELECT DISTINCT ON (performance_id) 2, performance_id, title, venue, starts_local
FROM staging.team2_theatre_sale
ORDER BY performance_id, sold_at DESC;

-- ---------------------------------------------------------------------------
-- F1. Fakt letenky: UNION oboch tímov v spoločnom tvare, potom lookup kľúčov.
--     lead_days = deň odletu - deň predaja (UTC), ako v marte leteniek.
-- ---------------------------------------------------------------------------
INSERT INTO fact_external_flight_sale
(team_key, sale_date_key, sale_time_key, departure_date_key, departure_time_key,
 origin_location_key, destination_location_key, airline_key, currency_key, lead_time_key,
 event_id, booking_ref, sales_channel, fare_type, sold_at,
 pax, price_per_pax, total_price, eur_rate, price_per_pax_eur, total_price_eur)
WITH s AS (
    SELECT 6 AS team_key, event_id, occurred_at AS sold_at, departure_date AS dep_date, departure_time AS dep_time,
           origin, destination, carrier, currency, booking_id AS booking_ref, flight_source AS sales_channel,
           fare_type, pax, fare_per_pax AS price_per_pax, total
    FROM staging.team6_flight_sale
    UNION ALL
    SELECT 1, event_id, sold_at, (departure_at AT TIME ZONE 'UTC')::date, (departure_at AT TIME ZONE 'UTC')::time,
           origin, destination, carrier, 'XXX', flight_id, NULL, NULL, 1, price, price
    FROM staging.team1_flight_sale
    UNION ALL
    -- skupina 2: 1 správa = 1 letenka; booking_ref = bundle_id (párovanie so vstupenkou), odlet v miestnom čase
    SELECT 2, event_id, sold_at, departure_local::date, departure_local::time,
           origin, destination, carrier, 'EUR', 'bundle-' || bundle_id, source, NULL, 1, price_eur, price_eur
    FROM staging.team2_flight_sale
)
SELECT s.team_key,
       to_char(s.sold_at AT TIME ZONE 'UTC', 'YYYYMMDD')::int,
       (extract(hour FROM s.sold_at AT TIME ZONE 'UTC') * 100 + extract(minute FROM s.sold_at AT TIME ZONE 'UTC'))::smallint,
       to_char(s.dep_date, 'YYYYMMDD')::int,
       (extract(hour FROM s.dep_time) * 100 + extract(minute FROM s.dep_time))::smallint,
       lo.location_key, ld.location_key, al.airline_key, cur.currency_key,
       (s.dep_date - (s.sold_at AT TIME ZONE 'UTC')::date)::smallint,
       s.event_id, s.booking_ref, s.sales_channel, s.fare_type, s.sold_at,
       s.pax, s.price_per_pax, s.total,
       r.rate, round(s.price_per_pax / r.rate, 2), round(s.total / r.rate, 2)
FROM s
JOIN dim_location lo ON lo.airport_code = s.origin
JOIN dim_location ld ON ld.airport_code = s.destination
JOIN dim_airline al  ON al.airline_code = s.carrier
JOIN dim_currency cur ON cur.currency_code = s.currency
CROSS JOIN LATERAL (
    SELECT CASE WHEN cur.currency_code = 'EUR' THEN 1::numeric
                ELSE (SELECT e.units_per_eur FROM staging.ecb_rate e
                      WHERE e.currency_code = cur.currency_code
                        AND e.rate_date <= (s.sold_at AT TIME ZONE 'UTC')::date
                      ORDER BY e.rate_date DESC LIMIT 1) END AS rate
) r;

-- ---------------------------------------------------------------------------
-- F2. Fakt vstupenky: skupina 6 iba udalosti theatre_ticket.sold (performance.*
--     sú zmeny katalógu, nie predaj); skupina 1: 1 správa = 1 vstupenka (predpoklad).
-- ---------------------------------------------------------------------------
INSERT INTO fact_external_theatre_sale
(team_key, sale_date_key, sale_time_key, perf_date_key, performance_key, currency_key, lead_time_key,
 event_id, order_ref, section, sold_at, tickets, price_per_ticket, total_price, eur_rate, total_price_eur)
WITH s AS (
    SELECT 6 AS team_key, e.event_id, e.occurred_at AS sold_at, e.perf_date, e.performance_key AS perf_bk,
           e.currency, raw.doc -> 'payload' ->> 'order_id' AS order_ref, e.section,
           e.tickets, e.price_per_ticket, e.total
    FROM staging.team6_theatre_event e
    JOIN staging.team6_raw raw ON raw.stream = 'theatre_sse' AND (raw.doc ->> 'event_id')::uuid = e.event_id
    WHERE e.event_type = 'theatre_ticket.sold'
    UNION ALL
    SELECT 1, event_id, sold_at, (show_start AT TIME ZONE 'UTC')::date, performance_id,
           'XXX', NULL, NULL, 1, price, price
    FROM staging.team1_theatre_sale
    UNION ALL
    -- skupina 2: 1 správa = 1 miesto; order_ref = bundle_id, section = cenová kategória (1 = najdrahšia)
    SELECT 2, event_id, sold_at, starts_local::date, performance_id,
           'EUR', 'bundle-' || bundle_id, 'kategória ' || category, 1, price_eur, price_eur
    FROM staging.team2_theatre_sale
)
SELECT s.team_key,
       to_char(s.sold_at AT TIME ZONE 'UTC', 'YYYYMMDD')::int,
       (extract(hour FROM s.sold_at AT TIME ZONE 'UTC') * 100 + extract(minute FROM s.sold_at AT TIME ZONE 'UTC'))::smallint,
       to_char(s.perf_date, 'YYYYMMDD')::int,
       p.performance_key, cur.currency_key,
       (s.perf_date - (s.sold_at AT TIME ZONE 'UTC')::date)::smallint,
       s.event_id, s.order_ref, s.section, s.sold_at, s.tickets, s.price_per_ticket, s.total,
       r.rate, round(s.total / r.rate, 2)
FROM s
JOIN dim_ext_performance p ON p.team_key = s.team_key AND p.performance_bk = s.perf_bk
JOIN dim_currency cur ON cur.currency_code = s.currency
CROSS JOIN LATERAL (
    SELECT CASE WHEN cur.currency_code = 'EUR' THEN 1::numeric
                ELSE (SELECT e.units_per_eur FROM staging.ecb_rate e
                      WHERE e.currency_code = cur.currency_code
                        AND e.rate_date <= (s.sold_at AT TIME ZONE 'UTC')::date
                      ORDER BY e.rate_date DESC LIMIT 1) END AS rate
) r;

ANALYZE fact_external_flight_sale;
ANALYZE fact_external_theatre_sale;

-- ---------------------------------------------------------------------------
-- QA: kontroly VNÚTRI transakcie, pred COMMIT (musia vrátiť OK). Zlyhanie ->
-- RAISE EXCEPTION -> ROLLBACK, v dwh ostane posledný úspešný load. INNER JOIN
-- na dimenzie by riadok bez kľúča ticho zahodil; zachytia to kontroly počtov.
-- ---------------------------------------------------------------------------
DO $qa$
DECLARE
    r      RECORD;
    n_fail INT := 0;
BEGIN
    FOR r IN
        SELECT 'letenky: riadky staging = fakt' AS kontrola,
               CASE WHEN (SELECT count(*) FROM staging.team1_flight_sale) + (SELECT count(*) FROM staging.team6_flight_sale)
                       + (SELECT count(*) FROM staging.team2_flight_sale)
                       = (SELECT count(*) FROM fact_external_flight_sale) THEN 'OK' ELSE 'CHYBA' END AS vysledok
        UNION ALL
        SELECT 'letenky: počet za tím (g1, g2, g6)',
               CASE WHEN (SELECT count(*) FROM fact_external_flight_sale WHERE team_key = 1) = (SELECT count(*) FROM staging.team1_flight_sale)
                     AND (SELECT count(*) FROM fact_external_flight_sale WHERE team_key = 6) = (SELECT count(*) FROM staging.team6_flight_sale)
                     AND (SELECT count(*) FROM fact_external_flight_sale WHERE team_key = 2) = (SELECT count(*) FROM staging.team2_flight_sale)
                    THEN 'OK' ELSE 'CHYBA' END
        UNION ALL
        SELECT 'letenky: suma pax a tržby v pôvodnej mene',
               CASE WHEN (SELECT sum(pax) FROM staging.team6_flight_sale) + (SELECT count(*) FROM staging.team1_flight_sale)
                       + (SELECT count(*) FROM staging.team2_flight_sale)
                       = (SELECT sum(pax) FROM fact_external_flight_sale)
                     AND (SELECT sum(total) FROM staging.team6_flight_sale) + (SELECT sum(price) FROM staging.team1_flight_sale)
                       + (SELECT sum(price_eur) FROM staging.team2_flight_sale)
                       = (SELECT sum(total_price) FROM fact_external_flight_sale) THEN 'OK' ELSE 'CHYBA' END
        UNION ALL
        SELECT 'vstupenky: riadky staging = fakt',
               CASE WHEN (SELECT count(*) FROM staging.team1_theatre_sale) + (SELECT count(*) FROM staging.team2_theatre_sale)
                       + (SELECT count(*) FROM staging.team6_theatre_event WHERE event_type = 'theatre_ticket.sold')
                       = (SELECT count(*) FROM fact_external_theatre_sale) THEN 'OK' ELSE 'CHYBA' END
        UNION ALL
        SELECT 'vstupenky: suma vstupeniek',
               CASE WHEN (SELECT sum(tickets) FROM staging.team6_theatre_event WHERE event_type = 'theatre_ticket.sold')
                       + (SELECT count(*) FROM staging.team1_theatre_sale) + (SELECT count(*) FROM staging.team2_theatre_sale)
                       = (SELECT sum(tickets) FROM fact_external_theatre_sale) THEN 'OK' ELSE 'CHYBA' END
        UNION ALL
        SELECT 'skupina 2: každá letenka má vstupenku (bundle)',
               CASE WHEN NOT EXISTS (SELECT 1 FROM fact_external_flight_sale f
                                     WHERE f.team_key = 2 AND NOT EXISTS (
                                         SELECT 1 FROM fact_external_theatre_sale t
                                         WHERE t.team_key = 2 AND t.order_ref = f.booking_ref))
                    THEN 'OK' ELSE 'CHYBA' END
        UNION ALL
        SELECT 'bez duplicitného event_id',
               CASE WHEN (SELECT count(*) - count(DISTINCT event_id) FROM fact_external_flight_sale) = 0
                     AND (SELECT count(*) - count(DISTINCT event_id) FROM fact_external_theatre_sale) = 0
                    THEN 'OK' ELSE 'CHYBA' END
        UNION ALL
        SELECT 'bez osirelých FK (letenky)',
               CASE WHEN NOT EXISTS (
                   SELECT 1 FROM fact_external_flight_sale f
                   LEFT JOIN dim_team t ON t.team_key = f.team_key
                   LEFT JOIN dim_date ds ON ds.date_key = f.sale_date_key
                   LEFT JOIN dim_date dd ON dd.date_key = f.departure_date_key
                   LEFT JOIN dim_location lo ON lo.location_key = f.origin_location_key
                   LEFT JOIN dim_location ld ON ld.location_key = f.destination_location_key
                   LEFT JOIN dim_airline a ON a.airline_key = f.airline_key
                   LEFT JOIN dim_currency c ON c.currency_key = f.currency_key
                   LEFT JOIN dim_lead_time l ON l.lead_time_key = f.lead_time_key
                   WHERE t.team_key IS NULL OR ds.date_key IS NULL OR dd.date_key IS NULL OR lo.location_key IS NULL
                      OR ld.location_key IS NULL OR a.airline_key IS NULL OR c.currency_key IS NULL OR l.lead_time_key IS NULL)
                    THEN 'OK' ELSE 'CHYBA' END
        UNION ALL
        SELECT 'bez osirelých FK (vstupenky)',
               CASE WHEN NOT EXISTS (
                   SELECT 1 FROM fact_external_theatre_sale f
                   LEFT JOIN dim_team t ON t.team_key = f.team_key
                   LEFT JOIN dim_date ds ON ds.date_key = f.sale_date_key
                   LEFT JOIN dim_date dp ON dp.date_key = f.perf_date_key
                   LEFT JOIN dim_ext_performance p ON p.performance_key = f.performance_key
                   LEFT JOIN dim_currency c ON c.currency_key = f.currency_key
                   LEFT JOIN dim_lead_time l ON l.lead_time_key = f.lead_time_key
                   WHERE t.team_key IS NULL OR ds.date_key IS NULL OR dp.date_key IS NULL OR p.performance_key IS NULL
                      OR c.currency_key IS NULL OR l.lead_time_key IS NULL)
                    THEN 'OK' ELSE 'CHYBA' END
        UNION ALL
        SELECT 'každé letisko má mesto a krajinu (okrem BSZ)',
               -- BSZ: chybný kód v dátach skupiny 2 (1 letenka Ajet z Aviasales), zámerne ponechaný ako neurčený
               CASE WHEN NOT EXISTS (SELECT 1 FROM dim_location WHERE country_code = 'ZZ' AND airport_code <> 'BSZ')
                    THEN 'OK' ELSE 'CHYBA' END
        UNION ALL
        SELECT 'EUR riadky: total_price_eur = total_price',
               CASE WHEN NOT EXISTS (SELECT 1 FROM fact_external_flight_sale f JOIN dim_currency c USING (currency_key)
                                     WHERE c.currency_code = 'EUR' AND f.total_price_eur IS DISTINCT FROM f.total_price)
                    THEN 'OK' ELSE 'CHYBA' END
    LOOP
        RAISE NOTICE '% %', rpad(r.kontrola, 50), r.vysledok;
        IF r.vysledok IS DISTINCT FROM 'OK' THEN n_fail := n_fail + 1; END IF;
    END LOOP;
    IF n_fail > 0 THEN
        RAISE EXCEPTION 'QA predaje iných tímov: % kontrol(y) zlyhalo, load sa vracia (ROLLBACK)', n_fail;
    END IF;
END
$qa$;

COMMIT;

SET search_path TO dwh;
-- Informatívne: koľko riadkov ostalo bez prepočtu na EUR (chýba kurz / mena)
SELECT 'letenky' AS fakt, c.currency_code, count(*) AS riadkov, count(f.total_price_eur) AS s_eur
FROM fact_external_flight_sale f JOIN dim_currency c USING (currency_key) GROUP BY c.currency_code
UNION ALL
SELECT 'vstupenky', c.currency_code, count(*), count(f.total_price_eur)
FROM fact_external_theatre_sale f JOIN dim_currency c USING (currency_key) GROUP BY c.currency_code
ORDER BY 1, 2;
