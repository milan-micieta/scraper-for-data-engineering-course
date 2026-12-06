# 7. Dátový sklad: STAR schéma a ETL (letenky, La Scala, predaje iných tímov)

Biznisový návrh (informačný balíček, bus matica, SCD) je v
`INFORMACNY_BALICEK.md`. Tu je jeho fyzická implementácia a ETL. Skripty sú v `dwh/flights/`, `dwh/lascala/` (7.3) a `dwh/external/` (7.4).

## 7.1 STAR schéma `dwh`

```mermaid
erDiagram
    fact_flight_snapshot }o--|| dim_date : "departure_date_key / scrape_date_key"
    fact_flight_snapshot }o--|| dim_time_of_day : "departure_time_key / scrape_time_key"
    fact_flight_snapshot }o--|| dim_location : "origin / destination"
    fact_flight_snapshot }o--|| dim_source : source_key
    fact_flight_snapshot }o--|| dim_currency : currency_key
    fact_flight_snapshot }o--|| dim_lead_time : lead_time_key
    fact_flight_snapshot {
        bigint flight_fact_id PK
        int departure_date_key FK
        smallint departure_time_key FK
        int scrape_date_key FK
        smallint scrape_time_key FK
        smallint origin_location_key FK
        smallint destination_location_key FK
        smallint source_key FK
        smallint currency_key FK
        smallint lead_time_key FK
        bigint source_row_id "degenerovaná, lineage"
        timestamptz scraped_at
        numeric price "neaditívna"
        numeric eur_rate
        numeric price_eur "neaditívna"
        int simulated_sold_tickets "aditívna"
        numeric simulated_revenue_eur "aditívna"
        int simulation_capacity "neaditívna"
    }
    dim_date { int date_key PK "YYYYMMDD"
        date full_date
        smallint year
        smallint quarter
        smallint month
        smallint iso_week
        smallint day_of_week
        boolean is_weekend
        boolean holiday_flag }
    dim_time_of_day { smallint time_key PK "HHMM"
        smallint hour
        smallint minute
        varchar day_part }
    dim_location { smallint location_key PK
        char airport_code "IATA"
        varchar city
        varchar country }
    dim_source { smallint source_key PK
        varchar source_code "BK"
        varchar source_type }
    dim_currency { smallint currency_key PK
        char currency_code }
    dim_lead_time { smallint lead_time_key PK
        smallint lead_days
        smallint lead_weeks
        varchar lead_bucket }
```

| Tabuľka | Riadkov | Typ | SCD |
|---|---|---|---|
| `fact_flight_snapshot` | 351 913 | periodický snapshot | — |
| `dim_date` | 730 (2026–2027) | konformná, role odlet / zber | 0 |
| `dim_time_of_day` | 1 440 | konformná, role odlet / zber | 0 |
| `dim_location` | 5 (VIE, BUD, BTS, KSC, MIL) po načítaní leteniek; **167** po načítaní martu iných tímov (7.4) | konformná, role odkiaľ / kam (+ miesto konania La Scala) | 0 |
| `dim_lead_time` | 401 (0–400 dní), 5 košov | konformná | 0 |
| `dim_currency` | 2 (EUR, HUF) po načítaní leteniek; **4** po 7.4 (+ GBP, XXX) | konformná | 0 |
| `dim_source` | 2 | martu | 1 |

Počty v tabuľke sú stav po kroku letenky. Konformné dimenzie sa ďalšími martmi iba rozširujú
(`ON CONFLICT DO NOTHING`), kľúče pôvodných 5 lokalít a 2 mien sa nemenia, takže fakty leteniek ostávajú platné.

**Grain:** 1 riadok faktu = 1 riadok `flight_prices` = najlacnejšia priama ponuka zdroja pre miesto odletu a
deň odletu v jednom behu scrapera.

**Fyzický návrh faktu (výňatok z `dwh/flights/01_ddl.sql`):**

```sql
CREATE TABLE fact_flight_snapshot (
    flight_fact_id      BIGSERIAL PRIMARY KEY,
    departure_date_key  INTEGER  NOT NULL REFERENCES dim_date (date_key),
    origin_location_key SMALLINT NOT NULL REFERENCES dim_location (location_key),
    source_key          SMALLINT NOT NULL REFERENCES dim_source (source_key),
    -- ... ďalších 5 FK (čas odletu, dátum a čas zberu, cieľ, mena, predstih)
    source_row_id       BIGINT   NOT NULL UNIQUE,        -- flight_prices.id, lineage
    price NUMERIC(12,2) NOT NULL CHECK (price >= 0),  eur_rate NUMERIC(12,4) NOT NULL, ...);
CREATE INDEX ix_ffs_departure_date ON fact_flight_snapshot (departure_date_key);
CREATE INDEX ix_ffs_scrape_date    ON fact_flight_snapshot (scrape_date_key);
CREATE INDEX ix_ffs_origin         ON fact_flight_snapshot (origin_location_key);
CREATE INDEX ix_ffs_destination    ON fact_flight_snapshot (destination_location_key);
CREATE INDEX ix_ffs_source         ON fact_flight_snapshot (source_key);
CREATE INDEX ix_ffs_lead_time      ON fact_flight_snapshot (lead_time_key);
```

- **Cudzie kľúče sú deklarované** (9 FK), takže sklad nedovolí fakt bez dimenzie. Cena: pri full reloade
  ich kontrolujú riadkové triggery (`EXPLAIN ANALYZE` insertu 351 913 riadkov, 6. 12. 2026: insert + indexy 17 s,
  FK triggery spolu 61 s z 79 s). Pri väčšom objeme by sa FK pred loadom vypli (`NOT VALID` /
  `DISABLE TRIGGER`) a overili raz po loade; pri tomto objeme sme uprednostnili jednoduchosť a istotu.
