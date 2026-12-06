# 5. Zber dát od ostatných tímov a ich zhodnotenie

Kapitola opisuje prijímače dát ostatných tímov, ich uloženie do data lake-u a hodnotenie kvality prijatých dát
podľa kritérií z časti 5.2.1. Metriky v časti 5.3 vypočítal skript [`tools/eval_skupina6.py`](tools/eval_skupina6.py)
nad zjednotením dvoch behov prijímača (3.–4. 12. a 5. 12. 2026), metriky v časti 5.4 skript
[`tools/eval_skupina1.py`](tools/eval_skupina1.py) nad dátami stiahnutými 5. 12. 2026 a metriky v časti 5.6 skript
[`tools/eval_skupina2.py`](tools/eval_skupina2.py) nad dátami stiahnutými 6. 12. 2026. Skripty čítajú predvolene
landing zónu data lake-u (`datalake/landing/skupina<N>/`).
Kontinuitu, referenčnú integritu a odľahlé ceny (časť 5.2.1) počítajú `tools/eval_kontinuita.py`,
`tools/eval_referencie.py`, `tools/eval_odlahle_ceny.py` a `tools/eval_divadlo_medzery.py`.

## 5.1 Prijímače

| Skript | Skupina | Kanál → dáta | Prihlásenie | Doručenie / obnova | Výstup |
|---|---|---|---|---|---|
| `scripts/prijimac_skupina1.py` | 1 | Kafka `flights.sales` + RabbitMQ (fronta `theatre.sales.<team>`) | SASL heslo, heslo AMQP (natvrdo v kóde) | Kafka offset, AMQP ack po zápise | JSONL |
| `scripts/prijimac_skupina2.py` | 2 (Čajko, Dziak, Kontúr) | pri štarte stream histórie `di.SKUPINA2.history` (30 dní, `x-stream-offset`), potom MQTT `di/SKUPINA2/flights` (QoS 1, `clean_session=False`) + RabbitMQ `di.SKUPINA2.theatre` → fronta `reader.team9` | spoločný účet, heslo z env `SKUPINA2_PASSWORD` alebo z výzvy | MQTT trvalá relácia, AMQP ack po zápise, deduplikácia `event_id` medzi históriou a živými správami | JSONL |
| `scripts/prijimac_skupina6.py` | 6 (Faber, Dvorský, Mihalo) | REST `GET /api/v1/events?after=&type=ticket.sold` (pull, 15 min) + SSE `/api/v1/theatre/stream` (push) | bez prihlásenia | kurzor `next_after` / `stream_seq` uložený **po** zápise; `Last-Event-ID` pri reconnecte | JSONL |

Spoločný vzor všetkých prijímačov:

- **at-least-once** doručenie s **deduplikáciou podľa `event_id`**: množina videných ID sa pri štarte načíta z výstupného JSONL;
- kurzor alebo potvrdenie (ack) sa zapisuje až **po** zápise na disk, takže pád procesu nespôsobí stratu, iba duplicitu;
- výstup je append-only JSONL, ktorý prijímač zapisuje **priamo do landing zóny data lake-u**
  `datalake/landing/skupina<N>/` (cesta je odvodená od umiestnenia skriptu, kurzory ležia vedľa dát).
  Nič sa neukladá mimo data lake-u; `scripts/datalake.py ingest` z landing zóny vytvorí nemennú raw zónu
  `datalake/raw/skupina<N>/<dataset>/dt=YYYY-MM-DD/` (validácia, deduplikácia, partície podľa dňa udalosti,
  neplatné záznamy do `datalake/quarantine/`, kapitola 6.5) a z raw sa dáta načítajú do stagingu a DWH
  (kapitoly 6.10 a 7.4): `fact_external_flight_sale` 95 499 (skupina 6) + 31 948 (skupina 1) + 8 410 (skupina 2)
  riadkov, `fact_external_theatre_sale` 16 994 + 544 + 8 410 riadkov (zo skupiny 6 iba udalosti `theatre_ticket.sold`).

**Od kedy máme dáta.** Do data lake-u sa majú ukladať dáta od spustenia generátorov ostatných tímov. Skupina 6
drží celú históriu v REST API, preto prijímač pri prvom behu stiahol všetko od začiatku (10. 10. 2026) a výpadok
prijímača nič nestratí. Skupina 1 publikuje do Kafky, ktorá drží iba ≈ 8 dní, takže jej dáta máme až od
27. 11. 2026. Skupina 2 drží históriu v RabbitMQ Streame iba 30 dní; heslo sme dostali až 6. 12. 2026, takže
prijímač stiahol predaje od 6. 11. 2026. Predaje skupiny 2 z 9. 10. – 5. 11. už nie sú dostupné a v data lake-u chýbajú.

