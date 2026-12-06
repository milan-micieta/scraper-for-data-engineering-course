# 2. Zber a zápis predstavení Teatro alla Scala

Časti 2.1 – 2.2 sú opísané z kódu a konfigurácie. Čísla v 2.3 – 2.6 sú vypočítané nad CSV exportom
produkčnej tabuľky `lascala` (landing zóna data lake-u `datalake/landing/lascala/lascala.csv`, 685 MB, mimo Gitu) skriptom
[`tools/eval_lascala.py`](tools/eval_lascala.py), ktorý súbor číta prúdovo a rozbaľuje XML cien z `raw_source`.

> **Export je useknutý.** Posledný riadok (id 134 883) je neúplný (končí uprostred `raw_source`), preto
> pracujeme so **134 882** riadkami. Posledný beh v exporte (3. 11. 23:30 UTC) obsahuje iba 47 zo 77
> predstavení. Či zber po 3. 11. pokračoval, z exportu nevieme.

## 2.1 Tok dát

```mermaid
flowchart LR
    CRON["Spring @Scheduled<br/>LaScalaScrapeScheduler"] -->|ProcessBuilder| PY["la_scala.py<br/>(Playwright)"]
    PY -->|"zachytí eventCalendarSalesPrices.aspx"| WEB[(teatroallascala.org<br/>/en/tickets.html)]
    PY -->|"JSON: scrapedAt, sourceUrl, events[]"| VAL["Java: validácia dávky"]
    VAL --> SIM["LaScalaSalesSimulator"]
    SIM --> ST["LaScalaStorage<br/>@Transactional persist + flush"]
    ST --> PG[("PostgreSQL<br/>lascala")]
    ST --> K["Kafka<br/>lascala.snapshots"]
    ST --> R["RabbitMQ<br/>di.team9.theatre"]
```

1. **Plánovanie.** Cron `lascala.scrape.cron`: v profile `prod` je nastavené `0 */15 * * * *`, v profile `local`
   `0 */2 * * * *`, v kóde je default `0 5,20,35,50 * * * *`. Pri štarte aplikácie sa spustí jeden beh navyše.
   Prekrývaniu behov zabraňuje `AtomicBoolean running`. Reálny priebeh je v 2.3.
2. **Získanie dát.** `la_scala.py` otvorí v Chromiu (Playwright) stránku `/en/tickets.html` a zachytí odpoveď
   interného JSON feedu `eventCalendarSalesPrices.aspx`. Ak ju stránka sama nezavolá, nájde URL feedu v HTML
   (`axios.get(...)`) a stiahne ho v kontexte prehliadača, teda s cookies. Kontroluje pritom, že feed je
   na rovnakej doméne.
3. **Parsovanie** (`parse_payload`). Jeden riadok `Table[]` zodpovedá jednému predstaveniu. Zmazané záznamy
   (`_deleted`) sa preskočia. Duplicitné alebo chýbajúce `evtId` celú dávku odmietnu. Ceny sú v XML fragmente
   `evpTicketPrices` (zóny × tarify, v centoch): z nich sa vypočíta `min_price` / `max_price` v EUR. Čas začiatku
   (`evtDateOffset`) sa prevedie na čas s offsetom zóny `Europe/Rome`.
4. **Validácia v Jave.** Dávka bez `scrapedAt`, `sourceUrl` alebo bez udalostí sa odmietne. Každá udalosť musí mať
   `event_id`, názov a začiatok, a `sold_tickets` musí byť `NULL` so stavom `NOT_PUBLISHED`. Pri chybe sa neuloží
   nič (*all-or-nothing*).
5. **Zápis.** Celá dávka sa uloží v jednej transakcii (`LaScalaStorage.save`). Až potom sa udalosti publikujú
   do Kafky a RabbitMQ.

## 2.2 Model tabuľky `lascala`