- **Jednostĺpcové indexy na FK, žiadny zložený.** Analytické dotazy (kapitola 8) filtrujú vždy po inej
  kombinácii dimenzií (deň odletu; deň odletu + letisko; predstih + deň v týždni). Zložený index
  `(a, b, c)` pomôže iba dotazom s filtrom na jeho prefix, kým jednostĺpcové indexy planner vie skombinovať
  cez `BitmapAnd`. Selektívny filter na deň odletu použije `Bitmap Index Scan` na `ix_ffs_departure_date`
  (kapitola 9, plán P3); roll-upy cez väčšinu faktu (68 MB) idú aj tak `Seq Scan` + `Hash Join`, kde by
  zložený index nepomohol a iba by spomaľoval load.
  `source_row_id UNIQUE` je zároveň index pre lineage a pre budúci inkrementálny load (7.5).

**Hierarchie pre drill-down / roll-up:**
- `dim_date`: rok → štvrťrok → mesiac → týždeň → deň;
- `dim_location`: krajina → mesto → letisko;
- `dim_lead_time`: kôš → týždne → dni;
- `dim_time_of_day`: časť dňa → hodina → minúta.

**Odchýlky od informačného balíčka (zdôvodnené dátami):**
- pribudla miera `price_eur` a `eur_rate`, lebo Ryanair z Budapešti vracia HUF (kapitola 1.5);
- `simulated_revenue` je v EUR, aby sa dala sčítať cez všetky meny;
- `remaining_capacity` / `occupancy_pct` sa neukladajú, lebo generátor nevynucuje kapacitu (kapitola 3.1);
- `dim_location` je na úrovni mesta (`MIL` = všetky letiská Milána), pretože Kiwi vracia iba slug mesta.

## 7.2 ETL

| Krok | Skript | Čo robí |
|---|---|---|
| E | `03_load_staging_from_dump.sql` | kópia zdroja do `staging.flight_prices` (v produkcii z `public.flight_prices`) |
| E | `00_ecb_rates.sql` | 47 denných kurzov HUF/EUR z ECB (`eurofxref-hist.zip`) do `staging.ecb_rate` |
| T | `02_etl.sql` T1 | mapovacia tabuľka `staging.location_map`: surový názov → IATA, s `btrim` (Ryanair `"Budapest "`) |
| L | `02_etl.sql` D1–D4 | generovanie dimenzií (`generate_series`), `ON CONFLICT DO NOTHING` (SCD 0) / `DO UPDATE` (SCD 1) |
| T+L | `02_etl.sql` F1 | fakt: full reload v transakcii; odvodenie kľúčov (`YYYYMMDD`, `HHMM`), `lead_days`, prepočet na EUR posledným kurzom ECB ≤ deň zberu (`LATERAL`), `simulated_revenue_eur` |
| QA | `02_etl.sql` | pred `COMMIT`, `RAISE EXCEPTION` pri chybe (7.5): počet riadkov zdroj = fakt (s výpisom nenamapovaných hodnôt), suma cien v pôvodnej mene, suma predaja, každá ne-EUR cena má kurz |

Typ: **ETL** (transformácie v SQL vnútri Postgresu, medzi schémami `staging` a `dwh`). Spustenie po poradí
`03 → 00 → 01 → 02`; `02_etl.sql` nad 351 913 riadkami trvá lokálne (Docker, Postgres 16) 1 min 31 s,
z toho ~61 s kontrola cudzích kľúčov (7.1).

**Výsledok kontrol (6. 12. 2026):** všetky 4 kontroly `OK`.

| Zdroj | Miesto | Mena | Riadkov | Priem. cena (pôvodná) | Priem. cena EUR |
|---|---|---|---|---|---|
| Kiwi | BTS | EUR | 63 504 | 49,33 | 49,33 |
| Kiwi | BUD | EUR | 82 858 | 44,97 | 44,97 |
| Kiwi | VIE | EUR | 82 871 | 50,82 | 50,82 |
| Ryanair | BUD | HUF | 61 268 | 20 963,07 | **57,46** |
| Ryanair | VIE | EUR | 61 412 | 57,43 | 57,43 |

Bez prepočtu by bol „priemer Ryanair“ 10 480 namiesto 57 EUR.

## 7.3 La Scala

Mart je implementovaný v `dwh/lascala/` a načítaný z CSV exportu produkčnej tabuľky `lascala`
(kapitola 2). Je v tej istej schéme `dwh` ako letenky, aby fyzicky zdieľal konformné dimenzie.
Pôvodne spomínaný `star_schema_etl.sql` v repozitári neexistuje; DDL je nové podľa `INFORMACNY_BALICEK.md`.

```mermaid
erDiagram
    fact_lascala_snapshot }o--|| dim_performance : performance_key
    fact_lascala_snapshot }o--|| dim_date : "perf_date_key / scrape_date_key"
    fact_lascala_snapshot }o--|| dim_time_of_day : "perf_time_key / scrape_time_key"
    fact_lascala_snapshot }o--|| dim_location : "venue_location_key (MIL)"
    fact_lascala_snapshot }o--|| dim_currency : currency_key
    fact_lascala_snapshot }o--|| dim_lead_time : lead_time_key
    fact_lascala_snapshot {
        bigint lascala_fact_id PK
        bigint source_row_id "degenerovaná, lineage"
        timestamptz scraped_at
        numeric min_price "neaditívna, NULL v 61 behoch"
        numeric max_price "neaditívna"
        int available_seats "zdroj, semi-aditívna"
        int seats_by_zone "opravená, semi-aditívna"
        smallint zones_open "semi-aditívna"
        boolean is_sold_out
        int simulated_sold_tickets "aditívna, syntetická"
        numeric simulated_sold_price "neaditívna, syntetická"
        numeric simulated_revenue_eur "aditívna, syntetická"
        int simulation_capacity "metadáta"
    }
    dim_performance { int performance_key PK
        varchar event_id "BK"
        text title "SCD 1"
        varchar category "SCD 1"
        varchar subscription "SCD 1"
        text booking_url "SCD 1"
        timestamptz starts_at "SCD 2"
        varchar time_zone "SCD 2"
        timestamptz valid_from
        timestamptz valid_to
        boolean is_current }
```

