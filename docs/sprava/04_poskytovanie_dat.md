# 4. Poskytovanie našich dát ostatným tímom

Návod pre ostatné tímy je v `micieta-michalekova-mikolaj.md`. Táto kapitola opisuje implementáciu,
skutočný obsah správ a vlastnosti jednotlivých kanálov.

> **Verzie formátu.** Problémy zo 4.6 sú opravené v kóde (6. 12. 2026); MQTT a RabbitMQ odvtedy posielajú
> `schema_version 2`. Zachytené správy a čísla v 4.3 a 4.4 (október – november 2026) pochádzajú z pôvodnej verzie
> (`schema_version 1`) a opisujú jej správanie; nový formát je uvedený vždy pri nich.

> **Overenie dostupnosti.** 3. 12. 2026 REST API na `scraper.svra-windows-desktop-0090.virtual.cloud.tuke.sk`
> neodpovedalo (timeout 15 s, mimo školskej siete/VPN alebo vypnutý server). Push kanály na CloudAMQP overila
> 19. 10. 2026 o 10:06 UTC kontrola `check_cloudamqp_streams.py`: pre každú skupinu sa pripojí na MQTT
> `di/team9/flights` a čaká na jednu správu, a na RabbitMQ pasívne deklaruje frontu `theatre.<SKUPINA>`,
> prečíta počty a jednu správu si pozrie cez `basic_get` + `nack(requeue=True)` (nedeštruktívne). Skript je
> mimo repozitára (v osobnom adresári autora) a do repozitára ho nepridávame, lebo obsahuje predvolené
> prihlasovacie údaje k brokeru. Jeho výstupy `SKUPINA1/2/6.json`: z MQTT prišla reálna správa (4.3) a fronty
> `theatre.SKUPINA1`, `theatre.SKUPINA2`, `theatre.SKUPINA6` mali po 52 správ La Scala a **0 consumerov**,
> teda ostatné tímy ich v tom čase nečítali. REST a Kafka sa overiť nepodarilo, tie časti vychádzajú z kódu.

## 4.1 Prehľad kanálov

| Kanál | Dáta | Implementácia | Cieľ | Kedy sa posiela | Doručenie |
|---|---|---|---|---|---|
| REST (pull) | letenky, história aj najnovší stav | `KiwiServiceRest` → `FlightPriceServiceJPA` | `GET /api/flight/flight-ticket`, `GET /api/flight/active-flight-ticket` | na požiadanie | synchrónne, max. 500 záznamov |
| MQTT (push) | letenky, 1 správa = simulovaný predaj jedného snapshotu (`sold_tickets > 0`; v1: každý snapshot) | `MqttFlightPublisher` (Eclipse Paho) | CloudAMQP LavinMQ, TLS 8883, topic `di/team9/flights` | po `persist` ponuky s predajom | QoS 1, `cleanSession=false`, stabilné `clientId`, súborová persistencia a buffer počas výpadku (v1: `MemoryPersistence`) |
| Kafka (push) | La Scala, celý snapshot vrátane `raw_source` | `TicketSalesStreamPublisher` (`KafkaTemplate`) | vlastný broker (SASL_PLAINTEXT, 9092), topic `lascala.snapshots`, key `event_id` | po uložení dávky | asynchrónne, chyba sa iba zaloguje |
| RabbitMQ (push) | La Scala, simulovaný predaj jedného snapshotu (`sold_tickets > 0`; v1: každý snapshot) | `AmqpTheatrePublisher` (`RabbitTemplate`) | CloudAMQP, TLS 5671, exchange `di.team9.theatre`, routing key `theatre.sales` | po uložení dávky | fire-and-forget |

Spoločné vlastnosti: publikovanie je **za zápisom do DB**, takže zdrojom pravdy je Postgres. Výpadok brokera
nezastaví zber, chyba sa zaloguje. Neexistuje outbox: MQTT od v2 bufferuje správy počas krátkeho výpadku
spojenia (automatický reconnect) a nepotvrdené správy drží na disku; Kafka a RabbitMQ neodoslané správy
**neposielajú znova**.

