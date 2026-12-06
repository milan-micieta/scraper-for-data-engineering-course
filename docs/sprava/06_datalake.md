# 6. Data lake

Data lake je súborový, na lokálnom disku (`datalake/`, mimo Gitu
okrem katalógu), bez Sparku a objektového úložiska. Spravuje ho skript [`scripts/datalake.py`](../../scripts/datalake.py)
(iba štandardná knižnica Pythonu, príkazy `ingest`, `catalog`, `verify`). Typované a modelované zóny sú v Postgrese
(schémy `staging` a `dwh`). Všetky čísla v tejto kapitole sú z reálneho behu 6. 12. 2026.

## 6.1 Zóny a ich kontrakty

```mermaid
flowchart LR
    subgraph SRC[Zdroje]
        K[Kiwi.com, Ryanair, La Scala<br/>→ Postgres public] 
        T6[Skupina 6 REST + SSE] & T1[Skupina 1 Kafka + AMQP] & T2[Skupina 2 MQTT + AMQP]
        ECB[ECB eurofxref-hist]
    end
    subgraph LND["LANDING – append-only"]
        LE[/landing/lascala/lascala.csv<br/>landing/flights/flight_prices.sql/]
        LJ[/landing/skupina1, skupina2, skupina6/*.jsonl<br/>+ kurzory prijímačov/]
        LC[/dwh/flights/00_ecb_rates.sql/]
    end
    subgraph RAW["RAW – nemenné"]
        R[/raw/&lt;zdroj&gt;/&lt;dataset&gt;/dt=YYYY-MM-DD/<br/>part-&lt;run_id&gt;.jsonl|csv + manifest/]
        Q[/quarantine/&lt;zdroj&gt;/&lt;dataset&gt;/]
        C[/_catalog: catalog.json, ingest_log.jsonl/]
    end
    subgraph STG["STAGING – Postgres"]
        S1[(staging.flight_prices)]
        S2[(staging.team6_raw, team1_raw, team2_raw → typované<br/>staging.load_log)]
        S4[(staging.lascala, lascala_zone)]
        S3[(staging.ecb_rate)]
    end
    subgraph DWH["DWH – STAR"]
        D1[(fact_flight_snapshot)]
        D3[(fact_external_flight_sale<br/>fact_external_theatre_sale)]
        D2[(fact_lascala_snapshot)]
    end
    K -->|export| LE
    T6 & T1 & T2 -->|prijímače| LJ
    ECB --> LC
    LE & LJ & LC -->|datalake.py ingest| R
    R -.->|neplatné| Q
    R -.->|metadáta| C
    R -->|COPY FROM PROGRAM| S2
    R -->|\copy FROM PROGRAM| S4
    R -.->|archív, replay| S1
    LC --> S3
    S1 --> D1
    S2 & S3 --> D3
    S4 --> D2
```

| Zóna | Umiestnenie | Kto zapisuje | Meniteľnosť | Formát | Retencia | Prístup |
|---|---|---|---|---|---|---|
| **landing** | `datalake/landing/<zdroj>/` | prijímače `scripts/prijimac_skupina*.py` (online), ručný export z produkčnej DB | iba pridávanie na koniec; kurzory prijímačov sa prepisujú | tak, ako prišlo: JSONL, CSV, SQL dump | kým beží prijímač (z JSONL si pri štarte načíta videné `event_id`); potom sa smie rotovať | zápis: prijímač; čítanie: ingest |
| **raw** | `datalake/raw/<zdroj>/<dataset>/dt=YYYY-MM-DD/` | iba `datalake.py ingest` | **nemenné**: súbor sa zapíše raz, potom je read-only; nové dáta = nový part-súbor | JSONL / CSV bajtovo zhodné so záznamom v landing + manifest JSON | natrvalo (zdroj pravdy, z ktorého sa dá všetko znova postaviť) | zápis: ingest; čítanie: staging loadery, analytici |
| **quarantine** | `datalake/quarantine/<zdroj>/<dataset>/run-<run_id>.jsonl` | `datalake.py ingest` | iba pridávanie | JSONL: dôvod, landing súbor a riadok, pôvodný záznam | 90 dní po vyriešení príčiny | tím (ručná kontrola) |
| **_catalog** | `datalake/_catalog/` | `datalake.py ingest` / `catalog` | `catalog.*` sa prepočíta, `ingest_log.jsonl` iba pridávanie | JSON, Markdown, JSONL; `state/` = offsety a kľúče | natrvalo; `catalog.*` a `ingest_log.jsonl` sú v Gite | všetci |
| **staging** | Postgres `staging` | SQL loadery `dwh/team*/01_load_staging.sql`, `dwh/lascala/03_*`, `dwh/flights/00, 03_*` | zahodí sa a postaví znova pri každom načítaní; `staging.load_log` iba pridávanie | typované tabuľky + `jsonb` 1:1 | kedykoľvek odvoditeľné z raw | ETL |
| **dwh** (curated / serving) | Postgres `dwh` | ETL `dwh/*/02_etl.sql` | full reload v transakcii, kontroly kvality pred COMMIT (pri chybe ROLLBACK); inkrementálna varianta v 7.5.2 | STAR schémy (kapitola 7) | odvodené | analýzy, pohľady `v_*` |