**Grain:** 1 riadok faktu = 1 riadok `lascala` = jedno predstavenie (`event_id`) pozorované v jednom behu scrapera.

| Tabuľka | Riadkov | Typ | SCD |
|---|---|---|---|
| `fact_lascala_snapshot` | 134 882 | periodický snapshot | — |
| `dim_performance` | 93 (92 predstavení + 1 verzia) | martu, hierarchia kategória → titul → predstavenie | 1 (popis) + 2 (`starts_at`) |
| `dim_date`, `dim_time_of_day`, `dim_lead_time`, `dim_currency`, `dim_location` | zdieľané (7.1) | konformné; dátum v roliach predstavenie / zber, lokalita = MIL | 0 |

- **SCD 2 na `starts_at`** podľa informačného balíčka: verzia je súvislý úsek snapshotov s rovnakým termínom
  (gaps-and-islands cez `lag` / `sum() OVER`). V dátach sa to stalo raz: predstavenie 19119 (31. 12.) sa 3. 11.
  presunulo z 18:00 na 17:00, takže má dve verzie a fakty pred zmenou ukazujú na starú. Popisné atribúty sú
  SCD 1 (berú sa z posledného snapshotu).
- **Dátum predstavenia** je miestny (Europe/Rome), **dátum zberu** v UTC ako pri letenkách. `lead_days` =
  deň predstavenia − deň zberu; 30 snapshotov po začiatku predstavenia dostane 0.
- **Odchýlky od balíčka (zdôvodnené dátami, kapitola 2.5):** pribudli `seats_by_zone`, `zones_open` a
  `is_sold_out`, lebo zdrojový `available_seats` nadhodnocuje voľné miesta (počíta každú tarifu). Pôvodná miera
  ostáva kvôli lineage a kontrole simulácie. `subscription` (abonentný cyklus `subsDescr`) je z `raw_source`.
- Ceny sú už v EUR, `dim_currency` má jediný použitý riadok; prepočet kurzom nie je potrebný.

**ETL La Scala:**

| Krok | Skript | Čo robí |
|---|---|---|
| E | `03_load_staging.sql` | `\copy ... FROM PROGRAM` všetkých CSV part-súborov raw zóny `datalake/raw/lascala/snapshots/` → `staging.lascala` (134 882 riadkov; useknutý posledný záznam exportu odfiltroval ingest do karantény, kapitola 6.5) |
| T | `03_load_staging.sql` | rozbalenie `raw_source` → XML `evpTicketPrices` cez `xpath` → `staging.lascala_zone` (1 616 056 riadkov snapshot × zóna) a agregát `staging.lascala_snapshot_ext` (voľné miesta podľa zón, otvorené zóny) |
| L | `01_ddl.sql` | `dim_performance`, `fact_lascala_snapshot` (bez `DROP SCHEMA`, konformné dimenzie ostávajú) |
| T+L | `02_etl.sql` | full reload v transakcii: SCD 2 verzie `dim_performance`, fakt s join na verziu platnú v čase zberu, `simulated_revenue_eur` |
| QA | `02_etl.sql` | pred `COMMIT`, `RAISE EXCEPTION` pri chybe (7.5): počet riadkov, suma simulovaného predaja, suma a počet `min_price`, práve 1 aktuálna verzia na predstavenie |

Spustenie po letenkách: `03 → 01 → 02 → 10`. Lokálne (Docker, Postgres 16): načítanie CSV a rozbalenie XML
~5 min (5. 12. 2026), `02_etl.sql` 37 s (6. 12. 2026). **Výsledok kontrol: všetky 4 `OK`.** Informatívne kontroly (nie sú podmienkou
loadu) zaraďujú každý riadok k jednej z dvoch definícií `available_seats`: 27 579 riadkov má starú hodnotu zdroja
`Σ zóna.avail × počet taríf` (chyba zdroja), 107 293 riadkov sa rovná `Σ zóna.avail` = `seats_by_zone`
(jedna tarifa alebo 0 voľných miest, kde sú obe definície zhodné) a 10 nesedí so žiadnou. Scraper po oprave
(`src/main/python/la_scala.py`) ukladá `available_seats` = súčet `avail` za každú zónu raz, teda rovnako ako
`seats_by_zone`; nové riadky preto padnú do druhej skupiny a historické si ponechávajú pôvodnú hodnotu.

Pozor: `dwh/flights/01_ddl.sql` robí `DROP SCHEMA dwh CASCADE`, po ňom treba mart La Scala znova vytvoriť.

## 7.4 Predaje iných tímov

Učiteľ požaduje, aby dáta prijaté od ostatných tímov boli v data lake-u aj v dátovom sklade. Raw súbory
(kapitola 5, 6.3) sa najprv načítajú do `staging` a odtiaľ do tretieho martu v tej istej schéme `dwh`
(`dwh/external/`). Mart obsahuje všetky tri skupiny: 1, 2 a 6 (skupina 2 od 6. 12. 2026, kapitola 5.6).

