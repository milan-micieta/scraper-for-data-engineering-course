# 1. Zber a zápis cien leteniek (Kiwi, Ryanair)

Všetky čísla sú vypočítané nad exportom tabuľky `flight_prices` (`sql_optimalizacia/01_data.sql`),
dotazy sú v [`sql/01_zber_leteniek_statistiky.sql`](sql/01_zber_leteniek_statistiky.sql).

## 1.1 Tok dát

```mermaid
flowchart LR
    CRON["Spring @Scheduled<br/>KiwiScrapeScheduler<br/>RyanairScrapeScheduler"] -->|ProcessBuilder| PY["Python + Playwright<br/>kiwi.py / ryanair.py"]
    PY -->|"GraphQL odpovede (Kiwi)<br/>availability API v4 (Ryanair)"| WEB[(kiwi.com<br/>ryanair.com)]
    PY -->|"JSON na stdout<br/>(Ryanair: 1 riadok = 1 okno)"| MAP["Java: mapovanie na<br/>entitu FlightPrice"]
    MAP --> GEN["FlightTicketSalesGenerator<br/>(syntetický predaj)"]
    GEN --> JPA["FlightPriceServiceJPA<br/>persist()"]
    JPA --> PG[("PostgreSQL<br/>flight_prices")]
    JPA --> MQTT["MqttFlightPublisher<br/>di/team9/flights"]
```

1. **Plánovanie.** Spring `@Scheduled(cron)`; pri štarte aplikácie sa spustí aj jeden beh navyše
   (`*.scrape.on-startup=true`). Príznak `AtomicBoolean running` zabráni prekrývaniu behov: ak beh
   ešte trvá, ďalší spúšťač cronu sa preskočí (nečaká vo fronte).
2. **Scraping.** Java spustí Python skript ako podproces (`PythonService`) s limitom (Kiwi 150 s na
   jeden deň, Ryanair 600 s na celý beh). Stdout obsahuje iba JSON, logy idú na stderr
   (`redirectError(INHERIT)`), stdout sa číta asynchrónne, aby timeout fungoval aj pri zaseknutom procese.
   Spracovanie chýb opisuje časť 1.6.
3. **Výber ponuky.** Neukladá sa každý let, ale **najlacnejšia priama ponuka**:
   - Kiwi: najlacnejšia za každú krajinu odletu a deň (`cheapestPerCountry` v Jave),
   - Ryanair: najlacnejšia za každú dvojicu letisko odletu × deň (`best_by_date` v Pythone), iba tarifa ADT
     a iba lety s jedným segmentom.
4. **Zápis.** Pred zápisom `FlightTicketSalesGenerator` doplní simulačné stĺpce (kapitola 3.1).
   Potom `entityManager.persist()` vloží záznamy (len INSERT, nikdy UPDATE) a `MqttFlightPublisher` každý
   z nich odošle do MQTT (kapitola 4.3).

### Kiwi (`kiwi.py`)

- URL: `https://www.kiwi.com/en/search/results/<odlety>/milan-italy/<dátum>/no-return?stopNumber=0~true`,
  kde `<odlety>` = `vienna-austria,budapest-hungary,bratislava-slovakia,kosice-slovakia`. Jedno spustenie =
  jeden deň odletu pre všetky mestá naraz; medzi dňami je 5 s pauza.
- **Nevoláme konkrétnu GraphQL operáciu.** Playwright načíta stránku a handler `page.on("response")` zachytí
  každú odpoveď, ktorej URL obsahuje `graphql`. Názov operácie ani schému neviažeme, pretože ich Kiwi mení.
- **Extrakcia** (`extract_from_json`) rekurzívne prejde celý JSON (`walk`) a za itinerár považuje každý objekt,
  ktorý má `price.amount` a zároveň kľúč `sector`, `outbound`, `legs` alebo `provider`:

| Pole výstupu | JSON cesta v itinerári |
|---|---|
| `price`, `currency` | `price.amount`, `price.currency` (predvolene `EUR`) |
| `departureTime` | prvý `…source.localTime` (záloha: `localTime`, `departureTime`, `localDeparture`, `dTime`) |
| `originCode` / `originCity` / `originCountry` | `…source.station.code` / `station.city.name` / `station.country.name` alebo `.code` |
| `id`, `bookingUrl` | `id`, `bookingOptions.edges[0].node.bookingUrl` |