| Skupina | Stĺpce | Poznámka |
|---|---|---|
| identita | `id`, `event_id` | `event_id` = `evtId` zo zdroja |
| popis | `title`, `category`, `starts_at` (timestamptz), `time_zone`, `booking_url` | |
| ceny | `min_price`, `max_price`, `currency` (vždy EUR) | rozpätie zverejnených taríf vrátane vypredaných zón (overené v 2.5) |
| dostupnosť | `available_seats` | online dostupnosť, nie kapacita sály; v analyzovaných dátach `evpAvailability`, ktorý počíta miesto raz za každú tarifu (2.5); od 6. 12. 2026 súčet `avail` cez zóny |
| reálny predaj | `sold_tickets` (vždy NULL), `sold_tickets_status = NOT_PUBLISHED` | zdroj predaj nezverejňuje |
| syntetický predaj | `simulated_sold_tickets`, `simulated_sold_price`, `simulation_*` | kapitola 3 |
| audit | `scraped_at`, `source_url`, `raw_source` (text) | `raw_source` = pôvodný JSON riadok predstavenia, teda raw vrstva |

Integritné obmedzenia: `UNIQUE (event_id, scraped_at)` zodpovedá grainu *jedno predstavenie v jednom
scrape*. Indexy: `(event_id, scraped_at)` a `(starts_at)`.

Model je rovnako ako pri letenkách **append-only snapshot**. Na rozdiel od leteniek má La Scala stabilný
prirodzený kľúč (`event_id`), takže históriu jedného predstavenia možno sledovať priamo.

## 2.3 Ako zber reálne bežal

Kód uvádza tri crony (2.1). Podľa minút behov v dátach bežali postupne všetky tri:

| Obdobie (UTC) | Spúšťač | Behov | Poznámka |
|---|---|---|---|
| 13. 10. 15:01 – 14. 10. 12:20 | default v kóde `0 5,20,35,50` + behy pri štarte | 58 + 7 | pravdepodobne bez profilu `prod`; ceny `NULL` (2.6) |
| 14. 10. 12:23 – 12:40 | ~2 min (profil `local`) | 10 | krátke testovanie |
| od 14. 10. 12:30 | `prod` `0 */15 * * * *` | 1 964 | do konca exportu |
| 18. 10., 28. 10. | ručné reštarty (`on-startup`) | 5 | |

- **Prod cron každých 15 min je potvrdený.** Medián medzery medzi behmi je 15,01 min a 98,5 % medzier
  má 15 ± 1 min. `scraped_at` je 3 – 8 s po spúšťači, beh teda trvá sekundy, takže
  na rozdiel od Kiwi (kapitola 1.3) `running` nepreskakuje žiadne spúšťače.
- **Výpadok:** jediný dlhší ako 1 h, 14. 10. 04:20 – 10:40 UTC (6,3 h). Letenky majú v tom istom čase
  výpadok 04:13 – 11:00 (kapitola 1.3), išlo teda o výpadok servera, nie zdroja.
- **Zmena URL feedu:** od 19. 10. 09:00 UTC má `source_url` parameter `&saleStatus=onsale`
  (25 158 riadkov pred zmenou, 109 724 po nej, jeden beh 19. 10. 12:30 ešte so starou URL). URL nie je v kóde,
  `la_scala.py` ju zachytí z volania stránky, zmenu teda urobil web divadla. Počet predstavení v behu sa pri nej
  nezmenil (51 – 52).
- **Zmena formátu feedu:** od 19. 10. pribudli v `raw_source` polia `isOnSale` a `saleDateBegin`
  (chýbajú v 25 106 riadkoch). Do entity sa nedostali, sú iba v raw vrstve.

## 2.4 Čo obsahuje export