```mermaid
erDiagram
    fact_external_flight_sale }o--|| dim_team : team_key
    fact_external_flight_sale }o--|| dim_date : "sale_date_key / departure_date_key"
    fact_external_flight_sale }o--|| dim_time_of_day : "sale_time_key / departure_time_key"
    fact_external_flight_sale }o--|| dim_location : "origin / destination"
    fact_external_flight_sale }o--|| dim_airline : airline_key
    fact_external_flight_sale }o--|| dim_currency : currency_key
    fact_external_flight_sale }o--|| dim_lead_time : lead_time_key
    fact_external_theatre_sale }o--|| dim_team : team_key
    fact_external_theatre_sale }o--|| dim_date : "sale_date_key / perf_date_key"
    fact_external_theatre_sale }o--|| dim_time_of_day : sale_time_key
    fact_external_theatre_sale }o--|| dim_ext_performance : performance_key
    fact_external_theatre_sale }o--|| dim_currency : currency_key
    fact_external_theatre_sale }o--|| dim_lead_time : lead_time_key
    dim_ext_performance }o--|| dim_team : team_key
    fact_external_flight_sale {
        bigint ext_flight_sale_id PK
        uuid event_id "degenerovaná, UNIQUE s tímom"
        varchar booking_ref "g6 booking_id, g1 flight_id"
        varchar sales_channel "g6 ryanair, google_flights"
        smallint pax "aditívna"
        numeric price_per_pax "pôvodná mena, neaditívna"
        numeric total_price "aditívna v rámci meny"
        numeric eur_rate "NULL = bez kurzu"
        numeric price_per_pax_eur "neaditívna"
        numeric total_price_eur "aditívna"
    }
    fact_external_theatre_sale {
        bigint ext_theatre_sale_id PK
        uuid event_id "degenerovaná"
        varchar order_ref
        varchar section
        smallint tickets "aditívna"
        numeric price_per_ticket "pôvodná mena"
        numeric total_price "aditívna v rámci meny"
        numeric total_price_eur "NULL pri GBP a XXX"
    }
    dim_team { smallint team_key PK "číslo skupiny"
        varchar team_code "BK"
        varchar flights_channel
        varchar theatre_channel
        boolean is_own
        boolean has_data }
    dim_airline { smallint airline_key PK
        varchar airline_code "IATA, BK"
        varchar airline_name }
    dim_ext_performance { int performance_key PK
        smallint team_key FK
        varchar performance_bk "BK spolu s tímom"
        text title
        varchar venue
        timestamp starts_at }
```

**Grain:** `fact_external_flight_sale` = 1 predaj letenky iného tímu (1 `event_id`; skupina 6 udalosť
`ticket.sold`, skupina 1 správa z `flights.sales`, skupina 2 správa z `di/SKUPINA2/flights`);
`fact_external_theatre_sale` = 1 predaj vstupeniek (skupina 6 iba `theatre_ticket.sold`, zmeny katalógu
`performance.*` nie sú predaj; skupina 1 správa z `theatre.sales.team9`; skupina 2 správa z `di.SKUPINA2.theatre`,
1 miesto).
Ide o transakčné fakty, na rozdiel od periodických snapshotov našich martov.

| Tabuľka | Riadkov | Typ | SCD |
|---|---|---|---|
| `fact_external_flight_sale` | 135 857 (skupina 1: 31 948, skupina 2: 8 410, skupina 6: 95 499; spolu 216 783 leteniek) | transakčný fakt | — |
| `fact_external_theatre_sale` | 25 948 (skupina 1: 544, skupina 2: 8 410, skupina 6: 16 994; spolu 46 332 vstupeniek) | transakčný fakt | — |
| `dim_team` | 4 (skupiny 1, 2, 6, 9) | martu | 1 |
| `dim_airline` | 44 | martu | 1 |
| `dim_ext_performance` | 281 (skupina 1: 90, skupina 2: 124, skupina 6: 67) | martu, miesto konania → titul → predstavenie | 1 |
| `dim_location` | 195 (5 pôvodných + 190 letísk) | konformná, role odkiaľ / kam | 0 |
| `dim_currency` | 4 (pribudli `GBP`, `XXX`) | konformná | 0 |
| `dim_date`, `dim_time_of_day`, `dim_lead_time` | zdieľané (7.1) | konformné; dátum v roliach predaj / odlet / predstavenie | 0 |

- **Konformné dimenzie:** `dim_date` (role deň predaja, deň odletu, deň predstavenia) umožňuje drill-across
  s martom leteniek aj La Scaly; `dim_location` sa rozšírila o 190 letísk (hierarchia krajina → mesto → letisko,
  londýnske STN, LGW, LTN, LHR, SEN a LCY majú mesto *London*, parížske CDG, ORY a BVA mesto *Paris*). Riadky VIE,
  BUD, BTS a KSC sú spoločné s naším martom. Jediné letisko bez mesta je `BSZ` (chybný kód v dátach skupiny 2).
  `lead_days` = deň odletu (predstavenia) − deň predaja v UTC, rovnako ako pri snapshotoch.
- **Mena:** skupina 6 posiela letenky v EUR (`price_per_pax_eur` = pôvodná cena), vstupenky v GBP; skupina 2
  letenky aj vstupenky v EUR (`eur_rate` = 1). Skupina 1
  menu neuvádza (kapitola 5.4), preto dostala technický kód ISO 4217 `XXX`. `staging.ecb_rate` obsahuje iba HUF,
  kurz GBP nemáme, takže pri GBP aj `XXX` sú `eur_rate` a stĺpce `*_eur` `NULL` a ceny ostávajú v pôvodnej mene.
  Analýzy preto priemerujú ceny iba v rámci jednej meny. Ide o **známe obmedzenie** (7.5), nie o chybu ETL:
  kurzy v `00_ecb_rates.sql` sme pri tvorbe martu leteniek vybrali iba pre HUF a zdrojový `eurofxref-hist.zip`
  sme si neodložili do data lake-u.