- **Záložná cesta:** ak GraphQL nič nedá, parsuje sa DOM (`[data-test='ResultCardWrapper']`, cena regexom,
  čas `HH:MM`). Tieto ponuky nemajú krajinu, Java ich zlúči do jednej skupiny `""` a ako `origin` uloží
  celý slug odletov. V dumpe sa taký riadok nevyskytuje, záložná cesta sa teda v produkcii neuplatnila.
- Cieľ `milan-italy` je **mesto**, nie letisko: Kiwi vracia lety do MXP, LIN aj BGY a `kiwi.py` cieľové
  letisko neukladá.

Príklad riadku stdout (formát podľa kódu; hodnoty sú zo snapshotu `id = 195049`, `id` itinerára a `bookingUrl` sú skrátené):

```json
{"scrapedAt": "2026-10-19T10:06:24+00:00", "offers": [{"price": 19.0, "currency": "EUR", "id": "<id itinerára>",
 "departureTime": "2026-11-19T16:20:00", "originCode": "BTS", "originCity": "Bratislava", "originCountry": "SK",
 "bookingUrl": "<url>"}, …]}
```

### Ryanair (`ryanair.py`)

- Playwright otvorí rezervačnú stránku `ryanair.com/gb/en/trip/flights/select`, počká na prvú odpoveď
  availability API a z požiadavky si vezme hlavičky `client` a `client-version`. Ďalšie okná volá priamo cez
  `context.request.get` s týmito hlavičkami.
- Endpoint: `GET https://www.ryanair.com/api/booking/v4/en-gb/availability` s parametrami
  `ADT=1, TEEN=0, CHD=0, INF=0, Origin=<IATA>, Destination=BGY, DateOut=<stred okna>, FlexDaysBeforeOut=2,
  FlexDaysOut=2, IncludeConnectingFlights=false, RoundTrip=false, IncludePrimeFares=false, ToUs=AGREED`.
  `FlexDays=2` dáva 5-dňové okno, 60 dní = 12 okien na letisko odletu, 4 letiská = 48 požiadaviek, medzi nimi 5 s.
- Extrakcia: `trips[].dates[].flights[]`, iba `len(segments) == 1`, cena = minimum `regularFare.fares[]`
  s `type == "ADT"`, čas = `time[0]`, mena = `currency` z koreňa odpovede.
- Každé dokončené okno sa hneď pošle do Javy ako jeden JSON riadok (`--stream`) a uloží sa.

Príklad riadku stdout (formát podľa kódu; hodnoty sú zo snapshotu `id = 58866`, `destinationCity` a `id` sú ilustračné):

```json
{"scrapedAt": "2026-10-10T02:00:06.854269+00:00", "offers": [{"originCode": "VIE", "originCity": "Vienna",
 "destinationCode": "BGY", "destinationCity": "<názov z API>", "departureTime": "2026-10-11T07:20:00",
 "price": "211.99", "currency": "EUR", "id": "<číslo letu>"}, …]}
```

Cena prichádza ako reťazec (`Decimal` v Pythone), Java ju číta do `BigDecimal`, takže nevznikajú chyby
zaokrúhlenia `float`.

## 1.2 Model tabuľky `flight_prices`

| Stĺpec | Typ | Význam |
|---|---|---|
| `id` | bigserial PK | |
| `origin` | varchar(100) | Kiwi: `Vienna, AT`; Ryanair: `Vienna` (názov z API) |
| `destination` | varchar(100) | vždy `milan-italy`; Kiwi = ľubovoľné letisko Milána, Ryanair = iba BGY (konfigurovaný label) |
| `departure_time` | timestamp | miestny čas odletu bez zóny |
| `price`, `currency` | numeric(12,2), varchar | cena v mene, v ktorej ju vrátil zdroj |
| `source` | varchar(20) | `kiwi` / `ryanair` (Kiwi ho nenastavuje, platí predvolená hodnota entity `kiwi`) |
| `scraped_at` | timestamptz | čas scrapu v UTC; spoločný pre všetky ponuky z jedného volania (Kiwi deň, Ryanair okno) |
| `simulated_sold_tickets`, `simulation_*` | | syntetický predaj (kapitola 3.1) |

Indexy: `(destination, departure_time, scraped_at)` a `(scraped_at)`. Schému spravuje Hibernate
(`ddl-auto=update`).

