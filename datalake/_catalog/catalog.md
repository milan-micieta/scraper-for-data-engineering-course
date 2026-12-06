# Katalóg data lake-u T9

Generované `scripts/datalake.py catalog` 2026-12-06T17:40:21Z. Strojová verzia: `catalog.json` (obsahuje aj sha256 každého part-súboru).

| Dataset | Zdroj | Riadkov | Partícií | Súborov | MB | Udalosti od – do (UTC) | Karanténa | Duplicity pri ingeste |
|---|---|---:|---:|---:|---:|---|---:|---:|
| `skupina6/flight_sales` | skupina 6 (Faber, Dvorský, Mihalo) | 95 499 | 53 | 53 | 76.9 | 2026-10-10 – 2026-12-03 | 0 | 71 036 |
| `skupina6/theatre_events` | skupina 6 (Faber, Dvorský, Mihalo) | 17 163 | 54 | 54 | 13.5 | 2026-10-10 – 2026-12-05 | 0 | 17 163 |
| `skupina1/flight_sales` | skupina 1 | 31 948 | 9 | 9 | 11.6 | 2026-11-27 – 2026-12-05 | 0 | 0 |
| `skupina1/theatre_sales` | skupina 1 | 544 | 8 | 8 | 0.1 | 2026-11-28 – 2026-12-05 | 0 | 0 |
| `skupina2/flight_sales` | skupina 2 (Čajko, Dziak, Kontúr) | 8 410 | 31 | 31 | 3.2 | 2026-11-06 – 2026-12-06 | 0 | 0 |
| `skupina2/theatre_sales` | skupina 2 (Čajko, Dziak, Kontúr) | 8 410 | 31 | 31 | 2.7 | 2026-11-06 – 2026-12-06 | 0 | 0 |
| `lascala/snapshots` | T9 (vlastný scraper) | 134 882 | 22 | 22 | 685.8 | 2026-10-13 – 2026-11-03 | 1 | 0 |
| `flights/flight_prices` | T9 (vlastný scraper) | 351 913 | 37 | 37 | 129.5 | 2026-10-06 – 2026-11-11 | 0 | 0 |
| `ecb/rates` | ECB (externý referenčný zdroj) | 47 | 3 | 3 | 0.0 | 2026-09-25 – 2026-11-30 | 0 | 0 |

## `skupina6/flight_sales`

Predané letenky skupiny 6 (google_flights, ryanair), obálka v2 + payload

- **Kanál:** REST pull GET /api/v1/events?type=ticket.sold (15 min), kurzor next_after
- **Prijímač / pôvod:** `scripts/prijimac_skupina6.py`
- **Vlastník:** T9 (Mičieta) – prijímač a ingest
- **Formát raw:** jsonl (riadky bajtovo zhodné s landing)
- **Particionovanie:** `dt=YYYY-MM-DD (UTC, occurred_at)`, kľúč deduplikácie `event_id`
- **Landing:** `landing/skupina6/team6_flight_sales.jsonl` (95 499 riadkov spracovaných), `landing/skupina6_2026-12-05/team6_flight_sales.jsonl` (71 036 riadkov spracovaných)
- **Retencia:** raw sa nemaže (do konca projektu + archív); karanténa 90 dní po vyriešení; landing sa smie rotovať až po zastavení prijímača. Zdroj drží celú históriu (REST after=0) – dá sa stiahnuť znova.
- **Downstream:** staging.team6_raw -> staging.team6_flight_sale -> dwh.fact_external_flight_sale
- **Ingest behy:** 20261206T162304Z, 20261206T162550Z; posledný 2026-12-06T16:25:50Z
- **Rozdelenie hodnôt:** `schema_version`: 2 95 499; `payload.flight_source`: google_flights 61 530, ryanair 33 969; `payload.currency`: EUR 95 499