## 4.2 REST

- `flight-ticket`: dynamické JPQL s voliteľnými filtrami `origin`, `destination`, `departureDate` (rozsah
  `[deň, deň+1)`, sargable) a `source`. Zoradené `departure_time, scraped_at DESC`, `LIMIT 500`.
- `active-flight-ticket`: iba odlety `>= now`; pre každú kombináciu `source + origin + destination + departure_time`
  vráti najnovší snapshot.
- Odpoveď je priamo serializovaná entita `FlightPrice` (vrátane simulačných polí). V pôvodnej verzii bol REST
  jediný kanál leteniek so `simulated_sold_tickets`; od v2 ho nesie aj MQTT (`sold_tickets`).
- Limit 500 bez stránkovania: kto chce celú históriu, musí ju stiahnuť po dňoch odletu.

## 4.3 MQTT: letenky

Reálna správa pôvodnej verzie (`schema_version 1`) zachytená 19. 10. 2026 (výstup `SKUPINA1.json`, bez zmeny):

```json
{"schema_version": 1, "event_id": "flight-195049", "bundle_id": 528047721, "sold_at": "2026-10-19T10:06:24Z",
 "ticket_id": "79681601896c4f959e35b946", "source": "kiwi", "from": "BTS", "to": "MIL",
 "departure_local": "2026-11-19T16:20", "arrival": null, "airline": "", "flight_number": "", "stops": 0,
 "price_eur": 19.0, "currency": "EUR"}
```

Tá istá správa v našej DB: riadok `flight_prices.id = 195049`, `Bratislava, SK → milan-italy`, cena 19,00 EUR,
`simulated_sold_tickets = 1` (výpočet v kapitole 3.1).

Tá istá správa vo formáte v2 (podľa kódu; `ticket_id` je odvodené z `event_id`, `price_eur` prepočet kurzom ECB):

```json
{"schema_version": 2, "event_id": "flight-195049", "bundle_id": 528047721, "sold_at": "2026-10-19T10:06:24Z",
 "ticket_id": "<24 hex, deterministické>", "source": "kiwi", "from": "BTS", "to": "MIL",
 "departure_local": "2026-11-19T16:20", "arrival": null, "airline": "", "flight_number": "", "stops": 0,
 "sold_tickets": 1, "price_eur": 19.0, "price": 19.0, "currency": "EUR"}
```

| Pole | Zdroj v kóde |
|---|---|
| `event_id` | `"flight-" + id` z DB; jedinečné pre každý snapshot, vhodné na deduplikáciu |
| `bundle_id` | `abs(hashCode(flightKey)) & 0x7FFFFFFF`, kde `flightKey` je ten istý kľúč ako v generátore (3.1); 528047721 je presne Java `hashCode` kľúča z príkladu v 3.1 |
| `sold_at` | `scraped_at` (čas scrapu, nie čas predaja) |
| `ticket_id` | v2: prvých 24 hex znakov `UUID.nameUUIDFromBytes(event_id)`, pri opakovanom doručení rovnaké (v1: náhodné UUID) |
| `from`, `to` | `toIata()`: podreťazec názvu → `VIE`/`BUD`/`BTS`/`KSC`; Miláno → `MIL` (kód mesta, nie letiska) |
| `sold_tickets` | v2: `simulated_sold_tickets` snapshotu (vždy > 0; v1 pole chýbalo) |
| `price_eur` | v2: `price` prepočítaná denným referenčným kurzom ECB (`EcbExchangeRates`, cache 6 h); ak kurz nie je dostupný, `null` (v1: priamo `price` **bez prepočtu**, pri HUF teda forinty) |
| `price`, `currency` | pôvodná cena a mena zo zdroja (EUR, pri Ryanair z Budapešti HUF); `price` je nové vo v2 |
| `arrival`, `airline`, `flight_number`, `stops` | konštanty `null`, `""`, `""`, `0` (zdroj ich neukladá) |