Prečo samostatný **landing**: prijímač potrebuje súbor, do ktorého pridáva a z ktorého pri reštarte obnoví
deduplikáciu, a kurzory, ktoré prepisuje. Raw musí byť nemenný. Pred zavedením zón zapisovali prijímače priamo
do `datalake/raw/`, takže raw obsahoval meniteľné kurzory, dva prekrývajúce sa behy skupiny 6 a jeden useknutý
záznam. Landing tieto vlastnosti oddeľuje od raw.

## 6.2 Adresárová štruktúra a pomenovanie

Skutočný stav (skrátené, `…` = ďalšie partície):

```text
datalake/
├── landing/
│   ├── skupina6/            team6_flight_sales.jsonl (77 MB), team6_theatre_sales.jsonl, team6_rest.cursor, team6_sse.cursor
│   ├── skupina6_2026-12-05/ druhý beh prijímača od nulového kurzora (podmnožina, kapitola 5.2)
│   ├── skupina1/            team9_flight_sales.jsonl, team9_theatre_sales.jsonl
│   ├── skupina2/            skupina2_letenky.jsonl, skupina2_vstupenky.jsonl
│   ├── lascala/             lascala.csv (686 MB, export public.lascala)
│   └── flights/             flight_prices.sql (66 MB, INSERT dump public.flight_prices)
├── raw/
│   ├── skupina6/flight_sales/dt=2026-10-10/part-20261206T162304Z.jsonl
│   │                                       part-20261206T162304Z.manifest.json
│   │   … dt=2026-12-03/                    (53 partícií; 6. a 7. 11. chýbajú = výpadok zdroja)
│   ├── skupina6/theatre_events/dt=…        (54)
│   ├── skupina1/flight_sales/dt=…          (9),  skupina1/theatre_sales/dt=… (8)
│   ├── skupina2/flight_sales/dt=…          (31), skupina2/theatre_sales/dt=… (31)
│   ├── lascala/snapshots/dt=2026-10-13/part-20261206T162304Z.csv … (22)
│   ├── flights/flight_prices/dt=…          (37)
│   └── ecb/rates/month=2026-09 … month=2026-11 (3)
├── quarantine/lascala/snapshots/run-20261206T162304Z.jsonl
└── _catalog/
    ├── catalog.json, catalog.md            (v Gite)
    ├── ingest_log.jsonl                    (v Gite, lineage behov)
    └── state/offsets.json, <zdroj>__<dataset>.keys   (mimo Gitu)
```

Konvencie:

- **dataset** = `<zdroj>/<dataset>`: zdroj je tím alebo systém (`skupina6`, `skupina1`, `skupina2`, `lascala`, `flights`, `ecb`),
  dataset je obchodná entita (`flight_sales`, `theatre_events`, …), nie názov súboru prijímača. Napr.
  `landing/skupina1/team9_*.jsonl` (team9 = názov nášho konzumenta) je v raw `skupina1/flight_sales`.
- **partícia** `dt=YYYY-MM-DD` (štýl Hive, čitateľný aj pre Spark/Athena/DuckDB) podľa **UTC dňa času udalosti**;
  pri 47 kurzoch ECB `month=YYYY-MM`, aby nevzniklo 47 malých súborov.
- **part-súbor** `part-<run_id>.<jsonl|csv>`, `run_id` = UTC čas začiatku behu `YYYYMMDDTHHMMSSZ`. Každý beh do
  partície iba pridá nový súbor. Dva behy v tej istej sekunde dostanú príponu `~1`, existujúci súbor sa nikdy neprepíše.
- **manifest** `part-<run_id>.manifest.json` vedľa každého part-súboru.

## 6.3 Datasety

| Dataset | Kanál → landing | Kľúč dedup. | Čas partície | Riadkov v raw | Partícií | MB | Downstream |
|---|---|---|---|---:|---:|---:|---|
| `skupina6/flight_sales` | REST pull, 2 landing súbory | `event_id` | `occurred_at` | 95 499 | 53 | 76,9 | `staging.team6_flight_sale` → `fact_external_flight_sale` |
| `skupina6/theatre_events` | SSE push, 2 landing súbory | `event_id` | `occurred_at` | 17 163 | 54 | 13,5 | `staging.team6_theatre_event` → `fact_external_theatre_sale` |
| `skupina1/flight_sales` | Kafka `flights.sales` | `event_id` | `sold_at` | 31 948 | 9 | 11,6 | `staging.team1_flight_sale` → `fact_external_flight_sale` |
| `skupina1/theatre_sales` | RabbitMQ `theatre.sales.team9` | `event_id` | `sold_at` | 544 | 8 | 0,1 | `staging.team1_theatre_sale` → `fact_external_theatre_sale` |
| `skupina2/flight_sales` | MQTT `di/SKUPINA2/flights` + stream histórie | `event_id` | `sold_at` | 8 410 | 31 | 3,2 | `staging.team2_flight_sale` → `fact_external_flight_sale` |
| `skupina2/theatre_sales` | RabbitMQ `reader.team9` + stream histórie | `event_id` | `sold_at` | 8 410 | 31 | 2,7 | `staging.team2_theatre_sale` → `fact_external_theatre_sale` |
| `lascala/snapshots` | CSV export `public.lascala` | `id` | `scraped_at` | 134 882 | 22 | 685,8 | `staging.lascala` → `fact_lascala_snapshot` |
| `flights/flight_prices` | SQL dump `public.flight_prices` | `id` | `scraped_at` | 351 913 | 37 | 129,5 | archív a replay (staging sa zatiaľ plní z kópie DB, 6.13) |
| `ecb/rates` | `eurofxref-hist.zip` → výrez HUF v `00_ecb_rates.sql` | `rate_date\|currency_code` | `rate_date` | 47 | 3 | 0,004 | `staging.ecb_rate` → prepočet `*_eur` |
| **spolu** | | | | **648 816** | **248** | **923** | |