**Duplicitný kód.** `src/main/python/collect_flights_rest.py`, `collect_theatre_sse.py` a `collect_theatre_RabbitMQ.py`
sú staršie verzie tých istých prijímačov (skupina 6 a RabbitMQ s natvrdo zapísaným heslom) a
`collect_flights_kafka.py` je prázdny súbor. Odporúčanie: ponechať iba `scripts/prijimac_skupina*.py`
a staršie verzie odstrániť, aby sa heslo natvrdo zapísané v `collect_theatre_RabbitMQ.py` ďalej nešírilo.
*Stav 6. 12. 2026:* `collect_flights_rest.py`, `collect_theatre_sse.py` (staršie verzie REST/SSE časti
`prijimac_skupina6.py`) a prázdny `collect_flights_kafka.py` sú z repozitára odstránené (nič na ne neodkazovalo);
`collect_theatre_RabbitMQ.py` zatiaľ ostáva.

**Chyba nájdená pri reálnom behu (Windows).** V `prijimac_skupina6.py` zapisuje `write_cursor()` kurzor atomicky cez
`tmp.replace(path)`. Pri rýchlom prepisovaní kurzora SSE (každá udalosť) zlyhal Windows `os.replace` s
`PermissionError: [WinError 5]` (súbor kurzora krátko držal iný proces, napr. antivírus/indexer). Výnimka
`OSError` nie je zachytená (catch je iba na `requests.RequestException, ValueError`), takže **vlákno SSE
ticho skončilo**, zatiaľ čo REST bežal ďalej. Pri prvom behu sa tak stiahlo iba 778 z 5 351 udalostí.
Druhé spustenie s opakovaním pri `OSError` stiahlo zvyšok bez straty, keďže kurzor sa zapisuje až po
zápise udalosti. Oprava: zachytávať aj `OSError` a pri zápise kurzora opakovať pokus (retry).
Oprava je v `scripts/prijimac_skupina6.py`: `write_cursor()` pri `PermissionError` skúša znova (5×), SSE kurzor
sa ukladá najviac raz za 5 s (a vždy pri odpojení) a obe slučky zachytávajú aj `OSError`.

## 5.2 Čo sa podarilo zozbierať

| Skupina | Dáta | Stav |
|---|---|---|
| 6 | letenky (REST) | **95 499** predajov, 10. 10. – 3. 12. 2026 |
| 6 | divadlo (SSE) | **17 163** udalostí, 10. 10. – 5. 12. 2026 |
| 1 | letenky (Kafka) | **31 948** predajov, 27. 11. – 5. 12. 2026 |
| 1 | vstupenky (RabbitMQ) | **544** predajov, 28. 11. – 5. 12. 2026 |
| 2 | letenky (MQTT + stream histórie) | **8 410** predajov, 6. 11. – 6. 12. 2026 |
| 2 | vstupenky (RabbitMQ + stream histórie) | **8 410** predajov, 6. 11. – 6. 12. 2026 (každá spárovaná s letenkou cez `bundle_id`) |

**Ako sa zbieralo.** Skupina 6: dva behy `prijimac_skupina6.py`, 3.–4. 12. (`datalake/landing/skupina6/`) a 5. 12.
od nulového kurzora (`datalake/landing/skupina6_2026-12-05/`). Skupina 1: `prijimac_skupina1.py` spustený 5. 12.
s `TEAM = "team9"` (consumer group Kafka `team9`, fronta `theatre.sales.team9`, preto súbory `team9_*.jsonl`).
Heslá sú **natvrdo v kóde** prijímača, a teda aj v gite; odporúčané riešenie je čítať ich z premenných
prostredia ako pri skupine 2. Skupina 2: `prijimac_skupina2.py` spustený 6. 12. s názvom skupiny `team9`; pri štarte
dočítal stream histórie od začiatku (16 820 správ), potom pokračuje živými správami. Kafka číta od `earliest`, takže sme dostali
celú históriu, ktorú broker drží (od 27. 11.). Fronta RabbitMQ drží iba správy od svojho vytvorenia, prvý predaj je z 28. 11.

**Prečo je súbor skupiny 6 z 5. 12. menší (71 036 riadkov, 57 MB oproti 95 499 / 77 MB).** Nový beh začal
v prázdnom adresári, teda od kurzora `after=0`, a pri kopírovaní ešte dobiehal históriu po stránkach. Obsahuje presne
`pub_seq` 1 – 71 836 (`occurred_at` do 17. 11.). Všetkých 71 036 `event_id` je aj v starom súbore s rovnakým obsahom
aj `pub_seq` a nie je tam žiadna nová udalosť. Nejde o stratu dát ani o zmenu zdroja, ide o neukončený beh. Uložený
kurzor (70 788) je nižší než posledné `pub_seq`, lebo kurzor sa zapisuje až po celej stránke. Pri divadle je to naopak:
nový beh má 17 163 udalostí a starých 5 351 sú jeho presnou podmnožinou.

**Základ hodnotenia** je zjednotenie oboch behov deduplikované podľa `event_id`
(`eval_skupina6.py datalake/landing/skupina6 datalake/landing/skupina6_2026-12-05`). Rovnaké zjednotenie robí
ingest do raw zóny: druhý beh pridal 0 nových a 71 036 + 17 163 duplicitných záznamov, 0 konfliktov
(rovnaký `event_id` s iným obsahom) a 0 záznamov v karanténe (kapitola 6.5, `datalake/_catalog/ingest_log.jsonl`).
Prakticky ide o letenky zo 3.–4. 12. a divadlo z 5. 12.