| | Hodnota |
|---|---|
| riadkov (úplných) | **134 882** |
| behov scrapera (rôznych `scraped_at`) | 2 044 |
| obdobie zberu | 13. 10. 15:01 – 3. 11. 2026 23:30 UTC (21 dní) |
| predstavení (`event_id`) / titulov / kategórií | **92** / 38 / 10 |
| začiatky predstavení | 13. 10. 2026 – 14. 11. 2027 (90 z 92 do júna 2027) |
| predstavení v jednom behu | 33 (13. 10.) → 52 (17. 10.) → 77 (od 26. 10.), max 81 |
| snapshotov na predstavenie | min 14, medián 1 299, max 2 044 |
| duplicity `(event_id, scraped_at)` | 0 |
| mena / časová zóna | vždy EUR / `Europe/Rome` |

Predstavenia podľa kategórie (kategória je `navDescr` zo zdroja):

| Kategória | Predstavení | Riadkov |
|---|---|---|
| Ballet | 28 | 44 540 |
| Opera | 17 | 28 891 |
| Symphony Concerts | 15 | 21 711 |
| Chamber music at Toscanini Boxes Foyer | 9 | 12 430 |
| Great Operas for Children | 7 | 8 365 |
| Concerts for Children | 7 | 6 019 |
| Exceptional Concerts | 4 | 5 690 |
| Guest Orchestras | 3 | 3 894 |
| Voice Recital | 1 | 2 044 |
| Great Pianists at La Scala | 1 | 1 298 |

**Životný cyklus predstavení.** V prvom behu bolo 34 predstavení, 58 pribudlo neskôr (najmä 14., 16., 21.
a 26. 10., keď sa otvoril predaj ďalších titulov). 16 predstavení z feedu zmizlo, všetky v čase svojho začiatku.
Žiadne predstavenie nezmizlo pred začiatkom (nič nebolo zrušené). 15 predstavení má snapshot ešte do 45 min
po začiatku (feed ich drží, kým sa nezačnú).

## 2.5 Ceny a dostupnosť

Ceny pri poslednom pozorovaní predstavenia:

| Kategória | Predstavení | Ø min (EUR) | Ø max (EUR) | najvyššia max |
|---|---|---|---|---|
| Ballet | 27 | 10,00 | 237,78 | 300,00 |
| Opera | 17 | 18,24 | 491,18 | **3 500,00** |
| Symphony Concerts | 15 | 10,00 | 142,00 | 150,00 |
| Chamber music at Toscanini Boxes Foyer | 9 | 24,89 | 24,89 | 25,00 |
| Great Operas for Children | 7 | 1,57 | 49,14 | 50,00 |
| Concerts for Children | 7 | 1,57 | 24,00 | 25,00 |
| ostatné (4 kategórie) | 9 | 10,00 | 138,89 | 210,00 |

- 3 500 EUR je *Otello – Opening Night (7 December)*, teda **Prima della Scala**. Predstavenie bolo prakticky
  vypredané: 0 voľných miest v 81 % snapshotov, inak najviac 8 miest (vrátené lístky). Celý zber vypredaný bol iba jeden komorný koncert (15. 11.).
- Ceny sú stabilné: rozpätie sa zmenilo iba pri 6 predstaveniach (detské tituly, napr. min 1 → 5 EUR alebo max
  35 → 25 EUR po stiahnutí drahšej zóny). Termín (`starts_at`) sa zmenil pri jednom predstavení (31. 12. 18:00 → 17:00, zmena 3. 11.).
- **Rozpätie cien je naozaj rozpätie všetkých taríf** vrátane vypredaných zón (zhoda s XML v 100 % riadkov s cenou).
  Rozpätie iba zón s voľným miestom by sa zhodovalo len v 53 % riadkov. `min_price` teda nie je „najlacnejší
  lístok, ktorý sa dá kúpiť“.