Datasety skupiny 2 pribudli 6. 12. 2026 po získaní hesla (kapitola 5.6). Validátory `v_team2_flight` a
`v_team2_theatre` kontrolujú povinné polia, `schema_version` 1, predponu `event_id` (`flight-` / `theatre-`), kódy
letísk, menu EUR a časy; testy sú v `tests/test_datalake.py` (príklady správ z dokumentácie skupiny 2).

## 6.4 Formát raw a particionovanie

**Raw je bajtovo zhodný so vstupom, metadáta sú v manifeste.** Zvažovali sme obálku
`{"_meta": {...}, "data": <pôvodná správa>}` v každom riadku. Zvolili sme pôvodné riadky bez zmeny + manifest
vedľa part-súboru, pretože:

- raw je naozaj „tak, ako prišlo“: súčet bajtov raw `skupina6/flight_sales` je 76 918 147 B, rovnako ako landing
  súbor (pri prvom behu, bez duplicít), čo sa dá overiť aj ručne;
- staging loadery sa nemuseli meniť (`line::jsonb` nad tým istým riadkom), pôvodné SQL nad `doc ->> 'event_id'` platí;
- metadáta (čas ingestu, zdroj, sha256, pozícia v landing) sú rovnaké pre celý part-súbor, opakovať ich v
  každom riadku by zväčšilo dáta bez úžitku; lineage na úrovni riadku drží manifest ako rozsahy riadkov landing súboru.

Výnimky, kde vstup nie je správa: **CSV La Scala** ostáva CSV (záznamy bajtovo zhodné s exportom vrátane
viacriadkových hodnôt, hlavička na začiatku každého part-súboru, aby bol súbor samostatne čitateľný).
**SQL dump `flight_prices`** a **kurzy ECB** sa prevedú na JSONL: 1 n-tica `( … )` = 1 objekt, hodnoty ostávajú ako
text literálu bez pretypovania (`"price": "48.00"`, `null` ostáva `null`). Riadok dumpu nie je samostatne použiteľný
formát a JSONL dovoľuje rovnaký loader ako pri správach.

**Particionovanie podľa UTC dňa udalosti** (nie dňa ingestu): dotazy a staging načítavajú podľa obdobia udalostí
(napr. december pre drill-across, kapitola 8) a neskoro doručená udalosť skončí v správnom dni. Výpadok zdroja je
viditeľný priamo v adresári (skupina 6 nemá partície `dt=2026-11-06` a `dt=2026-11-07`, 73-hodinový výpadok
z kapitoly 5.3). Deň v UTC, lebo zdroje posielajú rôzne pásma (`Z`, `+00:00`, La Scala `+02`/`+01`). Granularita
dňa dáva súbory 0,1 – 47 MB. Hodinové partície by pri 544 vstupenkách skupiny 1 dali stovky malých súborov.

**Bez gzip:** raw má spolu 923 MB a zmestí sa na disk. Nekomprimované súbory číta `COPY FROM PROGRAM 'cat …'` priamo,
`grep` funguje bez dekompresie a sha256 sa počíta nad tými istými bajtami, ktoré číta loader. Kompresia (gzip ≈ 10×
pri JSON aj CSV) je prvý krok, ak dáta narastú (6.13); loader by sa zmenil iba na `zcat`.

Príklad manifestu (`raw/skupina1/theatre_sales/dt=2026-11-28/part-20261206T162304Z.manifest.json`, skrátený profil):

```json
{
 "dataset": "skupina1/theatre_sales", "partition": "dt=2026-11-28", "run_id": "20261206T162304Z",
 "file": "raw/skupina1/theatre_sales/dt=2026-11-28/part-20261206T162304Z.jsonl",
 "rows": 35, "bytes": 9272,
 "sha256": "875862a16033868a4aad994931e147b873c85c0bb71bd3518c767bcc26fb5c70",
 "min_event_time": "2026-11-28T13:35:00Z", "max_event_time": "2026-11-28T23:50:00Z",
 "lineage": [{"landing_file": "landing/skupina1/team9_theatre_sales.jsonl", "landing_lines": [[1, 35]]}],
 "facets": {"schema_version": {"1": 35}},
 "profile": {"price": {"present": 35, "nulls": 0, "types": {"number": 35}, "example": "26.94"}, "…": "…"}
}
```

`landing_lines` sú rozsahy čísel riadkov landing súboru, z ktorých part vznikol (pri skupine 6 desiatky rozsahov,
lebo udalosti v landing nie sú zoradené podľa dňa). Ku každému riadku raw sa tak dá nájsť pôvodný riadok v landing.

## 6.5 Ingest: landing → raw

Algoritmus `ingest_dataset()` pre každý dataset a každý jeho landing súbor:

1. **Inkrementálnosť:** zo `_catalog/state/offsets.json` sa načíta bajtový offset a číslo riadku, po ktoré je súbor
   spracovaný. Čítanie pokračuje od offsetu (`f.seek`), takže nový beh nad 77 MB súborom s 10 novými riadkami
   prečíta iba tie.
2. **Kontrola landing súboru:** ak je súbor menší než offset alebo sa zmenil odtlačok jeho prvých 4 kB (sha256),
   súbor bol prepísaný alebo rotovaný. Ingest ho **preskočí** a zapíše to do logu, nič neprepíše.