### 5.2.1 Rámec hodnotenia: kritériá, merania a prahy

Dáta hodnotíme podľa dimenzií kvality dát. Každé kritérium má presne určené meranie nad landing/raw dátami
a stupnicu **0 – 2** (2 = splnené, 1 = čiastočne, 0 = nesplnené). Ak má tím dva streamy, rozhoduje **horší**
z nich (DWH musí zvládnuť oba). Výsledky sú v časti 5.5, merania v častiach 5.3 a 5.4. Riadky o kontinuite
(percentily medzier, pokrytie hodín a slotov), väzbe `linked_performances` a extrémoch cien nie sú výstupom
`eval_*.py`; vypočítali sa samostatne nad tými istými landing súbormi (medzery = rozdiely zoradených časov udalosti,
pokrytie = počet hodín alebo 15-min slotov s aspoň jednou udalosťou / všetky v rozsahu prvá – posledná udalosť).

| # | Kritérium (váha) | Meranie (nástroj) | 2 | 1 | 0 |
|---|---|---|---|---|---|
| K1 | úplnosť (15) | `NULL` v povinných poliach (profil v `_catalog/catalog.md`, `eval_*.py`); prítomnosť polí nutných pre fakt: čas, cena, mena, množstvo, let/predstavenie | 0 `NULL` v povinných poliach, všetky polia faktu prítomné | chýba 1 pole faktu | chýbajú ≥ 2 polia faktu |
| K2 | jedinečnosť (10) | duplicity `event_id` v rámci behu a obchodného kľúča (`booking_id`, `order_id`; skupina 1: rovnaký obsah s iným `event_id`) – `eval_*.py`; konflikty kľúča pri ingeste | 0 | < 0,1 % | ≥ 0,1 % |
| K3 | validita (10) | nečitateľný JSON; validačné pravidlá ingestu (typ `event_id`, ISO 8601, `schema_version`, cena ≥ 0, tabuľka v 6.5) → počet v karanténe | 0 | < 0,1 % | ≥ 0,1 % |
| K4 | konzistencia (15) | vnútorná aritmetika (`total = cena × počet`, `sold ≤ total`, obsadenosť rastie o `pax`) a referenčná (`linked_performances` → `performance.added`, `performance_id` → názov a začiatok, `flight_id` ↔ linka/letisko/dátum) | ≤ 0,01 % porušení | viac porušení alebo nejednotné kódovanie tej istej hodnoty | systematické porušenia |
| K5 | včasnosť a kontinuita (15) | medzery medzi udalosťami (p50/p95/max), pokrytie 15-min slotov a hodín podľa času udalosti; spätné doplnenie výpadku | žiadna medzera > 3 h, pokrytie hodín ≥ 99 % | výpadok ≤ 24 h alebo doplnený spätne | výpadok > 24 h bez spätného doplnenia |
| K6 | vierohodnosť (10) | rozsah a medián cien po dopravcoch, extrémy nad Q3 + 3·IQR, denný objem a jeho tvar, odlíšenie simulovaných dát | realistické rozdelenie, simulácia označená | hodnoty realistické, tok zjavne umelý | nerealistické hodnoty |
| K7 | súlad s dokumentáciou, stabilita schémy (5) | porovnanie polí a typov udalostí s dokumentáciou; počet `schema_version` v katalógu | presne podľa dok., 1 verzia | drobné odchýlky alebo nespätne kompatibilná zmena verzie | dokumentácia chýba |
| K8 | dostupnosť a sémantika doručenia (10) | protokol, replay histórie, kurzor/offset, kľúč pre deduplikáciu; overené druhým behom prijímača a ingestom | replay celej histórie + kurzor + `event_id` | replay obmedzený (dni) | dáta prakticky nedostupné |
| K9 | kvalita dokumentácie (5) | kanál, schéma, sémantika doručenia, príklady | všetko | časť | žiadna |
| K10 | bezpečnosť (5) | autentifikácia, šifrovanie, kde sú tajomstvá, oddelenie účtov | heslo mimo kódu, TLS, účet na tím | čiastočne | heslo v kóde a nešifrovaný prenos na verejnej IP |

**Skóre** tímu = Σ váha × body / 2, teda 0 – 100. Najväčšie váhy majú úplnosť, konzistencia a kontinuita,
lebo priamo rozhodujú, či sa z dát dajú počítať denné tržby a drill-across v DWH (kapitoly 7.4 a 8).

**Čo sa merať nedá.** Latenciu producent → prijímač nevieme zmerať: prijímače neukladajú čas prijatia
a v dátach skupiny 6 je `occurred_at` zhodný s `booked_at` (95 499 z 95 499) aj so `sold_at` (16 994 z 16 994),
skupina 1 posiela iba `sold_at`. Čerstvosť je preto daná intervalom doručenia: REST skupiny 6 sťahujeme každých
15 min, SSE je push, skupina 1 publikuje letenky v dávkach každých 15 min. Odporúčanie: prijímač má ku každému
záznamu pridať `received_at`, potom sa dá latencia merať ako `received_at − occurred_at`.

