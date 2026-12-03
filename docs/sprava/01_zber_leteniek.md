# 1. Zber a zápis cien leteniek (Kiwi, Ryanair)

Podklad pre technickú správu (issue #3). Všetky čísla sú vypočítané nad exportom tabuľky
`flight_prices` (`sql_optimalizacia/01_data.sql`), dotazy sú v
[`sql/01_zber_leteniek_statistiky.sql`](sql/01_zber_leteniek_statistiky.sql).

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
   ešte trvá, ďalší spúšťač cronu sa preskočí.
2. **Scraping.** Java spustí Python skript ako podproces (`PythonService`) s limitom (Kiwi 150 s na
   jeden deň, Ryanair 600 s na celý beh). Stdout obsahuje iba JSON, logy idú na stderr.
   - **Kiwi** (`kiwi.py`): Playwright otvorí stránku výsledkov
     `kiwi.com/en/search/results/<odlety>/milan-italy/<dátum>/no-return?stopNumber=0~true`
     (iba priame lety) a zachytáva GraphQL odpovede, z ktorých vyberá ponuky s cenou.
     Jedno spustenie = jeden deň odletu pre všetky odletové mestá naraz; medzi dňami je 5 s pauza.
   - **Ryanair** (`ryanair.py`): Playwright otvorí rezervačnú stránku, aby získal hlavičky relácie,
     a potom volá `api/booking/v4/en-gb/availability` s `FlexDays=2`, teda 5-dňové okno na
     jednu požiadavku. Každé dokončené okno sa hneď pošle do Javy ako jeden JSON riadok (`--stream`)
     a uloží sa, takže pád neskoršieho okna nezmaže už uložené dáta.
3. **Výber ponuky.** Neukladá sa každý let, ale **najlacnejšia priama ponuka**:
   - Kiwi: najlacnejšia za každú krajinu odletu a deň (`cheapestPerCountry`),
   - Ryanair: najlacnejšia za každú dvojicu letisko odletu × deň (`best_by_date`), iba tarifa ADT
     a iba lety s jedným segmentom.
4. **Zápis.** Pred zápisom `FlightTicketSalesGenerator` doplní simulačné stĺpce (pozri issue #5).
   Potom `entityManager.persist()` vloží záznamy (len INSERT, nikdy UPDATE) a `MqttFlightPublisher` každý
   z nich odošle do MQTT.

## 1.2 Model tabuľky `flight_prices`

| Stĺpec | Typ | Význam |
|---|---|---|
| `id` | bigserial PK | |
| `origin` | varchar(100) | Kiwi: `Vienna, AT`; Ryanair: `Vienna` (názov z API) |
| `destination` | varchar(100) | vždy `milan-italy` (Ryanair: konfigurovaný label pre BGY) |
| `departure_time` | timestamp | miestny čas odletu bez zóny |
| `price`, `currency` | numeric(12,2), varchar | cena v mene, v ktorej ju vrátil zdroj |
| `source` | varchar(20) | `kiwi` / `ryanair` |
| `scraped_at` | timestamptz | čas scrapu v UTC; spoločný pre všetky ponuky z jedného volania |
| `simulated_sold_tickets`, `simulation_*` | | syntetický predaj (#5) |

Indexy: `(destination, departure_time, scraped_at)` a `(scraped_at)`. Schému spravuje Hibernate
(`ddl-auto=update`).

**Model ukladania je append-only snapshot.** Každý scrape pridá nové riadky, takže história ceny v čase
ostane zachovaná. Grain je teda *najlacnejšia priama ponuka × zdroj × miesto odletu × deň odletu × čas scrapu*.
Zo stĺpca `departure_time` však nie je možné spoľahlivo určiť konkrétny let. Keď sa najlacnejšou ponukou
v daný deň stane iný spoj, zmení sa aj `departure_time`. Preto majú Kiwi a Budapešť 349 rôznych
`departure_time` za 96 dní.

## 1.3 Ako zber reálne bežal

V repozitári sú dva profily: `local` s cronom `0 */2 * * * *` a `prod` s cronom
`0 0 * * * *`. Dáta ukazujú, že bežali oba, jeden po druhom:

| Obdobie (UTC) | Profil | Spúšťač | Reálne snapshoty jednej ponuky za hodinu |
|---|---|---|---|
| 6. 10. 10:00 – 13. 10. 14:59 | `local` | každé 2 min | Kiwi 3,75, Ryanair 3,97 |
| od 13. 10. 15:00 | `prod` | každú celú hodinu | Kiwi 1,00, Ryanair 1,01 |

V období s 2-minútovým cronom sa nespúšťal beh každé 2 minúty. Jeden beh Kiwi trvá
približne 13 – 15 minút (60 dní × (scrape + 5 s pauza)), a kým beží, `running` preskakuje ďalšie spúšťače.
Behy teda išli **za sebou bez prestávky, ~4 za hodinu**. Tvrdenie „každé 2 minúty“ v `sql_optimalizacia`
je preto nepresné. Po prechode na `prod` trvá jeden beh v medián 12,8 min (Kiwi) a 2,1 min (Ryanair).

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

## 1.5 Zistené problémy dát (vstup pre ETL #10)

1. **Rôzne meny.** Ryanair z Budapešti vracia ceny v **HUF** (5 405 – 157 462). Bez prepočtu by
   priemery a porovnania boli úplne zlé. ETL musí ceny prepočítať na EUR.
2. **Rôzne názvy miest.** `Vienna, AT` (Kiwi) vs. `Vienna` (Ryanair). ETL ich musí zjednotiť do jednej dimenzie letiska.
3. **Nakonfigurované, ale prázdne trasy.** Košice (Kiwi aj Ryanair) a Bratislava (Ryanair) nemajú
   žiadny riadok. Priame lety do Milána na týchto trasách nie sú, takže ide o vlastnosť dát, nie o chybu zberu.
4. **Nerovnaká hustota snapshotov.** Pred 13. 10. 15:00 existujú ~4 snapshoty za hodinu, potom 1. Agregácie
   cez čas (napr. „počet scrapov“) treba normalizovať na hodinu, inak skreslí prvý týždeň.
5. **`departure_time` nie je identita letu** (pozri 1.2). V DWH je správny prirodzený kľúč
   `zdroj + miesto odletu + dátum odletu`, nie konkrétny spoj.
6. **Simulačné stĺpce sú NULL** pri 58 865 riadkoch Kiwi zozbieraných pred 10. 10. 02:00 UTC. Ryanair ich má vyplnené vždy.
7. **Časové zóny.** `scraped_at` je v UTC, `departure_time` je miestny čas letiska bez zóny.