**Čo ostatné tímy dostávali vo v1** (stav dát do 6. 12. 2026). Formát bol prispôsobený spoločnej schéme „predaja“
(`sold_at`, `ticket_id`), obsahom bol však **cenový snapshot**, nie predaj:

- 1 správa = 1 uložený snapshot najlacnejšej ponuky (≈ 280 správ za hodinu, napr. 6 692 za 20. 10.).
- Správa **neobsahuje `simulated_sold_tickets`**. Posiela sa aj pre snapshoty, kde generátor vypočítal 0 lístkov
  (34 % snapshotov), a pre snapshot s 661 lístkami je to tiež jedna správa.
- Príjemca, ktorý počíta správy ako predané letenky, dostane ≈ 1 „predaj“ za ponuku a hodinu bez ohľadu na
  generátor. Predaj z kapitoly 3.1 bol dostupný iba cez REST a v našom DWH.

Od v2 je 1 správa = simulovaný predaj `sold_tickets` lístkov z jedného snapshotu a snapshoty s 0 predajom sa
neposielajú; súčet `sold_tickets` v streame sa rovná súčtu `simulated_sold_tickets` v DB (pri úspešnom doručení).

**Spoľahlivosť doručenia vo v1** (overené v kóde pôvodnej verzie):

1. `MqttClient.publish` (synchrónny klient) čaká na PUBACK, takže na jedno vlákno je v lete najviac jedna správa.
2. `cleanSession=false` by mal zabezpečiť opätovné doručenie nepotvrdených QoS 1 správ po reconnecte. Stav
   je však v `MemoryPersistence` (RAM) a `clientId` je pri každom štarte nový (`team9-producer-<náhodných 8 znakov>`).
   Pri reštarte aplikácie sa preto nepotvrdené správy stratia a broker starú reláciu už nikdy neobnoví.
3. Ak spojenie práve nie je aktívne (`!client.isConnected()`, napr. počas `automaticReconnect`), `publishFlight`
   **správu bez logu zahodí**. Výpadok spojenia počas behu teda znamená chýbajúce správy, nie oneskorené.

**Spoľahlivosť doručenia vo v2:** asynchrónny klient `MqttAsyncClient` so stabilným `clientId` (`mqtt.client-id`,
predvolene `team9-producer`), `MqttDefaultFilePersistence` (`mqtt.persistence-dir`) a bufferom správ počas
automatického reconnectu (10 000 správ, ukladaný na disk). Nepotvrdené správy tak prežijú reštart aj krátky výpadok.
Správu, ktorú sa nepodarí odovzdať (klient sa pri štarte nepripojil, plný buffer, chyba doručenia), publisher
zaloguje ako ERROR a započíta (`droppedMessages()`). Ak sa klient nepripojí už pri štarte, MQTT ostáva vypnuté
do reštartu. Rovnaké `clientId` nesmú používať dve bežiace inštancie naraz (broker by ich striedavo odpájal).

## 4.4 RabbitMQ: La Scala

Reálna správa pôvodnej verzie (`schema_version 1`) zachytená 19. 10. 2026 vo fronte `theatre.SKUPINA1`
(najstaršia správa vo fronte):

```json
{"schema_version": 1, "event_id": "theatre-18662", "bundle_id": 2114370207, "sold_at": "2026-10-19T10:00:07.860519Z",
 "perf_id": 18662, "title": "Giselle", "venue": "Teatro alla Scala", "type": "Ballet", "starts_at": "2026-10-19T18:00Z",
 "category": 4, "seat_no": null, "price_eur": 10.0, "currency": "EUR"}
```