## 5.3 Zhodnotenie dát skupiny 6 (z reálnych dát)

**Letenky, REST `ticket.sold` (schéma v2):**

| Metrika | Výsledok |
|---|---|
| riadkov / unikátnych `event_id` / unikátnych `booking_id` | 95 499 / 95 499 / 95 499, **bez duplicít** |
| nečitateľné riadky JSON | 0 |
| `pub_seq` 1 – 96 666, chýbajúce čísla | 1 167, čo sú udalosti `flight.departed`, ktoré prijímač filtruje (`type=ticket.sold`); nejde o stratu |
| zdroje letov | `google_flights` 61 530, `ryanair` 33 969 |
| trasy / lety (`flight_key`) | 205 / 7 411 (najčastejšie VIE→LHR, PRG→LGW, BUD→LGW) |
| mena | iba EUR |
| `total = fare_per_pax × pax` | platí vo **všetkých** riadkoch |
| `seats_sold_after ≤ seats_total`, `load_factor_after = sold/total` | platí vo všetkých riadkoch |
| `seats_sold_after` v rámci letu | rastie presne o `pax` (0 výnimiek), iba **1×** klesne |
| predaj po odlete, záporné ceny | 0 |
| prázdne hodnoty | iba `flight_number` (27 759 z 95 499, len `google_flights`) |
| `fare_per_pax ≠ observed_price` | 28 436 riadkov, iba pri `fare_type` PLUS/REGULAR (priemerne × 1,33); príplatok za tarifu, nie chyba |
| výpadok | 5. 11. 07:58 – 8. 11. 09:19 UTC (73,3 h); 9. 11. nasleduje 5 949 predajov (≈ 3,5 × bežný deň) |
| `occurred_at` vs. `booked_at` | zhodné vo všetkých 95 499 riadkoch; výpadok sa **nedopĺňa spätne**, predaje z 6. – 7. 11. neexistujú, 9. 11. sú nové predaje |
| kontinuita | medzera medzi predajmi p50 0,4 min, p95 2,5 min, p99 6,7 min, max 73,3 h (jediná > 1 h); pokrytie hodín 1 237 / 1 310 (94,4 %), chýbajúcich 73 hodín je presne výpadok; 15-min sloty 4 877 / 5 237 (93,1 %) |
| `pub_seq` vs. `occurred_at` | `occurred_at` v poradí `pub_seq` nikdy neklesá (0 inverzií) |
| ceny `fare_per_pax` | 14,23 – 1 407 EUR, medián 81,27; nad Q3 + 3·IQR (375 EUR) 1 363 riadkov (1,4 %), z toho 1 311 `google_flights`, prevažne do LHR (sieťoví dopravcovia); 1 270 z nich má rovnako vysokú `observed_price`, ide teda o pozorované ceny, nie chybu |
| väzba na divadlo | 127 768 odkazov `linked_performances` na 67 predstavení, **0** bez zodpovedajúceho `performance.added` |
| bežný objem | ≈ 1 400 – 1 800 predajov/deň |

**Divadlo, SSE (schéma v1):**

| Metrika | Výsledok |
|---|---|
| udalostí / unikátnych `event_id` | 17 163 / 17 163, `stream_seq` 1 – 17 163 **bez medzier** |
| typy | `performance.added` 67, `performance.changed` 83 (75× `status`), `performance.closed` 19, `theatre_ticket.sold` 16 994 |
| pôvod | `observed` (Ticketmaster) 150, `simulated` 16 994 (+ 19 `performance.closed`); každá udalosť nesie `data_origin` |
| miesto | iba London Coliseum, 67 predstavení |
| predaje | 37 378 vstupeniek, 1 – 4 na objednávku, 4 sekcie (Stalls … Balcony), 18 – 125,40 GBP (priemer 69,55) |
| `total = price_per_ticket × tickets`, `seats_sold_after ≤ seats_total`, predaj pred predstavením | platí vo všetkých riadkoch |
| mena predajov | GBP (pri letenkách EUR) |
| rozsah | 10. 10. – 5. 12. 2026 13:30 UTC, stream beží ďalej |
| výpadky | 10. 10. – 12. 10. (53,6 h, pred štartom predajov) a 5. 11. – 8. 11. (73,3 h, **ten istý** ako pri letenkách); 9. 11. 1 217 udalostí (≈ 3,5 × bežný deň) |
| `occurred_at` vs. `sold_at` | zhodné vo všetkých 16 994 predajoch; výpadok sa ani tu nedopĺňa spätne |
| kontinuita predajov | medzera p50 2,2 min, p95 13,7 min, p99 36,8 min; mimo výpadku najviac 3,5 h (27. 11. v noci); pokrytie hodín 1 192 / 1 296 (92,0 %): 73 hodín výpadok, ďalších 31 prázdnych hodín je iba medzi 01:00 a 05:59 UTC (nočný útlm) |
| referenčná integrita | každý predaj má `performance.added` svojho predstavenia (0 sirôt), 0 predajov po `performance.closed` |
| bežný objem | ≈ 230 – 370 udalostí/deň |