| Pole | Typy (počet) | Prítomné | NULL | Príklad |
|---|---|---:|---:|---|
| `schema_version` | integer 95 499 | 95 499 | 0 | 2 |
| `event_id` | string 95 499 | 95 499 | 0 | 3d5038ce-7d73-550a-9e61-22ecba6014ce |
| `pub_seq` | integer 95 499 | 95 499 | 0 | 1 |
| `batch_id` | integer 95 499 | 95 499 | 0 | 4 |
| `event_type` | string 95 499 | 95 499 | 0 | ticket.sold |
| `entity_key` | string 95 499 | 95 499 | 0 | RYR-FR-CLJ-STN-20261204 |
| `occurred_at` | string 95 499 | 95 499 | 0 | 2026-10-10T09:22:52Z |
| `payload.booking_id` | string 95 499 | 95 499 | 0 | BK5084D6968ED96A61 |
| `payload.booked_at` | string 95 499 | 95 499 | 0 | 2026-10-10T09:22:52Z |
| `payload.flight_key` | string 95 499 | 95 499 | 0 | RYR-FR-CLJ-STN-20261204 |
| `payload.flight_source` | string 95 499 | 95 499 | 0 | ryanair |
| `payload.carrier` | string 95 499 | 95 499 | 0 | FR |
| `payload.flight_number` | null 27 759, string 67 740 | 95 499 | 27 759 | FR2515 |
| `payload.origin` | string 95 499 | 95 499 | 0 | CLJ |
| `payload.destination` | string 95 499 | 95 499 | 0 | STN |
| `payload.departure_date` | string 95 499 | 95 499 | 0 | 2026-12-04 |
| `payload.departure_time` | string 95 499 | 95 499 | 0 | 11:15 |
| `payload.days_to_departure` | number 95 499 | 95 499 | 0 | 54.99 |
| `payload.pax` | integer 95 499 | 95 499 | 0 | 1 |
| `payload.fare_type` | string 95 499 | 95 499 | 0 | BASIC |
| `payload.fare_per_pax` | number 95 499 | 95 499 | 0 | 24.99 |
| `payload.total` | number 95 499 | 95 499 | 0 | 24.99 |
| `payload.currency` | string 95 499 | 95 499 | 0 | EUR |
| `payload.observed_price` | number 95 499 | 95 499 | 0 | 24.99 |
| `payload.seats_total` | integer 95 499 | 95 499 | 0 | 189 |
| `payload.seats_sold_after` | integer 95 499 | 95 499 | 0 | 54 |
| `payload.load_factor_after` | number 95 499 | 95 499 | 0 | 0.2857 |
| `payload.trigger` | string 95 499 | 95 499 | 0 | theatre |
| `payload.linked_performances` | array 69 172 | 69 172 | 0 | ["1AdjZ_kGkSBw0X-", "Zor9uZKbZL4ZefdpbZu", "Zor9uZ |

## `skupina6/theatre_events`

Udalosti divadla skupiny 6: performance.added/changed/closed a theatre_ticket.sold (v1)

- **Kanál:** SSE push /api/v1/theatre/stream, Last-Event-ID = stream_seq
- **Prijímač / pôvod:** `scripts/prijimac_skupina6.py`
- **Vlastník:** T9 (Mičieta) – prijímač a ingest
- **Formát raw:** jsonl (riadky bajtovo zhodné s landing)
- **Particionovanie:** `dt=YYYY-MM-DD (UTC, occurred_at)`, kľúč deduplikácie `event_id`
- **Landing:** `landing/skupina6/team6_theatre_sales.jsonl` (17 163 riadkov spracovaných), `landing/skupina6_2026-12-05/team6_theatre_sales.jsonl` (17 163 riadkov spracovaných)
- **Retencia:** raw sa nemaže (do konca projektu + archív); karanténa 90 dní po vyriešení; landing sa smie rotovať až po zastavení prijímača. SSE prehrá históriu od Last-Event-ID 0 – dá sa stiahnuť znova.
- **Downstream:** staging.team6_raw -> staging.team6_theatre_event -> dwh.fact_external_theatre_sale
- **Ingest behy:** 20261206T162304Z, 20261206T162550Z; posledný 2026-12-06T16:25:50Z
- **Rozdelenie hodnôt:** `schema_version`: 1 17 163; `event_type`: theatre_ticket.sold 16 994, performance.changed 83, performance.added 67, performance.closed 19; `data_origin`: simulated 17 013, observed 150; `payload.currency`: GBP 16 994, None 169

| Pole | Typy (počet) | Prítomné | NULL | Príklad |
|---|---|---:|---:|---|
| `schema_version` | integer 17 163 | 17 163 | 0 | 1 |
| `producer` | string 17 163 | 17 163 | 0 | di-letenky-divadla |
| `event_id` | string 17 163 | 17 163 | 0 | 9438e2ff-9b6b-4d86-b812-fec607c166f2 |
| `stream_seq` | integer 17 163 | 17 163 | 0 | 1 |
| `event_type` | string 17 163 | 17 163 | 0 | performance.added |
| `data_origin` | string 17 163 | 17 163 | 0 | observed |
| `source` | string 17 163 | 17 163 | 0 | ticketmaster |
| `entity_key` | string 17 163 | 17 163 | 0 | Zor9uZKbZL4ZefdpbZd |
| `occurred_at` | string 17 163 | 17 163 | 0 | 2026-10-10T08:55:57Z |
| `payload.external_id` | string 17 163 | 17 163 | 0 | Zor9uZKbZL4ZefdpbZd |
| `payload.venue` | string 17 163 | 17 163 | 0 | London Coliseum |
| `payload.title` | string 17 163 | 17 163 | 0 | Tosca |
| `payload.production` | string 150 | 150 | 0 | tosca |
| `payload.local_date` | string 17 163 | 17 163 | 0 | 2026-10-30 |
| `payload.local_time` | string 17 163 | 17 163 | 0 | 19:30:00 |
| `payload.status` | string 150 | 150 | 0 | onsale |
| `payload.is_premiere` | boolean 17 144 | 17 144 | 0 | false |
| `payload.segment` | string 150 | 150 | 0 | Arts & Theatre |
| `payload.genre` | string 17 144 | 17 144 | 0 | Opera |
| `payload.url` | string 150 | 150 | 0 | https://www.ticketmaster.co.uk/tosca-london-30-10- |
| `payload.changes.is_premiere.old` | boolean 7 | 7 | 0 | false |
| `payload.changes.is_premiere.new` | boolean 7 | 7 | 0 | true |
| `payload.order_id` | string 16 994 | 16 994 | 0 | TK37FDA09E17E05337 |
| `payload.sold_at` | string 16 994 | 16 994 | 0 | 2026-10-12T14:34:46Z |
| `payload.days_to_performance` | number 16 994 | 16 994 | 0 | 54.18 |
| `payload.section` | string 16 994 | 16 994 | 0 | Stalls |
| `payload.tickets` | integer 16 994 | 16 994 | 0 | 2 |
| `payload.price_per_ticket` | number 16 994 | 16 994 | 0 | 93.5 |
| `payload.total` | number 16 994 | 16 994 | 0 | 187.0 |
| `payload.currency` | string 16 994 | 16 994 | 0 | GBP |
| `payload.seats_total` | integer 17 013 | 17 013 | 0 | 2359 |
| `payload.seats_sold_after` | integer 16 994 | 16 994 | 0 | 1662 |
| `payload.load_factor_after` | number 16 994 | 16 994 | 0 | 0.7045 |
| `payload.trigger` | string 16 994 | 16 994 | 0 | weekend |
| `payload.changes.status.old` | string 75 | 75 | 0 | onsale |
| `payload.changes.status.new` | string 75 | 75 | 0 | offsale |
| `payload.changes.local_time.old` | string 1 | 1 | 0 | 18:45:00 |
| `payload.changes.local_time.new` | string 1 | 1 | 0 | 18:00:00 |
| `payload.seats_sold` | integer 19 | 19 | 0 | 2078 |
| `payload.load_factor` | number 19 | 19 | 0 | 0.8809 |
| `payload.sold_by_section.Stalls` | integer 19 | 19 | 0 | 617 |
| `payload.sold_by_section.Dress Circle` | integer 19 | 19 | 0 | 551 |
| `payload.sold_by_section.Upper Circle` | integer 19 | 19 | 0 | 546 |
| `payload.sold_by_section.Balcony` | integer 19 | 19 | 0 | 364 |

## `skupina1/flight_sales`

Predané letenky skupiny 1, plochý JSON v1 bez meny

- **Kanál:** Kafka topic flights.sales (SASL, consumer group team9, earliest)
- **Prijímač / pôvod:** `scripts/prijimac_skupina1.py`
- **Vlastník:** T9 (Mičieta) – prijímač a ingest
- **Formát raw:** jsonl (riadky bajtovo zhodné s landing)
- **Particionovanie:** `dt=YYYY-MM-DD (UTC, sold_at)`, kľúč deduplikácie `event_id`
- **Landing:** `landing/skupina1/team9_flight_sales.jsonl` (31 948 riadkov spracovaných)
- **Retencia:** raw sa nemaže (do konca projektu + archív); karanténa 90 dní po vyriešení; landing sa smie rotovať až po zastavení prijímača. Kafka drží ≈ 8 dní – staršie dáta existujú IBA v tomto lake-u.
- **Downstream:** staging.team1_raw -> staging.team1_flight_sale -> dwh.fact_external_flight_sale
- **Ingest behy:** 20261206T162304Z, 20261206T162550Z; posledný 2026-12-06T16:25:50Z
- **Rozdelenie hodnôt:** `schema_version`: 1 31 948; `airline`: FR 14 701, U2 10 505, RK 3 794, MW 2 410, DE 321, KL 126, EI 43, BA 33, EC 15

| Pole | Typy (počet) | Prítomné | NULL | Príklad |
|---|---|---:|---:|---|
| `price` | number 31 948 | 31 948 | 0 | 33.0 |
| `airline` | string 31 948 | 31 948 | 0 | FR |
| `sold_at` | string 31 948 | 31 948 | 0 | 2026-11-27T08:00:00.910969+00:00 |
| `event_id` | string 31 948 | 31 948 | 0 | 0d8c9a1b-4b0b-4d47-86c6-2e0b5ccc178e |
| `flight_id` | string 31 948 | 31 948 | 0 | FR8604-EDI-2026-12-04 |
| `arrival_at` | string 31 948 | 31 948 | 0 | 2026-12-04T08:10:00+00:00 |
| `airline_name` | string 31 948 | 31 948 | 0 | Ryanair |
| `departure_at` | string 31 948 | 31 948 | 0 | 2026-12-04T06:45:00+00:00 |
| `origin_airport` | string 31 948 | 31 948 | 0 | EDI |
| `schema_version` | integer 31 948 | 31 948 | 0 | 1 |
| `destination_airport` | string 31 948 | 31 948 | 0 | STN |

## `skupina1/theatre_sales`

Predané vstupenky skupiny 1, plochý JSON v1 bez meny a miesta konania

- **Kanál:** RabbitMQ fronta theatre.sales.team9 (AMQP, ack po zápise)
- **Prijímač / pôvod:** `scripts/prijimac_skupina1.py`
- **Vlastník:** T9 (Mičieta) – prijímač a ingest
- **Formát raw:** jsonl (riadky bajtovo zhodné s landing)
- **Particionovanie:** `dt=YYYY-MM-DD (UTC, sold_at)`, kľúč deduplikácie `event_id`
- **Landing:** `landing/skupina1/team9_theatre_sales.jsonl` (544 riadkov spracovaných)
- **Retencia:** raw sa nemaže (do konca projektu + archív); karanténa 90 dní po vyriešení; landing sa smie rotovať až po zastavení prijímača. Potvrdené správy fronta zmaže – dáta existujú IBA v tomto lake-u.
- **Downstream:** staging.team1_raw -> staging.team1_theatre_sale -> dwh.fact_external_theatre_sale
- **Ingest behy:** 20261206T162304Z, 20261206T162550Z; posledný 2026-12-06T16:25:50Z
- **Rozdelenie hodnôt:** `schema_version`: 1 544

| Pole | Typy (počet) | Prítomné | NULL | Príklad |
|---|---|---:|---:|---|
| `price` | number 538, null 6 | 544 | 6 | 26.94 |
| `sold_at` | string 544 | 544 | 0 | 2026-11-28T13:35:00.597478+00:00 |
| `event_id` | string 544 | 544 | 0 | 158f1b91-2ddd-4221-872e-baad195b3679 |
| `show_start` | string 544 | 544 | 0 | 2027-01-23T18:30:00+00:00 |
| `performance` | string 544 | 544 | 0 | Purpose |
| `performance_id` | string 544 | 544 | 0 | 392567ALBPLSVHVGBMKTLLSVHTNRSJPRL |
| `schema_version` | integer 544 | 544 | 0 | 1 |

## `skupina2/flight_sales`

Predané letenky skupiny 2 do Mníchova, plochý JSON v1, ceny v EUR, párované cez bundle_id

- **Kanál:** MQTT topic di/SKUPINA2/flights (QoS 1, clean_session=False) + stream di.SKUPINA2.history (30 dní)
- **Prijímač / pôvod:** `scripts/prijimac_skupina2.py`
- **Vlastník:** T9 (Mičieta) – prijímač a ingest
- **Formát raw:** jsonl (riadky bajtovo zhodné s landing)
- **Particionovanie:** `dt=YYYY-MM-DD (UTC, sold_at)`, kľúč deduplikácie `event_id`
- **Landing:** `landing/skupina2/skupina2_letenky.jsonl` (8 410 riadkov spracovaných)
- **Retencia:** raw sa nemaže (do konca projektu + archív); karanténa 90 dní po vyriešení; landing sa smie rotovať až po zastavení prijímača. Stream histórie drží 30 dní – staršie dáta existujú IBA v tomto lake-u.
- **Downstream:** staging.team2_raw -> staging.team2_flight_sale -> dwh.fact_external_flight_sale
- **Ingest behy:** 20261206T172020Z; posledný 2026-12-06T17:20:21Z
- **Rozdelenie hodnôt:** `schema_version`: 1 8 410; `source`: eSky.sk 6 311, Austrian.com 1 558, Aviasales (Travelpayouts API) 541; `airline`: Lufthansa 5 405, Austrian 626, Eurowings 532, Condor 321, Austrian Airlines, Lufthansa 246, Lufthansa City Airlines 149, Austrian Airlines 134, easyJet 132, Lufthansa City Airlines, Lufthansa 99, Vueling 95, Swiss International Air Lines, Lufthansa 83, Pegasus Airlines 82

| Pole | Typy (počet) | Prítomné | NULL | Príklad |
|---|---|---:|---:|---|
| `to` | string 8 410 | 8 410 | 0 | MUC |
| `from` | string 8 410 | 8 410 | 0 | BUD |
| `stops` | integer 8 410 | 8 410 | 0 | 0 |
| `source` | string 8 410 | 8 410 | 0 | eSky.sk |
| `airline` | string 8 410 | 8 410 | 0 | Lufthansa |
| `arrival` | string 8 410 | 8 410 | 0 | 2026-11-20T14:45+01:00 |
| `sold_at` | string 8 410 | 8 410 | 0 | 2026-11-06T07:15:00+01:00 |
| `currency` | string 8 410 | 8 410 | 0 | EUR |
| `event_id` | string 8 410 | 8 410 | 0 | flight-8700 |
| `bundle_id` | integer 8 410 | 8 410 | 0 | 8700 |
| `price_eur` | number 8 410 | 8 410 | 0 | 329.03 |
| `ticket_id` | string 8 410 | 8 410 | 0 | 4f6bfd9b4861f2010a40f000 |
| `flight_number` | string 6 311, null 2 099 | 8 410 | 2 099 | LH 1677 |
| `schema_version` | integer 8 410 | 8 410 | 0 | 1 |
| `departure_local` | string 8 410 | 8 410 | 0 | 2026-11-20T13:30 |

## `skupina2/theatre_sales`

Predané vstupenky Bayerische Staatsoper skupiny 2, plochý JSON v1, ceny v EUR

- **Kanál:** RabbitMQ fronta reader.<skupina> na di.SKUPINA2.theatre + stream di.SKUPINA2.history (30 dní)
- **Prijímač / pôvod:** `scripts/prijimac_skupina2.py`
- **Vlastník:** T9 (Mičieta) – prijímač a ingest
- **Formát raw:** jsonl (riadky bajtovo zhodné s landing)
- **Particionovanie:** `dt=YYYY-MM-DD (UTC, sold_at)`, kľúč deduplikácie `event_id`
- **Landing:** `landing/skupina2/skupina2_vstupenky.jsonl` (8 410 riadkov spracovaných)
- **Retencia:** raw sa nemaže (do konca projektu + archív); karanténa 90 dní po vyriešení; landing sa smie rotovať až po zastavení prijímača. Stream histórie drží 30 dní – staršie dáta existujú IBA v tomto lake-u.
- **Downstream:** staging.team2_raw -> staging.team2_theatre_sale -> dwh.fact_external_theatre_sale
- **Ingest behy:** 20261206T172020Z; posledný 2026-12-06T17:20:22Z
- **Rozdelenie hodnôt:** `schema_version`: 1 8 410; `type`: Oper 5 223, Konzert 1 138, Extra 737, Ballett 662, Einführungsmatinee 400, Kind&Co 243, Liederabend 7; `category`: 8 4 147, 1 1 701, 2 919, 3 645, 7 450, 4 352, 5 132, 6 64

| Pole | Typy (počet) | Prítomné | NULL | Príklad |
|---|---|---:|---:|---|
| `type` | string 8 410 | 8 410 | 0 | Einführungsmatinee |
| `title` | string 8 410 | 8 410 | 0 | Einführungsmatinee CARPATHIA |
| `venue` | string 8 410 | 8 410 | 0 | Nationaltheater |
| `perf_id` | integer 8 410 | 8 410 | 0 | 16144 |
| `seat_no` | integer 8 410 | 8 410 | 0 | 55 |
| `sold_at` | string 8 410 | 8 410 | 0 | 2026-11-06T07:15:00+01:00 |
| `category` | integer 8 410 | 8 410 | 0 | 1 |
| `currency` | string 8 410 | 8 410 | 0 | EUR |
| `event_id` | string 8 410 | 8 410 | 0 | theatre-8700 |
| `bundle_id` | integer 8 410 | 8 410 | 0 | 8700 |
| `price_eur` | number 8 410 | 8 410 | 0 | 23.0 |
| `starts_at` | string 8 410 | 8 410 | 0 | 2026-11-22T11:00+01:00 |
| `schema_version` | integer 8 410 | 8 410 | 0 | 1 |

## `lascala/snapshots`

Snapshoty dostupnosti a cien predstavení La Scala, raw_source = pôvodný JSON feedu

- **Kanál:** export produkčnej tabuľky public.lascala do CSV (5. 12. 2026)
- **Prijímač / pôvod:** `Spring scheduler LaScalaScraper -> Postgres -> CSV export`
- **Vlastník:** T9 (Michaleková) – scraper; T9 (Mičieta) – ingest
- **Formát raw:** csv (CSV záznamy bajtovo zhodné s exportom, hlavička v každom part-súbore)
- **Particionovanie:** `dt=YYYY-MM-DD (UTC, scraped_at)`, kľúč deduplikácie `id`
- **Landing:** `landing/lascala/lascala.csv` (134 884 riadkov spracovaných)
- **Retencia:** raw sa nemaže (do konca projektu + archív); karanténa 90 dní po vyriešení; landing sa smie rotovať až po zastavení prijímača. Minulé snapshoty sa nedajú znova zoscrapovať.
- **Downstream:** staging.lascala -> staging.lascala_zone/_snapshot_ext -> dwh.fact_lascala_snapshot
- **Ingest behy:** 20261206T162304Z, 20261206T162550Z; posledný 2026-12-06T16:25:50Z
- **Karanténa:** truncated record (unterminated quote / no newline) (1)
- **Rozdelenie hodnôt:** `category`: Ballet 44 540, Opera 28 891, Symphony Concerts 21 711, Chamber music at Toscanini Boxes Foyer 12 430, Great Operas for Children 8 365, Concerts for Children 6 019, Exceptional Concerts 5 690, Guest Orchestras 3 894, Voice Recital 2 044, Great Pianists at La Scala 1 298; `currency`: EUR 134 882; `sold_tickets_status`: NOT_PUBLISHED 134 882

| Pole | Typy (počet) | Prítomné | NULL | Príklad |
|---|---|---:|---:|---|
| `id` | string 134 882 | 134 882 | 0 | 1 |
| `available_seats` | string 134 882 | 134 882 | 0 | 0 |
| `booking_url` | string 134 882 | 134 882 | 0 | https://tickets.teatroallascala.org/index.php?nvpg |
| `category` | string 134 882 | 134 882 | 0 | Ballet |
| `currency` | string 134 882 | 134 882 | 0 | EUR |
| `event_id` | string 134 882 | 134 882 | 0 | 18659 |
| `max_price` | null 2 067, string 132 815 | 134 882 | 2 067 | 300.00 |
| `min_price` | null 2 067, string 132 815 | 134 882 | 2 067 | 10.00 |
| `raw_source` | string 134 882 | 134 882 | 0 | {"evtId": 18659, "evmId": 6131, "navDescr": "Balle |
| `scraped_at` | string 134 882 | 134 882 | 0 | 2026-10-13 17:01:02.858695+02 |
| `simulated_sold_price` | null 128 628, string 6 254 | 134 882 | 128 628 | 81.54 |
| `simulated_sold_tickets` | string 134 882 | 134 882 | 0 | 0 |
| `simulation_capacity` | string 134 882 | 134 882 | 0 | 2000 |
| `simulation_method` | string 134 882 | 134 882 | 0 | incremental-per-scrape-deterministic |
| `simulation_seed` | string 134 882 | 134 882 | 0 | 42 |
| `sold_tickets` | null 134 882 | 134 882 | 134 882 |  |
| `sold_tickets_status` | string 134 882 | 134 882 | 0 | NOT_PUBLISHED |
| `source_url` | string 134 882 | 134 882 | 0 | https://www.teatroallascala.org/web/cache/eventCal |
| `starts_at` | string 134 882 | 134 882 | 0 | 2026-10-13 20:00:00+02 |
| `time_zone` | string 134 882 | 134 882 | 0 | Europe/Rome |
| `title` | string 134 882 | 134 882 | 0 | Giselle |

## `flights/flight_prices`

Snapshoty cien leteniek Kiwi.com a Ryanair (1 riadok = 1 let v 1 zbere)

- **Kanál:** dump produkčnej tabuľky public.flight_prices (INSERT ... VALUES, 30. 11. 2026)
- **Prijímač / pôvod:** `Spring scheduler Kiwi/Ryanair -> Postgres -> SQL dump`
- **Vlastník:** T9 (Mikolaj) – scraper; T9 (Mičieta) – ingest
- **Formát raw:** jsonl (n-tica SQL -> JSON objekt, hodnoty ako text literálu)
- **Particionovanie:** `dt=YYYY-MM-DD (UTC, scraped_at)`, kľúč deduplikácie `id`
- **Landing:** `landing/flights/flight_prices.sql` (351 914 riadkov spracovaných)
- **Retencia:** raw sa nemaže (do konca projektu + archív); karanténa 90 dní po vyriešení; landing sa smie rotovať až po zastavení prijímača. Minulé ceny sa nedajú znova zoscrapovať.
- **Downstream:** archív + replay; staging.flight_prices sa zatiaľ plní z kópie DB (tut.flight_prices)
- **Ingest behy:** 20261206T162304Z, 20261206T162550Z; posledný 2026-12-06T16:25:50Z
- **Rozdelenie hodnôt:** `source`: kiwi 229 233, ryanair 122 680; `currency`: EUR 290 645, HUF 61 268

| Pole | Typy (počet) | Prítomné | NULL | Príklad |
|---|---|---:|---:|---|
| `id` | string 351 913 | 351 913 | 0 | 1 |
| `currency` | string 351 913 | 351 913 | 0 | EUR |
| `departure_time` | string 351 913 | 351 913 | 0 | 2026-10-07 06:20:00.000000 |
| `destination` | string 351 913 | 351 913 | 0 | milan-italy |
| `origin` | string 351 913 | 351 913 | 0 | Budapest, HU |
| `price` | string 351 913 | 351 913 | 0 | 48.00 |
| `scraped_at` | string 351 913 | 351 913 | 0 | 2026-10-06 10:00:10.000000 +00:00 |
| `source` | string 351 913 | 351 913 | 0 | kiwi |
| `simulated_sold_tickets` | null 58 865, string 293 048 | 351 913 | 58 865 | 1 |
| `simulation_capacity` | null 58 865, string 293 048 | 351 913 | 58 865 | 189 |
| `simulation_method` | null 58 865, string 293 048 | 351 913 | 58 865 | incremental-per-scrape-deterministic |
| `simulation_seed` | null 58 865, string 293 048 | 351 913 | 58 865 | 42 |

## `ecb/rates`

Denné referenčné kurzy ECB, 1 EUR = x HUF

- **Kanál:** eurofxref-hist.zip (stiahnuté 4. 12. 2026), výrez HUF prepísaný do dwh/flights/00_ecb_rates.sql
- **Prijímač / pôvod:** `ručné stiahnutie`
- **Vlastník:** T9 (Mičieta)
- **Formát raw:** jsonl (n-tica SQL -> JSON objekt, hodnoty ako text literálu)
- **Particionovanie:** `month=YYYY-MM`, kľúč deduplikácie `rate_date|currency_code`
- **Landing:** `../dwh/flights/00_ecb_rates.sql` (53 riadkov spracovaných)
- **Retencia:** raw sa nemaže; zdroj ECB publikuje celú históriu – dá sa stiahnuť znova
- **Downstream:** staging.ecb_rate -> prepočet price_eur vo všetkých martoch
- **Ingest behy:** 20261206T162304Z, 20261206T162550Z; posledný 2026-12-06T16:25:50Z
- **Rozdelenie hodnôt:** `currency_code`: HUF 47

| Pole | Typy (počet) | Prítomné | NULL | Príklad |
|---|---|---:|---:|---|
| `rate_date` | string 47 | 47 | 0 | 2026-09-25 |
| `currency_code` | string 47 | 47 | 0 | HUF |
| `units_per_eur` | string 47 | 47 | 0 | 365.28 |