3. **Neúplný posledný riadok:** v režime `append` (prijímače práve zapisujú) sa riadok bez `\n` nespracuje a offset
   sa za neho neposunie. Dokončí ho ďalší beh. V režime `snapshot` (hotový export) je to chyba a záznam ide do karantény.
4. **Parsovanie** podľa formátu (`jsonl`, `csv` so spájaním fyzických riadkov, kým je počet `"` párny, `sql_values`).
5. **Validácia** funkciou datasetu (tabuľka nižšie). Vráti kľúč a čas udalosti alebo dôvod chyby.
6. **Deduplikácia** podľa kľúča voči `_catalog/state/<dataset>.keys` (kľúč + prvých 16 znakov sha256 riadku):
   rovnaký kľúč a rovnaký obsah = duplicita (iba sa započíta); rovnaký kľúč a **iný obsah** = konflikt (karanténa).
7. **Zápis** do part-súboru partície (`.tmp`), počas zápisu sa počíta sha256, profil schémy a lineage.
8. **Commit** v poradí: premenovanie `.tmp` → part, `chmod` read-only, manifest → kľúče → karanténa → offsety →
   `ingest_log.jsonl` → katalóg. Pri páde pred zápisom offsetov sa úsek pri ďalšom behu prečíta znova a už
   zapísané kľúče ho odfiltrujú. Zvyšné `.tmp` súbory zmaže ďalší beh.

```python
for rec in READERS[cfg["format"]](f, st["offset"], st["line"], cfg["mode"], ctx):
    reason, key, ts = rec.error, None, None
    if reason is None:
        try:
            key, ts = cfg["validate"](rec.data)          # napr. v_team6_flight: schema_version 2, UUID, ceny >= 0
        except Invalid as exc:
            reason = str(exc)
    if reason is None:
        h = hashlib.sha256(rec.raw.rstrip(b"\r\n")).hexdigest()[:16]
        if keys.get(key) == h:
            c["duplicates"] += 1; continue                # at-least-once doručenie, druhý beh prijímača
        if key in keys:
            reason = f"conflicting duplicate key {key} (different content)"
    if reason is not None:
        quarantine.append({"reason": reason, "landing_file": landing, "landing_line": rec.line, "raw": ...}); continue
    keys[key] = h
    writers[partition_of(ts)].add(rec, ts, landing)       # bajty riadku bez zmeny
```

**Validačné pravidlá:**

| Dataset | Pravidlá (porušenie = karanténa s dôvodom) |
|---|---|
| `skupina6/flight_sales` | platný JSON objekt; `event_id` UUID; `occurred_at` ISO 8601; `schema_version` ∈ {2}; `event_type` = `ticket.sold`; `payload.total` ≥ 0; `payload.pax` ≥ 1; `payload.currency` 3 písmená |
| `skupina6/theatre_events` | `event_id` UUID; `occurred_at`; `schema_version` ∈ {1}; `event_type` ∈ {`performance.added`, `.changed`, `.closed`, `theatre_ticket.sold`}; pri predaji `total` ≥ 0, `tickets` ≥ 1 |
| `skupina1/flight_sales` | `event_id` UUID; `sold_at`, `departure_at` ISO 8601; `schema_version` ∈ {1}; `price` ≥ 0; letiská 3 písmená IATA |
| `skupina1/theatre_sales` | `event_id` UUID; `sold_at`; `schema_version` ∈ {1}; `price` ≥ 0 alebo `null` (bezplatné podujatie, kapitola 5.4) |
| `skupina2/flight_sales` | `event_id` `flight-*`; `bundle_id`, `sold_at`, `departure_local`; `schema_version` ∈ {1}; `price_eur` ≥ 0; mena `EUR`; `from`, `to` 3 písmená IATA |
| `skupina2/theatre_sales` | `event_id` `theatre-*`; `bundle_id`, `perf_id`, `sold_at`, `starts_at`; `schema_version` ∈ {1}; `price_eur` ≥ 0; mena `EUR` |
| `lascala/snapshots` | 21 stĺpcov; `id` celé číslo; `event_id`, `title` neprázdne; `scraped_at`, `starts_at` časy; `min_price` číslo alebo `NULL` |
| `flights/flight_prices` | 12 hodnôt; `price` ≥ 0; `currency` 3 písmená; `scraped_at`, `departure_time` časy |
| `ecb/rates` | `rate_date` dátum; `units_per_eur` > 0 |

**Výsledok prvého a druhého behu (6. 12. 2026):**

| Dataset / landing súbor | Záznamov | Nových | Duplicít | Karanténa | Čas |
|---|---:|---:|---:|---:|---:|
| `skupina6/flight_sales` ← `landing/skupina6/` | 95 499 | 95 499 | 0 | 0 | 22,3 s |
| `skupina6/flight_sales` ← `landing/skupina6_2026-12-05/` | 71 036 | 0 | **71 036** | 0 | 13,6 s |
| `skupina6/theatre_events` ← `landing/skupina6/` | 17 163 | 17 163 | 0 | 0 | 4,9 s |
| `skupina6/theatre_events` ← `landing/skupina6_2026-12-05/` | 17 163 | 0 | **17 163** | 0 | 1,5 s |
| `skupina1/flight_sales` | 31 948 | 31 948 | 0 | 0 | 6,6 s |
| `skupina1/theatre_sales` | 544 | 544 | 0 | 0 | 0,1 s |
| `lascala/snapshots` | 134 883 | 134 882 | 0 | **1** | 58,0 s |
| `flights/flight_prices` | 351 913 | 351 913 | 0 | 0 | 44,6 s |
| `ecb/rates` | 47 | 47 | 0 | 0 | 0,1 s |
| **1. beh spolu** | **720 196** | **631 996** | **88 199** | **1** | **157 s** |
| **2. beh (bez nových dát)** | 0 | 0 | 0 | 0 | 0,6 s |
| **3. beh (6. 12., `--dataset skupina2/…`)** | 16 820 | 16 820 | 0 | 0 | 1,4 s |