Stream od 27. 10. nestál. Prvý beh prijímača sa zastavil na `stream_seq` 5 351 pre chybu opísanú v 5.1 a nový beh
od toho istého čísla plynule pokračuje (prvá ďalšia udalosť je z 27. 10. 22:51).

**Hodnotenie:**

- **Silné stránky:** jednoznačné `event_id` (UUID) aj monotónny kurzor; konzistentné aritmetické vzťahy;
  explicitné odlíšenie pozorovaných a simulovaných dát (`data_origin`); väzba letenka ↔ predstavenie
  (`linked_performances`); stručná a presná dokumentácia (2 strany, ukážky kódu, pravidlá kurzora a deduplikácie).
- **Slabé stránky:**
  - Rôzne meny medzi streamami (EUR / GBP).
  - Typy `theatre_ticket.sold` a `performance.closed` dokumentácia nespomína (uvádza iba `performance.*`).
  - Spoločný 73-hodinový výpadok oboch streamov (5. – 8. 11.). Keďže `occurred_at` = `booked_at` / `sold_at`
    v každom riadku, predaje z výpadku sa nedajú obnoviť ani zmenou časového stĺpca: 6. a 7. 11. chýbajú
    (v raw nie sú partície `dt=2026-11-06`, `dt=2026-11-07`) a 9. 11. je umelá špička. Pri denných analýzach
    treba tieto dni označiť alebo vylúčiť.
  - Zmena formátu na v2 (10. 10.) vyžadovala zahodiť staré dáta.
  - Úplné stiahnutie histórie cez REST trvá dlho (stránky po 5 000, prijímač zapisuje po udalosti); beh z 5. 12.
    nebol pri kopírovaní dokončený.

## 5.4 Zhodnotenie dát skupiny 1 (z reálnych dát)

Skupina 1 nemá dokumentáciu; formát sme odvodili z prijatých správ. Obe správy majú `schema_version` 1
a plochú štruktúru bez obálky.

**Letenky, Kafka `flights.sales`:**

| Metrika | Výsledok |
|---|---|
| riadkov / unikátnych `event_id` | 31 948 / 31 948, **bez duplicít**, 0 nečitateľných riadkov |
| polia | `event_id, flight_id, airline, airline_name, origin_airport, destination_airport, departure_at, arrival_at, price, sold_at, schema_version`; **žiadne prázdne hodnoty** |
| rozsah `sold_at` | 27. 11. 02:45 – 5. 12. 13:30 UTC, **bez výpadku** (812 z 812 15-minútových slotov) |
| objem | presne každých 15 min dávka ≈ 40 predajov s takmer rovnakým `sold_at` (medián 40, max 47 na minútu), ≈ 3 840/deň, aj v noci |
| kontinuita | najväčšia medzera medzi predajmi 0,3 h (= jedna dávka); pokrytie hodín 204 / 204 a 15-min slotov 812 / 812 (100 %) |
| aerolinky | 9 kódov: FR 14 701, U2 10 505, RK 3 794, MW 2 410, DE 321, KL 126, EI 43, BA 33, EC 15 |
| trasy / lety (`flight_id`) | 18 / 375; z 6 letísk (EDI, HHN, DUB, AMS, GLA, FRA) do Londýna, 72 % na STN |
| cena | 15 – 168, medián 29, iba celé čísla (107 rôznych hodnôt); 0 záporných ani extrémnych |
| mena | **chýba** (pole `currency` nie je) |
| konzistencia | `flight_id` = `<linka><číslo>-<origin>-<dátum odletu>` sedí vo všetkých riadkoch; prílet > odlet (55 – 95 min); predaj po odlete 0; časy a letiská v rámci letu sa nemenia |
| vývoj ceny | 105 z 373 letov s viacerými predajmi mení cenu (až 3,8×) |
| poradie | `sold_at` v súbore klesne 15× (poradie v Kafke nie je chronologické) |
| predstih | 0,1 – 117 dní (medián 24); odlety 27. 11. 2026 – 28. 3. 2027 |

**Vstupenky, RabbitMQ `theatre.sales.team9`:**