- **Predpoklady:** skupina 1 neposiela počet kusov, 1 správa = 1 letenka / 1 vstupenka (`pax`, `tickets` = 1);
  miesto konania vstupeniek skupiny 1 je `neuvedené`; 18 bezplatných predajov (`0.0` / `null`) má cenu 0 alebo `NULL`.
  Čas odletu skupiny 1 je z `departure_at` (UTC), pri skupine 6 miestny čas `departure_time`.
- **Skupina 2:** 1 správa = 1 letenka / 1 miesto. `event_id` nie je UUID (`flight-8700`), preto
  `event_id = md5('skupina2/' || event_id)::uuid` (deterministické, rovnaké pri každom reloade), pôvodné ID ostáva
  v `staging.team2_*.source_event_id`. Kód aerolinky je z `flight_number` (`LH 1677` → `LH`), pri 2 099 letenkách bez
  čísla letu z názvu prvého dopravcu cez `staging.team2_airline_map` (37 názvov → IATA, codeshare „Austrian Airlines,
  Lufthansa“ → `OS`); všetkých 8 410 leteniek má kód. `booking_ref` letenky aj `order_ref` vstupenky = `bundle-<bundle_id>`,
  takže sa dajú spojiť (drill-across dvoch faktov, 8.9 F). Odlet a začiatok predstavenia sú v miestnom čase,
  `section` = cenová kategória.

**ETL predajov iných tímov:**

| Krok | Skript | Čo robí |
|---|---|---|
| E | `dwh/team6/01_load_staging.sql` | `COPY ... FROM PROGRAM 'cat .../dt=*/part-*.jsonl'` (raw zóna data lake-u) → `staging.team6_raw` (jsonb 1:1) → `team6_flight_sale` (95 499), `team6_theatre_event` (17 163, z toho 16 994 predajov), deduplikácia podľa `event_id` |
| E | `dwh/team1/01_load_staging.sql` | rovnako pre skupinu 1: `staging.team1_raw` → `team1_flight_sale` (31 948), `team1_theatre_sale` (544) |
| E | `dwh/team2/01_load_staging.sql` | skupina 2: `staging.team2_raw` (16 820) → `team2_flight_sale` (8 410), `team2_theatre_sale` (8 410); mapovanie dopravcov, UUID z `event_id` |
| L | `dwh/external/01_ddl.sql` | `dim_team`, `dim_airline`, `dim_ext_performance` a 2 fakty (`DROP TABLE` iba vlastných tabuliek) |
| T+L | `dwh/external/02_etl.sql` | číselníky `staging.airport_ref` a `staging.country_ref`, doplnenie `dim_location` a `dim_currency` (`ON CONFLICT DO NOTHING`), full reload dimenzií martu a faktov v transakcii: `UNION ALL` oboch tímov do spoločného tvaru, lookup kľúčov, prepočet kurzom ECB (`LATERAL`) |
| QA | `dwh/external/02_etl.sql` | 11 kontrol (nižšie) pred `COMMIT` s `RAISE EXCEPTION` (7.5) a informatívny prehľad riadkov bez prepočtu na EUR |
| T+L (alt.) | `dwh/external/03_etl_incremental.sql` | inkrementálna varianta (7.5): bez `TRUNCATE`, iba nové `event_id`; nie je v štandardnom behu |

Loadery čítajú všetky part-súbory datasetu z raw zóny data lake-u (`datalake/raw/skupina6/flight_sales/`,
`skupina6/theatre_events/`, `skupina1/…`, `skupina2/flight_sales/`, `skupina2/theatre_sales/`, kapitola 6). Súbory číta server
Postgresu, preto ich `dwh/replay_from_lake.sh` najprv skopíruje do kontajnera (`docker cp` do `t10-dwh-pg:/tmp/lake/`)
a každé načítanie zapíše do `staging.load_log` (dataset, part-súbory, riadky z raw, riadky v stagingu).

**Výsledok kontrol (6. 12. 2026): všetkých 11 `OK`** – počet riadkov staging = fakt (spolu aj za každý tím),
suma `pax` a tržieb v pôvodnej mene, počet a suma vstupeniek, každá letenka skupiny 2 má vstupenku s rovnakým
`bundle_id`, žiadny duplicitný `event_id`, žiadny osirelý cudzí kľúč (explicitný `LEFT JOIN` na všetky dimenzie),
každé letisko má mesto a krajinu (`ZZ` iba známy chybný kód `BSZ`), pri EUR `total_price_eur = total_price`. Bez prepočtu na EUR ostalo 31 948 leteniek (`XXX`) a 17 538 predajov vstupeniek
(16 994 GBP, 544 `XXX`). Druhé spustenie `02_etl.sql` dáva rovnaké počty (idempotencia). Lokálne trvá načítanie
stagingu oboch tímov ~15 s a `02_etl.sql` 42 s (6. 12. 2026).

## 7.5 Prevádzka ETL: poradie, full reload vs. inkrement, ošetrenie chýb

### 7.5.1 Poradie spustenia a závislosti

Časy sú merané lokálne (Docker, Postgres 16) 6. 12. 2026, okrem načítania La Scaly a stagingu tímov (5.–6. 12.).