- Druhý beh prijímača skupiny 6 je presná podmnožina prvého: všetkých 71 036 + 17 163 záznamov má rovnaký kľúč aj
  obsah, **žiadny konflikt**. Kapitola 5.2 to zistila ručne, ingest to overuje pri každom behu.
- Jediný záznam v karanténe je useknutý posledný riadok exportu La Scala (id 134 883, riadok 134 884, 768 znakov,
  dôvod `truncated record (unterminated quote / no newline)`). Predtým sa musel pred načítaním ručne odrezať
  (`head -n …`), teraz ho odfiltruje ingest a staging loader nepotrebuje žiadny špeciálny krok.
- Druhý beh nad nezmenenými landing súbormi nepridal nič a skončil za 0,6 s (idempotencia a inkrementálnosť).

## 6.6 Katalóg a lineage

`datalake.py catalog` (spúšťa sa aj po každom ingeste) zostaví z manifestov, karantény a logu
`_catalog/catalog.json` a čitateľný `_catalog/catalog.md`. Pre každý dataset obsahuje: zdrojový tím, kanál a
protokol, prijímač, vlastníka, popis, formát, particionovanie, kľúč deduplikácie, landing súbory a spracovaný
offset, počet riadkov, partícií a bajtov, min./max. čas udalosti, behy ingestu, súčty z logu, dôvody karantény,
rozdelenie kľúčových hodnôt (`schema_version`, `event_type`, mena, zdroj), **odvodenú schému** (pole → JSON typy
s počtami, počet prítomných a `null`, príklad) a zoznam part-súborov so sha256. Výrez pre `skupina1/theatre_sales`:

```json
"skupina1/theatre_sales": {
  "source_team": "skupina 1",
  "channel": "RabbitMQ fronta theatre.sales.team9 (AMQP, ack po zápise)",
  "receiver": "scripts/prijimac_skupina1.py",
  "description": "Predané vstupenky skupiny 1, plochý JSON v1 bez meny a miesta konania",
  "raw_format": "jsonl (riadky bajtovo zhodné s landing)",
  "partitioning": "dt=YYYY-MM-DD (UTC, sold_at)", "dedup_key": "event_id",
  "landing": [{"file": "landing/skupina1/team9_theatre_sales.jsonl", "bytes": 144252,
               "ingested_offset": 144252, "ingested_lines": 544}],
  "rows": 544, "partitions": 8, "files": 8, "bytes": 144252,
  "min_event_time": "2026-11-28T13:35:00Z", "max_event_time": "2026-12-05T13:20:00Z",
  "retention": "raw sa nemaže … Potvrdené správy fronta zmaže – dáta existujú IBA v tomto lake-u.",
  "downstream": "staging.team1_raw -> staging.team1_theatre_sale -> dwh.fact_external_theatre_sale",
  "schema": {"price": {"types": {"number": 538, "null": 6}, "present": 544, "nulls": 6, "example": "26.94"},
             "sold_at": {"types": {"string": 544}, "present": 544, "nulls": 0, "example": "2026-11-28T13:35:00.597478+00:00"},
             "…": "…"},
  "parts": [{"partition": "dt=2026-11-28", "rows": 35, "bytes": 9272, "sha256": "875862a1…6fb5c70", "…": "…"}, "…"]
}
```

**Lineage** má tri úrovne:

1. **zdroj → landing:** kanál a prijímač v katalógu, kurzory v landing;
2. **landing → raw:** `_catalog/ingest_log.jsonl` (1 riadok = 1 landing súbor v 1 behu) a `lineage` v manifeste
   (rozsahy riadkov landing súboru pre každý part):

   ```json
   {"ts": "2026-12-06T16:23:41Z", "run_id": "20261206T162304Z", "dataset": "skupina6/flight_sales",
    "landing_file": "landing/skupina6_2026-12-05/team6_flight_sales.jsonl", "from_offset": 0, "status": "ok",
    "to_offset": 56898003, "landing_size": 56898003, "pending_tail_bytes": 0, "seconds": 13.64,
    "records": 71036, "new": 0, "duplicates": 71036, "invalid": 0, "partitions_written": []}
   ```