Zodpovedajúci riadok `lascala` (`id = 25315`): `available_seats = 0`, `min_price = 10.00`, `max_price = 180.00`,
`simulated_sold_tickets = 0`, `simulated_sold_price = NULL`. Aj tu je teda „predaj“ odoslaný pre snapshot
s nulovým simulovaným predajom: `price_eur` je `min_price`, nie cena predaného lístka, a `category` je odhad
z `min_price` (pozri 4.6).

Vo v2 sa správa posiela iba pre snapshot so `simulated_sold_tickets > 0`: `event_id = "theatre-<evtId>-<lascala.id>"`
(jedinečné pre snapshot), nové pole `sold_tickets`, `price_eur = simulated_sold_price` a `category` je odhad
zóny z tejto ceny. Snapshot z príkladu vyššie (predaj 0) by sa vo v2 neposlal.

## 4.5 Kafka: La Scala

Plný snapshot entity `LaScala` bez interného `id`, `raw_source` je vnorený JSON objekt. Kľúč `event_id`
zaručuje poradie snapshotov jedného predstavenia v rámci partície. Consumer deduplikuje podľa
`(event_id, scraped_at)`. Producent má `max.block.ms=5000`, `request.timeout.ms=5000`,
`delivery.timeout.ms=15000`; neúspešné odoslanie sa iba zaloguje.

Príklad správy pre ten istý snapshot ako v 4.4 (pôvodná verzia; nové snapshoty majú
`simulation_method = "incremental-per-scrape-deterministic-v2"`, formát Kafka správy sa nemenil). Ide o rekonštrukciu podľa kódu (`LinkedHashMap` → Spring
`ObjectMapper`, `Instant`/`OffsetDateTime` ako ISO-8601 v UTC), nie o zachytenú správu; `raw_source` je skrátený
(celý má 5,6 kB):

```json
{"schema_version": 1, "event_id": "18662", "scraped_at": "2026-10-19T10:00:07.860519Z",
 "source_url": "https://www.teatroallascala.org/web/cache/eventCalendarSalesPrices.aspx?seasonNavId=33&idLang=en-US",
 "title": "Giselle", "category": "Ballet", "starts_at": "2026-10-19T18:00:00Z", "time_zone": "Europe/Rome",
 "booking_url": "https://tickets.teatroallascala.org/index.php?nvpg[sell]&cmd=pricesmap&pcode=12811271&vcode=vt0010074",
 "currency": "EUR", "min_price": 10.00, "max_price": 180.00, "available_seats": 0,
 "sold_tickets": null, "sold_tickets_status": "NOT_PUBLISHED",
 "simulated_sold_tickets": 0, "simulated_sold_price": null, "simulation_capacity": 2000,
 "simulation_seed": "42", "simulation_method": "incremental-per-scrape-deterministic",
 "raw_source": {"evtId": 18662, "evmId": 6131, "navDescr": "Ballet", "cntTitle": "Giselle",
                "evtDateOffset2": "2026-10-19T20:00:00+02:00", "evpTicketPrices": "<zone id=\"6117\" avail=\"0\" …", …}}
```

Na rozdiel od MQTT a RabbitMQ obsahuje Kafka správa celý snapshot vrátane surových dát zdroja a posiela sa
pre každý snapshot (aj s nulovým predajom); MQTT a RabbitMQ vo v2 nesú iba predaj (`sold_tickets > 0`).

## 4.6 Zistené problémy a ich stav

Stav k 6. 12. 2026 podľa aktuálneho kódu a návodu v repozitári. Dopad uvedený v tabuľke platí pre správy
pôvodnej verzie (`schema_version 1`), teda pre všetky dáta zverejnené do 6. 12. 2026:

| # | Problém | Stav | Dopad na príjemcov |
|---|---|---|---|
| 1 | **MQTT `price_eur` nie je vždy v EUR.** Pole sa plní priamo z `price`; Ryanair z Budapešti posiela HUF (`currency = "HUF"`). | opravené v kóde (6. 12. 2026): `price_eur` je prepočet kurzom ECB (bez kurzu `null`), pôvodná cena a mena sú v `price` a `currency` | Kto číta iba `price_eur`, dostane pri BUD/Ryanair ≈ 370× vyššiu cenu (kurz ECB 363 – 374 HUF/EUR); musí kontrolovať `currency`. |
| 2 | **RabbitMQ `event_id` nie je jedinečné pre snapshot.** `theatre-<evtId>` je rovnaké pri každom scrape predstavenia. | opravené v kóde (6. 12. 2026): `theatre-<evtId>-<lascala.id>` | Deduplikácia podľa `event_id` zahodí všetky snapshoty okrem prvého. Jedinečný je pár `event_id + sold_at` alebo `bundle_id`. |
| 3 | **RabbitMQ `category` je odhad** z `min_price` (prahy 80 / 45 / 25 EUR), nie zóna zo zdroja. | čiastočne opravené (6. 12. 2026): odhad z ceny predaného lístka (`simulated_sold_price`); zóna zo zdroja sa naďalej neposiela (zámerné zjednodušenie) | Kategória nemá vzťah k sedadlu; napr. predstavenie s `min_price = 10` má vždy kategóriu 4. |
| 4 | **MQTT `ticket_id` je náhodné.** | opravené v kóde (6. 12. 2026): deterministické z `event_id` | Opakované doručenie (QoS 1) tej istej správy má rovnaké `event_id`, no iné `ticket_id`; deduplikovať treba podľa `event_id`. |
| 5 | **MQTT/RabbitMQ posielajú snapshot ako predaj** (4.3, 4.4). | opravené v kóde (6. 12. 2026): `schema_version 2`, pole `sold_tickets`, snapshoty s 0 predajom sa neposielajú | Počet správ nie je počet predaných lístkov; simulovaný predaj je len v REST (letenky) a Kafke (La Scala). |
| 6 | **MQTT zahodí správu bez logu, keď nie je spojenie**; po reštarte sa stratia nepotvrdené QoS 1 správy (4.3). | opravené v kóde (6. 12. 2026): stabilné `clientId`, súborová persistencia, buffer počas reconnectu, nedoručené správy sa logujú a počítajú | Medzery v streame; príjemca ich nevie odlíšiť od dní bez ponuky. Doplniť sa dajú iba cez REST. |
| 7 | **Návod uvádza `origin=Vienna, Austria`**, ale Kiwi ukladá `Vienna, AT` a Ryanair `Vienna`. | opravené v návode (6. 12. 2026): príklad je `Vienna, AT` | Filter podľa návodu vracia dáta Kiwi; Ryanair má `Vienna`. |
| 8 | **Návod odkazuje na `scripts/prijimac_team9.py`**, ktorý v repozitári neexistuje. V `scripts/` sú iba `prijimac_skupina1/2/6.py`, čo sú naše prijímače dát *iných* tímov (kapitola 5), nie prijímač našich dát. | opravené (6. 12. 2026): pridaný `scripts/prijimac_team9.py` podľa návodu (MQTT + RabbitMQ, deduplikácia podľa `event_id`, ack po zápise) | Skupiny môžu prijímač spustiť presne podľa návodu. |

Problémy 1, 2, 4 a 6 nemenia dáta v našej DB ani v DWH, týkajú sa iba príjemcov streamu. Opravy 1 – 6 pokrývajú
testy `MqttFlightPublisherTest`, `EcbExchangeRatesTest` a `AmqpTheatrePublisherTest` (`mvn test`). Zmena formátu
na `schema_version 2` je pre príjemcov nekompatibilná (nové pole `sold_tickets`, `price_eur` môže byť `null`,
menej správ), príjemcovia ju rozlíšia podľa `schema_version`.