| # | Skript | Číta | Zapisuje | Trvanie | Opakovateľný |
|---|---|---|---|---|---|
| 1 | `dwh/flights/03_load_staging_from_dump.sql` | `tut.flight_prices` (v produkcii `public.flight_prices`) | `staging.flight_prices` (`DROP` + `CREATE`) | 3,5 s | áno |
| 2 | `dwh/flights/00_ecb_rates.sql` | hodnoty v skripte (ECB) | `staging.ecb_rate` (`DROP` + `CREATE`) | 0,5 s | áno |
| 3 | `dwh/flights/01_ddl.sql` | – | **`DROP SCHEMA dwh CASCADE`**, tabuľky martu leteniek | iba DDL | áno, ale **maže všetky marty a pohľady** |
| 4 | `dwh/flights/02_etl.sql` | `staging.flight_prices`, `staging.ecb_rate` | `staging.location_map`, konformné dimenzie, `dim_source`, `fact_flight_snapshot` | 1 min 31 s | áno |
| 5 | `dwh/flights/10_analyza.sql` | `dwh` | `v_daily`, `v_q*` (`CREATE OR REPLACE VIEW`) | 1,1 s | áno |
| 6 | `dwh/lascala/03_load_staging.sql` | raw `lascala/snapshots` (v kontajneri) | `staging.lascala`, `lascala_zone`, `lascala_snapshot_ext`; `load_log` (append) | ~5 min | áno |
| 7 | `dwh/lascala/01_ddl.sql` | – | `dim_performance`, `fact_lascala_snapshot` (`DROP TABLE … CASCADE` zmaže aj `v_ls_*`) | iba DDL | áno |
| 8 | `dwh/lascala/02_etl.sql` | `staging.lascala*`, konformné dimenzie | `dim_performance`, `fact_lascala_snapshot` | 37 s | áno |
| 9 | `dwh/lascala/10_analyza.sql` | `dwh` | `v_ls_*` | 1,4 s | áno |
| 10 | `dwh/team6/01_load_staging.sql`, `dwh/team1/01_load_staging.sql` | raw `skupina6/*`, `skupina1/*` | `staging.team6_*`, `staging.team1_*`; `load_log` (append) | ~15 s | áno |
| 11 | `dwh/external/01_ddl.sql` | – | dimenzie a fakty martu (`DROP TABLE … CASCADE` zmaže aj `v_ext_*`) | iba DDL | áno |
| 12 | `dwh/external/02_etl.sql` | `staging.team*`, `staging.ecb_rate`, konformné dimenzie | `airport_ref`, `country_ref`, nové riadky `dim_location` / `dim_currency`, dimenzie a fakty martu | 42 s | áno |
| 13 | `dwh/external/10_analyza.sql` | `dwh` vrátane `v_daily` (krok 5) | `v_ext_*` | 1,6 s | áno |

- Kroky 10–13 (s `--lascala` aj 6–9) robí `bash dwh/replay_from_lake.sh`; staging tímov sa obnovuje po každom
  `scripts/datalake.py ingest`. Schéma `staging` sa nikdy nemaže, iba jej tabuľky.
- **`dwh/flights/01_ddl.sql` je jediný krok, ktorý zasahuje mimo vlastného martu:** `DROP SCHEMA dwh CASCADE`
  zmaže aj marty La Scala a iných tímov a všetky pohľady. Po ňom treba prejsť celé poradie 4 → 13 (letenky,
  potom `bash dwh/replay_from_lake.sh --lascala`). Pri bežnom obnovení dát stačí spustiť iba `02_etl.sql`:
  `TRUNCATE` pohľady nemaže, takže kroky 5, 9 a 13 netreba opakovať.
- Poradie 4 → 8 → 12 je povinné: La Scala a mart tímov dopĺňajú konformné dimenzie, ktoré vytvorí krok 4,
  a mart tímov berie kurzy z `staging.ecb_rate` (krok 2).

### 7.5.2 Prečo full reload a ako by vyzeral inkrement

Všetky tri `02_etl.sql` robia **full reload**: `TRUNCATE … RESTART IDENTITY` faktu (a dimenzií martu) a nové
naplnenie zo stagingu v jednej transakcii. Pri súčasnom objeme je to vedomá voľba:

| Mart | Riadkov faktu | Veľkosť faktu (s indexmi) | `02_etl.sql` |
|---|---|---|---|
| letenky | 351 913 | 68 MB | 1 min 31 s |
| La Scala | 134 882 | 26 MB | 37 s |
| iné tímy | 135 857 + 25 948 | 34 MB (letenky) | 42 s |

- Zber je uzavretý (letenky 6. 10. – 11. 11., La Scala 13. 10. – 3. 11.) a dáta tímov prichádzajú dávkovo
  (replay raw zóny), takže ETL beží zriedka a všetky tri marty sa obnovia za necelé 3 min.
- Full reload je deterministický: z rovnakej raw zóny vždy vznikne rovnaký obsah skladu, kontroly porovnávajú
  celý staging s celým faktom a opravu transformácie (napr. `btrim` pri `"Budapest "`) netreba spätne
  aplikovať na staré riadky.
- **Cena:** surrogate kľúče sa pri každom behu prečíslujú. `flight_fact_id`, `performance_key` (La Scala) či
  `dim_ext_performance.performance_key` môžu po ďalšom behu ukazovať na iný riadok (`INSERT … SELECT` nemá
  `ORDER BY`). V sklade to nevadí, lebo fakty sa plnia v tej istej transakcii a pohľady `v_*` sa odkazujú na
  business kľúče a atribúty, ale externý konzument si surrogate kľúč uložiť nemôže. SCD 2 história sa navyše
  zakaždým prepočíta zo snapshotov; keby staging stratil staré snapshoty, stratili by sa aj staré verzie.