3. **raw → staging:** každý staging loader zapíše do `staging.load_log` načítané part-súbory (v názve je `run_id`
   ingestu), počet riadkov z raw a počet riadkov v typovanej tabuľke. Stav po replayi 6. 12. 2026:

   | load_id | loaded_at (UTC) | dataset | files | prvý part-súbor | rows_loaded | rows_staged |
   |---:|---|---|---:|---|---:|---:|
   | 1 | 2026-12-06 16:28 | `skupina6/flight_sales` | 53 | `raw/skupina6/flight_sales/dt=2026-10-10/part-20261206T162304Z.jsonl` | 95 499 | 95 499 |
   | 2 | 2026-12-06 16:28 | `skupina6/theatre_events` | 54 | `raw/skupina6/theatre_events/dt=2026-10-10/part-20261206T162304Z.jsonl` | 17 163 | 17 163 |
   | 3 | 2026-12-06 16:28 | `skupina1/flight_sales` | 9 | `raw/skupina1/flight_sales/dt=2026-11-27/part-20261206T162304Z.jsonl` | 31 948 | 31 948 |
   | 4 | 2026-12-06 16:28 | `skupina1/theatre_sales` | 8 | `raw/skupina1/theatre_sales/dt=2026-11-28/part-20261206T162304Z.jsonl` | 544 | 544 |
   | 5 | 2026-12-06 16:35 | `lascala/snapshots` | 22 | `raw/lascala/snapshots/dt=2026-10-13/part-20261206T162304Z.csv` | 134 882 | 134 882 |
   | 6 | 2026-12-06 17:23 | `skupina2/flight_sales` | 31 | `raw/skupina2/flight_sales/dt=2026-11-06/part-20261206T172020Z.jsonl` | 8 410 | 8 410 |
   | 7 | 2026-12-06 17:23 | `skupina2/theatre_sales` | 31 | `raw/skupina2/theatre_sales/dt=2026-11-06/part-20261206T172020Z.jsonl` | 8 410 | 8 410 |

   `rows_loaded` = počet riadkov raw v katalógu pri každom datasete. Ďalej pokračuje lineage z kapitoly 7:
   `source_row_id` / `event_id` vo faktoch ukazuje na riadok stagingu.

## 6.7 Kontrola nemennosti a testy

`datalake.py verify` prepočíta sha256 všetkých part-súborov a porovná ich s katalógom. Kontroluje aj, či sú súbory
read-only a či v `raw/` nie je súbor mimo katalógu. Výsledok 6. 12. 2026 (po doplnení skupiny 2): **248 part-súborov, 923,2 MB, 0 problémov,
3,5 s**. Keďže `catalog.json` so sha256 je v Gite, prepísanie raw súboru je odhaliteľné aj spätne (diff katalógu).
Read-only atribút chráni iba pred omylom, nie pred úmyselnou zmenou.

`tests/test_datalake.py` (13 testov, `py -3.12 -m unittest discover -s tests`, všetky OK) overuje nad syntetickým
lake-om: partíciu podľa UTC dňa a bajtovú zhodu, idempotenciu a inkrementálny beh s opakovane doručenou správou,
čakanie neúplného riadku, karanténu (neplatný JSON, nepodporovaná `schema_version`, záporná cena) s číslom riadku,
konfliktný duplikát, odmietnutie prepísaného landing súboru, parser SQL n-tíc, validátory skupiny 2 a to, že `verify` odhalí zmenený súbor.

## 6.8 Vývoj schémy

- **Skupina 6, v1 → v2.** Skupina 6 zmenila 10. 10. formát leteniek na v2 a staré dáta zahodila. Máme iba v2
  (`schema_version`: 2 pri všetkých 95 499 záznamoch), divadlo je v1 (17 163). Validátor má **explicitný zoznam
  podporovaných verzií** pre každý dataset (`version(d, {2})`). Správa inej verzie neskončí potichu v raw ani
  v stagingu, ale v karanténe s dôvodom `unsupported schema_version 3 (accepted [2])`. Postup pri novej verzii:
  1. doplniť verziu do validátora a mapovanie do staging SQL (`CASE doc ->> 'schema_version'` alebo `COALESCE` starého
     a nového poľa);
  2. odstrániť záznam landing súboru z `offsets.json` a spustiť `ingest`. Už prijaté záznamy sa preskočia ako
     duplicity, predtým odmietnuté záznamy sa doplnia do raw;
  3. spustiť replay stagingu (6.9).
- **Skupina 1 bez meny a bez obálky.** Raw sa neobohacuje: ostáva presne to, čo poslali (plochý JSON, `price` bez meny).
  Chýbajúcu informáciu dopĺňa až transformácia: staging ju nechá prázdnu, DWH priradí kód ISO 4217 `XXX`
  (kapitola 7.4). Keď skupina 1 začne posielať menu, nové pole sa objaví v profile katalógu a stačí upraviť staging.
- **Pridané alebo voliteľné polia** sa nestratia: raw drží celé správy (aj nepoužívané `linked_performances`),
  `staging.*_raw` ich drží ako `jsonb`. Odvodená schéma v katalógu ukazuje zmeny tvaru: napr. `payload.flight_number`
  je `null` v 27 759 a reťazec v 67 740 záznamoch, polia `payload.*` divadla skupiny 6 sú prítomné podľa `event_type`.

## 6.9 Replay a prepočet

Staging a DWH sa dajú kedykoľvek zahodiť a postaviť znova z raw, bez prístupu k zdrojom:

```bash
py -3.12 scripts/datalake.py ingest     # landing -> raw (inkrementálne; pri replayi nič nepridá)
py -3.12 scripts/datalake.py verify     # raw sa nezmenil
bash dwh/replay_from_lake.sh --lascala  # docker cp raw -> /tmp/lake, staging loadery, ETL La Scala a iných tímov
```