**Model ukladania je append-only snapshot.** Každý scrape pridá nové riadky, takže história ceny v čase
ostane zachovaná. Grain je teda *najlacnejšia priama ponuka × zdroj × miesto odletu × deň odletu × čas scrapu*.
Zo stĺpca `departure_time` však nie je možné spoľahlivo určiť konkrétny let. Keď sa najlacnejšou ponukou
v daný deň stane iný spoj, zmení sa aj `departure_time`. Preto majú Kiwi a Budapešť 349 rôznych
`departure_time` za 96 dní.

## 1.3 Ako zber reálne bežal

Projekt má dva profily (súbory `application-local/prod.properties` nie sú v Gite, obsahujú prihlasovacie
údaje): `local` s cronom `0 */2 * * * *` a `prod` s cronom `0 0 * * * *`, oba s horizontom 60 dní (už 6. 10.
sú v dátach odlety do 5. 12.). Dáta ukazujú, že bežali oba, jeden po druhom:

| Obdobie (UTC) | Profil | Spúšťač | Reálne snapshoty jednej ponuky za hodinu |
|---|---|---|---|
| 6. 10. 10:00 – 13. 10. 14:59 | `local` | každé 2 min | Kiwi 3,75, Ryanair 3,97 |
| od 13. 10. 15:00 | `prod` | každú celú hodinu | Kiwi 1,00, Ryanair 1,01 |

V období s 2-minútovým cronom sa nespúšťal beh každé 2 minúty. Jeden beh Kiwi trvá
približne 13 – 15 minút (60 dní × (scrape + 5 s pauza)), a kým beží, `running` preskakuje ďalšie spúšťače.
Behy teda išli **za sebou bez prestávky, ~4 za hodinu**. Tvrdenie „každé 2 minúty“ v `sql_optimalizacia`
je preto nepresné.

Po prechode na `prod` je medián rozpätia `scraped_at` v rámci hodinového behu 12,8 min pri Kiwi (≈ 8 s scrape
+ 5 s pauza na deň) a 2,1 min pri Ryanair. Pri Ryanair to je iba časť behu: rozpätie pokrýva okná VIE a BUD;
okná BTS a KSC idú na konci a nevracajú ponuky, takže nevytvoria riadok. Celý beh Ryanair trvá najmenej
47 × 5 s ≈ 4 min, teda hlboko pod limitom 600 s.

Výpadky dlhšie ako 2 h: jediný, 14. 10. 04:13 – 11:00 UTC (≈ 7 h) pre oba zdroje súčasne, teda
výpadok servera, nie zdroja. Ryanair sa začal zbierať až 10. 10.

## 1.4 Čo obsahuje dump

| | Kiwi | Ryanair | Spolu |
|---|---|---|---|
| riadkov | 229 233 | 122 680 | **351 913** |
| rôznych `(origin, departure_time)` | 750 | 316 | 1 066 |
| obdobie scrapov | 6. 10. – 11. 11. 2026 | 10. 10. – 11. 11. 2026 | |
| odlety | 7. 10. 2026 – 10. 1. 2027 | 11. 10. 2026 – 10. 1. 2027 | |
| horizont | 1 – 61 dní pred odletom | 1 – 61 dní | |
| snapshotov na ponuku (medián) | 153 | 301,5 | |
| duplicity (rovnaká ponuka, rovnaký `scraped_at`) | 0 | 0 | |

Pokrytie miest odletu:

| Zdroj | Miesto | Riadkov | Dní odletu s ponukou | Mena |
|---|---|---|---|---|
| Kiwi | Vienna, AT | 82 871 | 96 | EUR |
| Kiwi | Budapest, HU | 82 858 | 96 | EUR |
| Kiwi | Bratislava, SK | 63 504 | 75 | EUR |
| Ryanair | Vienna | 61 412 | 91 | EUR |
| Ryanair | Budapest | 61 268 | 91 | **HUF** |

## 1.5 Zistené problémy dát (vstup pre ETL, kapitola 7)

1. **Rôzne meny.** Ryanair z Budapešti vracia ceny v **HUF** (5 405 – 157 462). Bez prepočtu by
   priemery a porovnania boli úplne zlé. ETL musí ceny prepočítať na EUR.
   *Stav kódu:* `ryanair.py` menu zámerne neprepočítava, ukladá cenu v mene zdroja spolu so správnym
   kódom meny (od 6. 12. 2026 normalizovaným `strip().upper()`); prepočet kurzom ECB ostáva v ETL.