- **`available_seats` nie je počet voľných miest.** Feed počíta voľné miesto zóny raz za každú tarifu (INTERO,
  RIDOTTO GIOVANI …): `evpAvailability = Σ zóna.avail × počet taríf zóny` platí v 99,99 % riadkov,
  `= Σ zóna.avail` iba v 79,5 %. V súčte cez všetky riadky je `available_seats` o **33 % vyššie** ako skutočný
  počet voľných miest podľa zón. DWH preto počíta opravenú mieru `seats_by_zone` (kapitola 7.3).
  *Opravené v kóde 6. 12. 2026:* `la_scala.py` (`zone_seats`) plní `availableSeats` súčtom `avail` cez zóny
  XML, každú zónu raz (rovnaká definícia ako `seats_by_zone`); `evpAvailability` ostáva iba v `raw_source`
  a použije sa len vtedy, keď riadok nemá XML zón. Kontrola na vzorke raw zóny (34 356 riadkov): pôvodný súčet je
  1,32× vyšší než nový. Analyzované historické dáta vznikli starou verziou, `seats_by_zone` v ETL preto ostáva potrebná.
- 13 predstavení bolo pri poslednom pozorovaní vypredaných, 22 478 riadkov (17 %) má 0 voľných miest.
- Dostupnosť sa medzi behmi znížila 6 380-krát a zvýšila 2 100-krát (vrátené lístky, uvoľnené zóny).
  24-krát klesla o viac ako 300 miest za 15 min. Tieto poklesy padli iba do 4 behov (napr. 26. 10. 13:15 UTC štyri
  detské koncerty naraz) a pri 18 z nich sa zmenil počet otvorených zón: išlo o stiahnutie zóny z online predaja, nie o predaj.

## 2.6 Zistené problémy dát (vstup pre ETL)

1. **Useknutý export** (posledný riadok neúplný). Načítanie do stagingu ho musí odrezať
   (`dwh/lascala/03_load_staging.sql`).
2. **Ceny `NULL` v prvých 61 behoch** (2 067 riadkov, 13. 10. 15:01 – 14. 10. 11:35 UTC), hoci `raw_source`
   ceny obsahuje. Na serveri zrejme bežala staršia verzia skriptu bez výpočtu rozpätia (prod spúšťa vlastnú
   kópiu `C:/Users/vmware/Desktop/python/la_scala.py`, nie súbor z repozitára). Ceny sa dajú dopočítať z XML;
   v DWH ostávajú `NULL` (fakt = zdroj), analýza ich vynecháva.
3. **`available_seats` nadhodnocuje voľné miesta** (2.5). Správna hodnota je iba v `raw_source`.
   Opravené v kóde 6. 12. 2026 (`zone_seats` v `la_scala.py`); pre históriu platí oprava v ETL (`seats_by_zone`).
4. **Simulovaný predaj zdedil obe chyby** (kapitola 3.2): počíta z nadhodnoteného `available_seats` a stiahnutie
   zóny považuje za predaj.
5. **Nerovnaký počet predstavení v behu** (33 → 81): nové predstavenia pribúdajú pri otvorení predaja.
   Súčty cez čas (napr. „voľné miesta za deň“) treba robiť po predstaveniach, nie po behoch.
6. **Prvý deň iný cron** (každých 15 min, ale o 5 min posunutý) a 6,3 h výpadok 14. 10. Denné agregácie
   majú 37 – 100 behov za deň, preto analýza priemeruje najprv za deň a predstavenie.
7. `sold_tickets` je `NULL` a `sold_tickets_status = NOT_PUBLISHED` vo všetkých riadkoch, ako vyžaduje validácia.
   `max_price < min_price` sa nevyskytuje.

## 2.7 Pozorovania z kódu

- `la_scala.py` obsahuje funkciu `simulate_sales` (metóda `SYNTHETIC_UNIFORM_V1`), ktorú Java nevolá.
  Platná simulácia je v `LaScalaSalesSimulator` (kapitola 3). README tak opisuje už nepoužívanú metódu.
- `LaScalaWebhookNotifier` je implementovaný, ale v oboch profiloch vypnutý (`lascala.webhook.enabled=false`).
- Ceny sa ukladajú iba ako rozpätie. Jednotlivé zóny a tarify ostávajú iba v `raw_source`, odkiaľ ich možno
  v staging vrstve rozbaliť.