`dwh/replay_from_lake.sh` skopíruje datasety do kontajnera (`docker cp`). Loadery čítajú všetky partície naraz
(`COPY _lines FROM PROGRAM 'cat /tmp/lake/skupina6/flight_sales/dt=*/part-*.jsonl'`, pri La Scala
`\copy … FROM PROGRAM 'tail -q -n +2 …/part-*.csv'` bez hlavičiek), zapíšu `staging.load_log` a spustia
`dwh/lascala/03 → 01 → 02 → 10` (s `--lascala`) a `dwh/external/01 → 02 → 10`. Ak treba načítať iba časť, dá sa
obmedziť glob na partície (`dt=2026-12-*`). Úplný rebuild raw z landing: zmazať `raw/`, `_catalog/state/` a
spustiť `ingest`. Dostaneme rovnaké riadky aj sha256 (časť `run_id` v názve súboru sa zmení).

**Overenie replayu 6. 12. 2026** (staging iných tímov aj La Scala načítané z raw zóny, porovnané so stavom pred
prechodom na raw): celý replay `--lascala` trval 8 min 38 s. Počty sú nezmenené: `staging.team6_raw` 112 662, `team1_raw` 32 492, `staging.lascala` 134 882, `lascala_zone` 1 616 056, `fact_external_flight_sale` 127 447 (suma `total_price` 20 256 870,03, `pax` 208 373), `fact_external_theatre_sale` 17 538 (37 922 vstupeniek), `fact_lascala_snapshot` 134 882, `dim_performance` 93. Všetky kontroly kvality prešli: 4/4 `OK` v `dwh/lascala/02_etl.sql`, 10/10 `OK` v `dwh/external/02_etl.sql`. Výstupy všetkých 14 analytických pohľadov `v_*` (kapitola 8) sú pred prechodom na raw zónu a po ňom zhodné (porovnanie CSV exportov).
Po doplnení skupiny 2 (6. 12. 2026) prešiel `replay_from_lake.sh` znova bez chyby: `staging.team2_raw` 16 820,
`fact_external_flight_sale` 135 857 (suma `total_price` 22 706 280,89, `pax` 216 783), `fact_external_theatre_sale`
25 948 (46 332 vstupeniek), 11/11 kontrol `OK` v `dwh/external/02_etl.sql`.

## 6.10 Z data lake-u do DWH

| Dataset raw | Staging | Mart (kapitola 7) | Riadkov v DWH |
|---|---|---|---:|
| `skupina6/flight_sales` | `team6_raw` → `team6_flight_sale` (95 499) | `fact_external_flight_sale` (tím 6) | 95 499 |
| `skupina1/flight_sales` | `team1_raw` → `team1_flight_sale` (31 948) | `fact_external_flight_sale` (tím 1) | 31 948 |
| `skupina2/flight_sales` | `team2_raw` → `team2_flight_sale` (8 410) | `fact_external_flight_sale` (tím 2) | 8 410 |
| `skupina6/theatre_events` | `team6_raw` → `team6_theatre_event` (17 163) | `fact_external_theatre_sale` (iba `theatre_ticket.sold`) | 16 994 |
| `skupina1/theatre_sales` | `team1_raw` → `team1_theatre_sale` (544) | `fact_external_theatre_sale` (tím 1) | 544 |
| `skupina2/theatre_sales` | `team2_raw` → `team2_theatre_sale` (8 410) | `fact_external_theatre_sale` (tím 2) | 8 410 |
| `lascala/snapshots` | `lascala` → `lascala_zone` (1 616 056), `lascala_snapshot_ext` | `fact_lascala_snapshot` + `dim_performance` | 134 882 |
| `flights/flight_prices` | `flight_prices` (z kópie DB, rovnakých 351 913 riadkov) | `fact_flight_snapshot` | 351 913 |
| `ecb/rates` | `ecb_rate` (47) | prepočet `price_eur` vo všetkých martoch | – |

Dáta všetkých tímov, od ktorých sme dáta dostali (skupiny 1, 2 a 6), sú v lake-u od najstaršej dostupnej udalosti:
skupina 6 od spustenia generátora 10. 10. 2026 (REST aj SSE prehrajú celú históriu), skupina 2 od 6. 11. (30-dňový
stream histórie; staršie predaje z 9. 10. – 5. 11. už nie sú dostupné), skupina 1 od 27. 11. (letenky),
resp. 28. 11. (vstupenky). Staršie dáta skupiny 1 už broker nedrží (kapitola 5.1).

## 6.11 Retencia a dáta, ktoré sa nedajú stiahnuť znova

| Dataset | Dá sa stiahnuť znova? | Dôsledok |
|---|---|---|
| `skupina6/flight_sales`, `theatre_events` | áno, REST `after=0` aj SSE od `Last-Event-ID: 0` prehrajú celú históriu (kým beží server skupiny 6) | raw je pohodlná kópia, nie jediná |
| `skupina1/flight_sales` | **nie**: Kafka drží ≈ 8 dní | raw je **jediná kópia** dát staršich než týždeň |
| `skupina1/theatre_sales` | **nie**: RabbitMQ potvrdenú správu z fronty zmaže | raw je **jediná kópia** |
| `skupina2/flight_sales`, `theatre_sales` | **čiastočne**: RabbitMQ Stream `di.SKUPINA2.history` drží 30 dní | staršie než 30 dní existujú **iba** v tomto lake-u |
| `lascala/snapshots`, `flights/flight_prices` | **nie**: minulé ceny a dostupnosť sa nedajú zoscrapovať; okrem exportu existujú iba v produkčnej DB | raw + produkčná DB |
| `ecb/rates` | áno, ECB publikuje celú históriu | pôvodný `eurofxref-hist.zip` sme neuložili (6.13) |