2. **Rôzne názvy miest.** `Vienna, AT` (Kiwi) vs. `Vienna` (Ryanair). Ryanair navyše ukladá Budapešť
   ako `"Budapest "` **s medzerou na konci** (objavené pri ETL, keď join na mapovaciu tabuľku zahodil
   61 268 riadkov). ETL preto mapuje cez `btrim(origin)` na IATA kód.
   *Opravené v kóde 6. 12. 2026:* `ryanair.py` (`clean_name`) orezáva a normalizuje medzery v `originName`
   aj `destinationName`. Analyzované historické dáta vznikli starou verziou, `btrim` v ETL preto ostáva potrebný.
3. **Rôzny cieľ.** Kiwi = ktorékoľvek letisko Milána, Ryanair = iba BGY. Porovnanie predajcov (kapitola 8.4)
   preto nie je 1 : 1: Kiwi môže vrátiť lacnejší let do MXP/LIN, ktorý Ryanair nemá v ponuke.
4. **Nakonfigurované, ale prázdne trasy.** Košice (Kiwi aj Ryanair) a Bratislava (Ryanair) nemajú
   žiadny riadok. Priame lety do Milána na týchto trasách nie sú, takže ide o vlastnosť dát, nie o chybu zberu.
5. **Nerovnaká hustota snapshotov.** Pred 13. 10. 15:00 existujú ~4 snapshoty za hodinu, potom 1. Agregácie
   cez čas (napr. „počet scrapov“) treba normalizovať na hodinu, inak skreslí prvý týždeň.
6. **`departure_time` nie je identita letu** (pozri 1.2). V DWH je správny prirodzený kľúč
   `zdroj + miesto odletu + dátum odletu`, nie konkrétny spoj.
7. **Simulačné stĺpce sú NULL** pri 58 865 riadkoch Kiwi zozbieraných pred 10. 10. 02:00 UTC. Ryanair ich má vyplnené vždy.
8. **Časové zóny.** `scraped_at` je v UTC, `departure_time` je miestny čas letiska bez zóny.

## 1.6 Spracovanie chýb a jeho dôsledky

| Situácia | Kiwi | Ryanair |
|---|---|---|
| chyba jedného dňa / okna | `catch (Exception)` okolo `scrapeDay`: deň sa zaloguje a preskočí, beh pokračuje | Python: okno sa zaloguje do stderr, `failedWindows++`, pokračuje ďalším oknom |
| žiadne ponuky | `kiwi.py` skončí kódom 1 → `RuntimeException` → rovnako ako chyba dňa | prázdne okno sa pošle (0 ponúk), nie je chyba |
| timeout | 150 s na deň, `destroyForcibly()` | 600 s na celý beh; uložené okná ostanú, zvyšok behu chýba |
| koniec behu s chybou | — | exit kód 1 pri ≥ 1 chybnom okne; Java zaloguje „earlier completed windows may already be saved“ |
| retry | **nie** | **nie** v analyzovaných dátach; od 6. 12. 2026 jedno opakovanie okna pri chybe siete / HTTP 429, 5xx |

Dôsledky:

1. **Chýbajúci snapshot sa nedopĺňa.** Údaj za daný deň/okno v danej hodine jednoducho chýba; doplní sa až
   ďalší hodinový beh. Výpadky nie sú nikde evidované, vidno ich iba ako medzery v `scraped_at`.
   *Čiastočne opravené v kóde 6. 12. 2026:* `ryanair.py` (`fetch_availability`) pri prechodnej chybe
   (výnimka Playwrightu, HTTP 429/5xx) okno raz zopakuje po pauze `--delay-seconds`; až potom ho započíta
   do `failedWindows`. Kiwi retry nemá (opakovanie dňa by pri limite 150 s/deň predĺžilo najhorší prípad v bode 3).
   Medzery v analyzovaných dátach vznikli ešte bez retry.
2. **Medzera ovplyvní generátor predaja.** Nasledujúci snapshot tej istej ponuky má dlhší interval `Δh`,
   takže generátor naň „dopočíta“ predaj za celú medzeru (kapitola 3.1).
3. **Najhorší prípad Kiwi:** 60 dní × (150 s + 5 s) ≈ 2,6 h. Príznak `running` by počas toho preskočil dva
   hodinové spúšťače, teda chýbali by celé hodiny pre všetky ponuky.
4. **Chyby nie sú alertované**, iba logované. Jediná dlhá medzera v dátach (14. 10., ≈ 7 h, časť 1.3)
   bola výpadok servera, nie chyba scrapera.