| Metrika | Výsledok |
|---|---|
| riadkov / unikátnych `event_id` | 544 / 544, bez duplicít |
| polia | `event_id, performance, performance_id, show_start, price, sold_at, schema_version`; bez miesta, sekcie, počtu vstupeniek aj meny |
| rozsah / objem | 28. 11. 13:35 – 5. 12. 13:20, najviac 1 predaj za 15 min, 544 zo 672 slotov (81 %, ≈ 77/deň); prázdne sloty sú rovnomerne rozložené, nejde o výpadok |
| kontinuita | medzera p50 15 min, p95 30 min, max 1,2 h (3 medzery > 1 h); pokrytie hodín 169 / 169 (100 %) |
| inscenácie / predstavenia | 10 / 90 (`Purpose` 315, `The Afronauts` 138 …); `performance_id` jednoznačne určuje názov a začiatok |
| cena | 0 – 119,93, medián 29,94; 12× `0.0` a 6× `null`, vždy pri bezplatných podujatiach (Touch Tour, Writers' Card) |
| konzistencia | predaj po začiatku predstavenia 0; predstih 0 – 90 dní |

**Hodnotenie:**

- **Silné stránky:** čisté dáta (bez duplicít, chýb parsovania a prázdnych polí pri letenkách); jedna schéma;
  súvislý tok bez výpadku; reálne kódy aeroliniek a letísk; čitateľný a kontrolovateľný `flight_id`; ceny letu sa
  v čase menia, takže sú použiteľné na analýzu „kedy kúpiť“; Kafka od `earliest` umožnila stiahnuť históriu.
- **Slabé stránky:**
  - Chýba dokumentácia aj pole meny (pri vstupenkách nevieme, či ide o GBP alebo EUR).
  - Heslá prijímača natvrdo v kóde; Kafka beží bez TLS (`SASL_PLAINTEXT`) na verejnej IP.
  - Krátka história: letenky 8,5 dňa, vstupenky 7 dní; staršie dáta už broker nedrží.
  - Umelý tok: dávka ≈ 40 predajov každých 15 min, ≈ 3 840/deň bez denného cyklu; ceny iba celé čísla.
  - Vstupenky bez miesta, sekcie a počtu kusov; bezplatné podujatia raz ako `0.0`, raz ako `null`.
  - Iba 18 trás, všetky do Londýna; poradie správ v Kafke nie je chronologické, preto treba radiť podľa `sold_at`.

## 5.5 Porovnanie skupín

| | Skupina 6 | Skupina 1 | Skupina 2 |
|---|---|---|---|
| kanály | REST pull + SSE push | Kafka + RabbitMQ | MQTT + RabbitMQ |
| prihlásenie | žiadne | heslo natvrdo v kóde | heslo z env alebo výzvy |
| história | celá (REST `after=0`, SSE `Last-Event-ID`) | Kafka od 27. 11., fronta od vytvorenia | stream 30 dní: 6. 11. – 6. 12. |
| objem leteniek / vstupeniek za deň | ≈ 1 400 – 1 800 / ≈ 230 – 370 | ≈ 3 840 / ≈ 77 | ≈ 160 – 460 párov letenka + vstupenka |
| bohatosť schémy | vysoká (obálka, tarify, obsadenosť, väzba na predstavenie) | nízka (cena, let, čas) | stredná (zdroj, dopravca, prestupy, kategória, miesto; `bundle_id`) |
| mena | EUR / GBP, uvedená | neuvedená | EUR (`price_eur` + `currency`) |
| duplicity, chyby, karanténa | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| výpadky | 73 h (5. – 8. 11.) | žiadny (za 8,5 dňa) | žiadny (98,9 % slotov, max. 30 min) |
| dokumentácia | áno, presná | nie | áno, PDF so skriptom; 2 rozpory s dátami |

**Matica výsledkov** podľa kritérií z 5.2.1 (body 0 – 2, v zátvorke rozhodujúca hodnota):

| Kritérium (váha) | Skupina 6 | Skupina 1 | Skupina 2 |
|---|---|---|---|
| K1 úplnosť (15) | **2** – 0 `NULL` v povinných poliach (`flight_number` 27 759× `NULL` je voliteľné), mena, počet aj miesto prítomné | **0** – vstupenky bez meny, počtu kusov aj miesta; letenky bez meny; `price` 6× `NULL` | **2** – 0 `NULL` okrem `flight_number` (2 099×, 25 %, iba zdroje Austrian.com a Aviasales); mena, miesto aj kategória prítomné |
| K2 jedinečnosť (10) | **2** – 0 duplicít `event_id` / `booking_id`; 88 199 opakovaných doručení pri ingeste, všetky obsahovo zhodné (0 konfliktov) | **2** – 0 duplicít `event_id`, 0 rovnakých obsahov s iným `event_id` | **2** – 0 duplicít `event_id`, to isté miesto predané 0×; `ticket_id` sa opakuje 5 203× (id ponuky, nie predaja) |
| K3 validita (10) | **2** – 0 nečitateľných, 0 v karanténe zo 112 662 | **2** – 0 nečitateľných, 0 v karanténe z 32 492 | **2** – 0 nečitateľných, 0 v karanténe zo 16 820; 1 podozrivý kód letiska `BSZ` |
| K4 konzistencia (15) | **2** – 1 porušenie (pokles `seats_sold_after`) z 95 499 = 0,001 %; aritmetika a väzby 0 porušení | **1** – 0 porušení `flight_id`, `performance_id`, časov; aritmetika sa overiť nedá (chýba počet), bezplatné podujatie raz `0.0`, raz `null` | **2** – 8 410 z 8 410 leteniek má vstupenku s rovnakým `bundle_id` a `sold_at`; prílet 3 – 48 h pred predstavením (0 mimo); predaj po odlete či začiatku 0×; 3 predstavenia zmenili názov |
| K5 včasnosť, kontinuita (15) | **0** – výpadok 73,3 h bez spätného doplnenia, pokrytie hodín 94,4 % | **2** – max. medzera 0,3 h (letenky) a 1,2 h (vstupenky), pokrytie hodín 100 % | **2** – 1 502 z 1 519 slotov 6:00 – 18:00 (98,9 %), max. medzera 30 min, 0 dní bez predaja |
| K6 vierohodnosť (10) | **2** – ceny 14 – 1 407 EUR, extrémy 1,4 % zodpovedajú pozorovaným cenám; `data_origin` odlišuje simuláciu | **1** – ceny reálne (medián FR 23, DE 140; mena neuvedená), ale tok 40 predajov / 15 min bez denného cyklu, iba celé čísla | **1** – ceny letov 11 – 1 086 EUR podľa zdroja (Aviasales medián 53, eSky 278), ale umelý rozvrh 6:00 – 18:00 a kategória 1 patrí k najlacnejším (medián 15 EUR) |
| K7 súlad s dok., schéma (5) | **1** – 2 nezdokumentované typy udalostí; 1 verzia na stream (v2 95 499, v1 17 163), prechod na v2 nespätne kompatibilný | **0** – dokumentácia chýba (schéma stabilná, v1 32 492×) | **1** – polia presne podľa dok. (v1 16 820×), ale „1 – 5 párov“ v slote vs. až 19 a „kategória 1 = najdrahšia“ vs. dáta |
| K8 dostupnosť, doručenie (10) | **2** – REST `after=0` a SSE `Last-Event-ID` prehrajú celú históriu; `pub_seq` / `stream_seq` + `event_id` | **1** – Kafka ≈ 8 dní, fronta iba od vytvorenia, bez poradového čísla | **1** – stream prehrá 30 dní (overené), staršie predaje (9. 10. – 5. 11.) sú stratené |
| K9 dokumentácia (5) | **2** – 2 strany, príklady, pravidlá kurzora a deduplikácie | **0** – žiadna | **2** – PDF, skript prijímača, skript histórie, riešenie chýb |
| K10 bezpečnosť (5) | **1** – bez autentifikácie (verejné čítanie), tajomstvá nie sú potrebné | **0** – heslá v kóde, `SASL_PLAINTEXT` na verejnej IP | **1** – TLS a heslo z premennej prostredia, ale jeden účet pre všetky skupiny |
| **Skóre (0 – 100)** | **80** | **52,5** | **85** |

Výpočet: skupina 6 = 15 + 10 + 10 + 15 + 0 + 10 + 2,5 + 10 + 5 + 2,5 = 80; skupina 1 = 0 + 10 + 10 + 7,5 + 15 + 5
+ 0 + 5 + 0 + 0 = 52,5; skupina 2 = 15 + 10 + 10 + 15 + 15 + 5 + 2,5 + 5 + 5 + 2,5 = 85. Pri rovnakých váhach
(10 × 10) vychádza skupina 2 a skupina 6 zhodne 80, skupina 1 45. Poradie skupín 2 a 6 teda **závisí od váh**:
skupina 2 vedie vďaka kontinuite (K5), skupina 6 vďaka dĺžke histórie (K8); skupina 1 je posledná pri oboch voľbách.

**Zdôvodnenie.** Na analýzu je najvhodnejšia skupina 6: dlhá história, bohatá schéma bez chýb a so
skontrolovateľnými väzbami; jej jediná zásadná slabina je 73-hodinový výpadok, ktorý treba v denných analýzach
vylúčiť. Skupina 1 má čisté a súvislé dáta, ale bez meny, počtu kusov a dokumentácie, s krátkou históriou
a slabým zabezpečením, preto sa jej ceny v DWH neprepočítavajú na EUR (kód `XXX`, kapitola 7.4). Skupina 2 má
najčistejšie a najlepšie previazané dáta (každý predaj = letenka + vstupenka, EUR, bez výpadku), ale iba 31 dní
histórie a zjavne umelý rozvrh predajov; na otázku sezóny (december) preto stačí menej ako skupina 6.

## 5.6 Skupina 2 (Čajko, Dziak, Kontúr)

Dokumentácia je PDF „Pripojenie na stream SKUPINA2“ (9. 10. 2026) so skriptom prijímača a skriptom na dočítanie
histórie. Skupina 2 predáva **balíky**: letenku do Mníchova (MQTT) a vstupenku do Bayerische Staatsoper (RabbitMQ),
obe s rovnakým `bundle_id`. Heslo k spoločnému účtu sme dostali 6. 12. 2026.

**Ako sa zbieralo.** `prijimac_skupina2.py` podľa návodu, rozšírený o dočítanie histórie pri štarte:
najprv číta stream `di.SKUPINA2.history` od `x-stream-offset = first` (alebo od zadaného dňa), až potom otvorí MQTT
a frontu `reader.team9`, takže naraz drží najviac jedno AMQP spojenie, ako žiada návod. História a živé správy sa
prekrývajú, preto sa každé `event_id` zapíše iba raz (množina sa pri štarte načíta zo súborov v landing zóne).
Prvý beh: 16 820 správ z histórie, 0 duplicít; ingest do raw 8 410 + 8 410 záznamov, 0 v karanténe (1,4 s).

**Letenky, MQTT `di/SKUPINA2/flights`** (`eval_skupina2.py`):

| Metrika | Výsledok |
|---|---|
| riadkov / unikátnych `event_id` | 8 410 / 8 410, bez duplicít; 1 schéma, `schema_version` 1 |
| rozsah | predaj 6. 11. 07:15 – 6. 12. 18:00 (31 dní = 30-dňová história + živé správy), odlet 6. 11. 2026 – 31. 1. 2027 |
| trasy | 63 letísk → MUC; FRA 1 941, HAM 1 640, DUS 1 291, VIE 1 005, BUD 458; `BSZ` (1×, Ajet z Aviasales) je kód letiska na Aljaške, teda chyba zdroja |
| zdroje | eSky.sk 6 311, Austrian.com 1 558, Aviasales (Travelpayouts API) 541 |
| prázdne polia | `flight_number` 2 099× (25 %), iba pri Austrian.com a Aviasales; ostatné polia vždy vyplnené |
| dopravcovia | 46 hodnôt `airline`, 600× codeshare ako zoznam („Austrian Airlines, Lufthansa“); kód IATA je len v `flight_number` |
| `ticket_id` | 3 207 unikátnych z 8 410 → je to id ponuky, nie predaja; kľúčom je `event_id` |
| cena | 11 – 1 086,14 EUR, medián 268,67; medián podľa zdroja: eSky 278,40, Austrian.com 291,32, Aviasales 53,00 |
| konzistencia | odlet pred predajom 0×, predstih 0 – 60 dní (medián 11); prílet po odlete vždy |

**Vstupenky, RabbitMQ `reader.team9`:**

| Metrika | Výsledok |
|---|---|
| riadkov / unikátnych `event_id` | 8 410 / 8 410, bez duplicít, bez prázdnych polí, mena vždy EUR |
| predstavenia | 124 (`perf_id`), 16 miest konania, typy Oper 5 223, Konzert 1 138, Extra 737, Ballett 662 …; najčastejšie *La Bohème* 1 523, *La Traviata* 1 329 |
| zmeny popisu | 3 `perf_id` zmenili názov (napr. dirigent *Robin Ticciati* → *Thomas Søndergård*); v DWH SCD 1, platí posledný |
| miesta | to isté miesto (`perf_id`, `category`, `seat_no`) predané 0× viackrát |
| cena podľa kategórie | medián 1: 15, 2: 115, 3: 95, 4: 40, … 8: 11 EUR; **kategória 1 je jedna z najlacnejších**, hoci podľa návodu je najdrahšia |
| konzistencia | predaj po začiatku predstavenia 0× |

**Väzba letenka – vstupenka a kontinuita:**

| Metrika | Výsledok |
|---|---|
| páry `bundle_id` | 8 410 z 8 410 leteniek má vstupenku, 0 vstupeniek bez letenky, 0 `bundle_id` s 2 letenkami; `sold_at` v páre rovnaký vždy |
| prílet → začiatok predstavenia | 3,0 – 48,0 h, mimo intervalu z návodu 0× |
| rozvrh | 1 502 z 1 519 slotov 6:00 – 18:00 po 15 min (98,9 %), 0 predajov mimo plánu; chýba 5 slotov na začiatku okna histórie (6. 11.) a 12 jednotlivých |
| veľkosť dávky | 1 – 19 párov v slote, 44 % slotov (668 z 1 502) má viac ako 5 párov (návod: 1 – 5) |

**Hodnotenie:**

- **Silné stránky:**
  - Najlepšie previazané dáta zo všetkých tímov: každý predaj je letenka + vstupenka s overiteľnou väzbou
    (`bundle_id`, rovnaký čas predaja, prílet 3 – 48 h pred predstavením).
  - Bez duplicít, chýb a výpadkov; ceny v EUR, takže sa dajú priamo porovnať s naším martom.
  - Stream histórie umožnil stiahnuť dáta aj po 4 týždňoch: bez neho by sme mali iba živé správy od 6. 12.
  - Dokumentácia s hotovým prijímačom, skriptom histórie a tabuľkou chýb.
- **Slabé stránky:**
  - História iba 30 dní: predaje z 9. 10. – 5. 11. sú stratené (u skupiny 6 je k dispozícii celá história).
  - Umelý rozvrh 6:00 – 18:00 každých 15 min a dávky až 19 párov (návod uvádza 1 – 5).
  - Kategória 1 má mediánovú cenu 15 EUR, teda opak „1 = najdrahšia“ z návodu; s cenou kategórie preto nepracujeme.
  - `event_id` nie je UUID (`flight-<n>`), `ticket_id` nie je unikátny a kód aerolinky chýba pri 25 % leteniek;
    v DWH ich riešime deterministickým UUID, kľúčom `event_id` a mapovaním názvu dopravcu (kapitola 7.4).
  - Jeden spoločný účet pre všetky skupiny: rovnaký `client_id` u dvoch skupín sa navzájom odpája.