Pravidlá: raw sa nemaže a neprepisuje. Karanténa sa drží 90 dní po vyriešení príčiny. Landing súbor prijímača sa
smie rotovať až po zastavení prijímača a po overení, že offset v `offsets.json` = veľkosť súboru, pretože prijímač z
neho pri štarte obnovuje množinu videných `event_id`. Staging a DWH nemajú vlastnú retenciu, sú odvodené.

## 6.12 Bezpečnosť

- **V lake-u nie sú tajomstvá:** prijímače ukladajú iba telo správy, nie hlavičky ani prihlasovacie údaje. Katalóg
  uvádza kanál bez hesiel. Heslá skupiny 1 sú však stále **natvrdo v `scripts/prijimac_skupina1.py`** (kapitola 5.2). Správne riešenie je premenná prostredia ako pri skupine 2 (`SKUPINA2_PASSWORD`). Nie je to opravené.
- **Git:** `landing/`, `raw/`, `quarantine/` a `_catalog/state/` sú v `.gitignore` (veľkosť a dáta iných tímov).
  V Gite sú iba metadáta `_catalog/catalog.json`, `catalog.md` a `ingest_log.jsonl`. Príklady hodnôt v profile
  schémy sú zo syntetických dát generátorov, nie osobné údaje.
- **Prístup:** všetko beží pod jedným používateľom na lokálnom disku. Cieľový stav: prijímač smie zapisovať iba do
  `landing/`, ingest do `raw/` a `quarantine/`, ostatní majú iba čítanie. Read-only atribút part-súborov je ochrana
  pred omylom. Integritu dokazuje sha256 v katalógu.

## 6.13 Obmedzenia a ďalšie kroky

- Jeden disk bez zálohy. Jediná ďalšia kópia landing dát je pracovný adresár, kde prijímače bežia. Ďalší krok:
  synchronizácia `raw/` (nemenné súbory sa dajú jednoducho zálohovať, napr. `rclone copy`) do objektového úložiska.
- Stav deduplikácie je v pamäti (`set` kľúčov, ~649 tisíc, desiatky MB) a v textových súboroch. Pri miliónoch udalostí
  by bolo treba SQLite alebo deduplikáciu iba v rámci okna partícií. Commit nie je atomický cez viac súborov: pri páde
  medzi zápisom part-súboru a kľúčov by ďalší beh mohol zapísať duplicitu. Staging ju odfiltruje (`DISTINCT ON`), ale
  raw by ju obsahoval. Chýba príkaz na obnovu kľúčov z manifestov.
- Mart leteniek (`staging.flight_prices`) sa zatiaľ plní z kópie DB (`tut.flight_prices`), nie z `raw/flights/flight_prices`.
  Obsah je rovnaký (351 913 riadkov), ale lineage tohto martu nevedie cez raw zónu. `staging.ecb_rate` sa plní
  priamo zo SQL súboru a pôvodný `eurofxref-hist.zip` sme neuložili do landing. Riešenie: loader z raw (rovnako ako
  pri iných tímoch) a archivovať pôvodný ZIP.
- Raw nie je komprimovaný (923 MB). Pri raste prejsť na gzip, prípadne na Parquet v ďalšej (curated) súborovej zóne.
- Landing sa do raw dostáva spustením `ingest` ručne. Plánovanie (cron / Task Scheduler, napr. každých 15 min ako REST
  prijímač) nie je nastavené.
- Skupina 2: stream histórie drží iba 30 dní a heslo sme dostali 6. 12., preto raw obsahuje predaje až od 6. 11.;
  predaje z 9. 10. – 5. 11. sa už získať nedajú.

## 6.14 Reálne naplnenie (6. 12. 2026)

| Zóna | Objekt | Riadkov |
|---|---|---:|
| landing | `skupina6/team6_flight_sales.jsonl` + `skupina6_2026-12-05/…` (2 behy) | 95 499 + 71 036 |
| landing | `skupina6/team6_theatre_sales.jsonl` + `skupina6_2026-12-05/…` | 17 163 + 17 163 |
| landing | `skupina1/team9_flight_sales.jsonl` / `team9_theatre_sales.jsonl` | 31 948 / 544 |
| landing | `skupina2/skupina2_letenky.jsonl` / `skupina2_vstupenky.jsonl` | 8 410 / 8 410 |
| landing | `lascala/lascala.csv` / `flights/flight_prices.sql` | 134 883 (1 useknutý) / 351 913 |
| raw | 9 datasetov, 248 part-súborov, 923 MB (tabuľka 6.3) | 648 816 |
| quarantine | `lascala/snapshots` | 1 |
| staging | `team6_raw` / `team6_flight_sale` / `team6_theatre_event` | 112 662 / 95 499 / 17 163 |
| staging | `team1_raw` / `team1_flight_sale` / `team1_theatre_sale` | 32 492 / 31 948 / 544 |
| staging | `team2_raw` / `team2_flight_sale` / `team2_theatre_sale` | 16 820 / 8 410 / 8 410 |
| staging | `lascala` / `lascala_zone` | 134 882 / 1 616 056 |
| staging | `flight_prices` / `ecb_rate` | 351 913 / 47 |
| DWH | `fact_flight_snapshot` | 351 913 |
| DWH | `fact_lascala_snapshot` / `dim_performance` | 134 882 / 93 |
| DWH | `fact_external_flight_sale` (skupina 1 / 2 / 6) | 135 857 (31 948 / 8 410 / 95 499) |
| DWH | `fact_external_theatre_sale` (skupina 1 / 2 / 6) | 25 948 (544 / 8 410 / 16 994) |