**Inkrementálny návrh** (pri raste objemu alebo priebežnom zbere):

| Mart | Čo je nové | Load faktu | Dimenzie |
|---|---|---|---|
| letenky | `staging.flight_prices.id > max(fact.source_row_id)` (watermark; `id` je sekvencia zdroja) | `INSERT … WHERE s.id > :wm ON CONFLICT (source_row_id) DO NOTHING` | SCD 0/1 ako dnes (`ON CONFLICT`); pri dátume po 2027 rozšíriť `dim_date` |
| La Scala | `staging.lascala.id > max(fact.source_row_id)` | rovnako | **SCD 2 merge** (nižšie), kľúče existujúcich verzií sa nemenia |
| iné tímy | `event_id`, ktoré ešte nie je vo fakte | `NOT EXISTS` + `ON CONFLICT (team_key, event_id) DO NOTHING` | upsert podľa BK (`airline_code`, `(team_key, performance_bk)`) |

Pri iných tímoch watermark na `sold_at` zámerne nepoužívame: udalosti chodia neusporiadane (SSE, Kafka, REST
v dávkach) a `WHERE sold_at > max(sold_at)` by oneskorenú udalosť stratil. Kľúč `(team_key, event_id)` je
unikátny (UUID producenta), preto je anti-join presný. Pri snapshotoch je `id` monotónne a watermark stačí;
riziko predstavujú iba transakcie zdroja, ktoré pridelia `id` a commitnú neskôr. Preto by sa watermark bral
s prekryvom (napr. `max(id)` z predposledného behu) a duplicity by zachytil `ON CONFLICT (source_row_id)`
(`UNIQUE` index už existuje, 7.1).

**SCD 2 merge pre `dim_performance` (náčrt, nie je v produkčnom behu):**

```sql
-- n = prvý nový snapshot každého predstavenia v dávke
-- 1) uzavrieť aktuálnu verziu, ak nový snapshot má iný termín
UPDATE dwh.dim_performance p SET valid_to = n.scraped_at, is_current = FALSE
FROM (SELECT DISTINCT ON (event_id) event_id, scraped_at, starts_at, time_zone
      FROM staging.lascala WHERE id > :wm ORDER BY event_id, scraped_at) n
WHERE p.event_id = n.event_id AND p.is_current
  AND (p.starts_at, p.time_zone) IS DISTINCT FROM (n.starts_at, n.time_zone);
-- 2) nová verzia pre uzavreté aj úplne nové predstavenia (nový performance_key, staré ostávajú)
INSERT INTO dwh.dim_performance (event_id, title, category, booking_url,
                                 starts_at, time_zone, valid_from, valid_to, is_current)
SELECT n.event_id, n.title, n.category, n.booking_url, n.starts_at, n.time_zone,
       n.scraped_at, 'infinity', TRUE
FROM (SELECT DISTINCT ON (event_id) * FROM staging.lascala WHERE id > :wm ORDER BY event_id, scraped_at) n
WHERE NOT EXISTS (SELECT 1 FROM dwh.dim_performance p WHERE p.event_id = n.event_id AND p.is_current);
-- 3) SCD 1: prepísať title, category, subscription, booking_url vo všetkých verziách
-- 4) fakty nových snapshotov: join na verziu platnú v scraped_at (ako v 02_etl.sql)
```

Náčrt predpokladá najviac jednu zmenu termínu na predstavenie v dávke (za celý zber bola jedna, 7.3).
Všeobecne by sa na novú dávku použil ten istý gaps-and-islands ako v `02_etl.sql`, nadviazaný na aktuálnu verziu.
`:wm` musí byť `max(fact_lascala_snapshot.source_row_id)`, teda dávka obsahuje iba ešte nenačítané snapshoty.
Náčrt sme overili v transakcii s `ROLLBACK` (`psql -v wm=…`): 2 nové snapshoty (predstavenie 19017 s termínom
posunutým o 30 min, 19119 bez zmeny) dali `UPDATE 1` a `INSERT 1`; 19017 má dve verzie s nadväzujúcim
`valid_to` = `valid_from`, existujúce `performance_key` sa nezmenili.

**Overená implementácia pre mart iných tímov:** `dwh/external/03_etl_incremental.sql` (alternatíva k `02_etl.sql`,
nie je súčasťou `replay_from_lake.sh`). Fakty iba dopĺňa (`NOT EXISTS` + `ON CONFLICT (team_key, event_id)
DO NOTHING`), dimenzie upsertuje podľa BK s `WHERE … IS DISTINCT FROM` (žiadne prázdne prepisy), kľúče
`dim_ext_performance` a `dim_airline` sa nemenia. Overenie 6. 12. 2026 po full loade:

| Beh | Situácia | Vložené letenky / vstupenky | Faktov letenky / vstupenky | `max(ext_flight_sale_id)` | Trvanie |
|---|---|---|---|---|---|
| 1 | nič nové | 0 / 0 | 127 447 / 17 538 | 127 447 | 2,5 s |
| – | simulácia novej dávky: `DELETE` predajov od 1. 12. | – | 105 240 / 15 956 | 127 447 | – |
| 2 | nová dávka | 22 207 / 1 582 | 127 447 / 17 538 | 149 654 | 9,4 s |
| 3 | opakovanie | 0 / 0 | 127 447 / 17 538 | 149 654 | 2,4 s |

Odtlačok (md5) kľúčov `dim_ext_performance` a `dim_airline` bol vo všetkých behoch rovnaký. Prvá verzia skriptu
mala iba `ON CONFLICT DO NOTHING` a `max(ext_flight_sale_id)` po troch behoch vyskočil na 382 339: Postgres
volá `nextval()` aj pre riadky, ktoré konflikt zahodí. Anti-join `NOT EXISTS` to odstránil (nové id pokračujú
od 127 448). Po ukážke sme mart obnovili štandardným `02_etl.sql`.
Po doplnení skupiny 2 (6. 12.) sme inkrement overili znova: nad úplným martom vložil 0 / 0 riadkov, po zmazaní
faktov skupiny 2 vložil 8 410 / 8 410 a 124 predstavení v `dim_ext_performance` si ponechalo svoje kľúče.

### 7.5.3 Ošetrenie chýb a kontroly kvality

Kontroly kvality bežia vo všetkých troch `02_etl.sql` **vnútri transakcie pred `COMMIT`** v bloku
`DO $qa$ … $qa$`. Každá kontrola vypíše `NOTICE` (`OK` / `CHYBA` s detailom); ak niektorá zlyhá,
`RAISE EXCEPTION` transakciu zruší. Fakt aj dimenzie martu ostanú v stave po poslednom úspešnom behu
(aj `TRUNCATE … RESTART IDENTITY` je v Postgrese transakčný) a `psql -v ON_ERROR_STOP=1` skončí
s kódom 3, takže `replay_from_lake.sh` (`set -e`) ďalej nepokračuje.

```sql
    IF n_fail > 0 THEN
        RAISE EXCEPTION 'QA letenky: % kontrol(y) zlyhalo, load sa vracia (ROLLBACK)', n_fail;
    END IF;
END
$qa$;
COMMIT;
```

Pôvodná verzia mala kontroly až za `COMMIT` a iba vypisovala `CHYBA`, chybný load by teda ostal v sklade.
Opravili sme aj dve slabiny:

- **Kontrola kurzu** testovala iba `eur_rate = 1`. Chýbajúci kurz je však `NULL` a `NULL = 1` nie je pravda,
  kontrola by prešla. Teraz `eur_rate IS NULL OR eur_rate = 1`. Prvou bariérou je aj tak `NOT NULL` na
  `fact_flight_snapshot.eur_rate`, ktorý by insert bez kurzu zastavil; kontrola je druhá poistka.
- **Tiché straty v `INNER JOIN`.** Fakt leteniek sa joinuje na `staging.location_map`, `dim_source` a
  `dim_currency`; riadok s neznámym názvom mesta by zmizol bez chyby (takto sa pred zavedením `btrim` stratilo
  61 268 riadkov Ryanair `"Budapest "`). Zvažovali sme `LEFT JOIN` a člen „neznáme“ (kľúč −1). Zvolili sme
  menej rizikovú zmenu: **join ostáva, ale kontrola `zdroj = fakt` je fatálna** a pri chybe vypíše počet
  stratených riadkov a nenamapované surové hodnoty. Člen −1 by riadok zachoval, no snapshot bez mesta je pre
  analýzy (cena podľa letiska) nepoužiteľný, ticho by skresľoval priemery „za všetky letiská“ a menil by
  existujúce pohľady; oprava chýbajúceho mapovania je jeden riadok v `location_map`. Rovnako fatálne sú
  kontroly počtov v La Scale (join na XML agregát a verziu SCD 2) a v marte tímov (join na letiská,
  aerolínie, predstavenia).

**Ukážka (6. 12. 2026):** do `staging.flight_prices` sme vložili 1 riadok s `origin = 'Wien'` (chýba
v `location_map`) a spustili `dwh/flights/02_etl.sql`:

```
NOTICE:  riadky zdroj = fakt              CHYBA stratené joinom: 1, nenamapované: 'Wien'
NOTICE:  suma ceny v pôvodnej mene        CHYBA
NOTICE:  suma simulovaného predaja        OK
NOTICE:  každá ne-EUR cena má kurz ECB    OK
ERROR:  QA letenky: 2 kontrol(y) zlyhalo, load sa vracia (ROLLBACK)
```

`psql` skončil s kódom 3; `fact_flight_snapshot` mal po behu stále 351 913 riadkov, `max(flight_fact_id)`
351 913 a rovnakú sumu cien ako pred behom. Testovací riadok sme potom zo stagingu zmazali a všetky tri
`02_etl.sql` znovu prešli so všetkými kontrolami `OK` a nezmenenými počtami (351 913, 134 882, 127 447 / 17 538).

### 7.5.4 Známe obmedzenie: vstupenky skupiny 6 v GBP

16 994 predajov vstupeniek skupiny 6 je v GBP a nemá prepočet na EUR, lebo `staging.ecb_rate` obsahuje iba HUF
(47 kurzov, 25. 9. – 30. 11. 2026). Zdrojový `eurofxref-hist.zip` sme neodložili a nanovo sme ho nesťahovali.
Oprava nevyžaduje zmenu ETL ani DDL:

1. z `eurofxref-hist.csv` (stĺpec `GBP`) doplniť do `dwh/flights/00_ecb_rates.sql` riadky
   `('<dátum>', 'GBP', <kurz>)` za obdobie predajov 12. 10. – 5. 12. 2026 (primárny kľúč
   `(rate_date, currency_code)` to už podporuje);
2. spustiť `00_ecb_rates.sql` a `dwh/external/02_etl.sql`. `LATERAL` vo F2 vezme posledný kurz GBP ≤ deň
   predaja a vyplní `eur_rate` a `total_price_eur`; HUF v marte leteniek sa nezmení.

Skupina 1 (`XXX`) ostane bez prepočtu, kým tím nezačne posielať menu (kapitola 5.4).
