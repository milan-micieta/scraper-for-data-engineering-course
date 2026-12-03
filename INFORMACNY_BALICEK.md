# Informačný balíček (Information Package) pre dátový sklad: Letenky & Teatro alla Scala

**Predmet:** Dátové inžinierstvo  
**Tím:** Milan Mičieta, Michaleková, Mikolaj  
**Dátum:** November 2026  
**Metodologický rámec:** Paulraj Ponniah: *Data Warehousing Fundamentals: A Comprehensive Guide for IT Professionals*

> **Poznámka k rozsahu.** Informačný balíček je biznisový pohľad: obsahuje dimenzie, ich hierarchie a miery. Surogátne kľúče (SK), business kľúče (BK) a technické atribúty (`valid_from`, `is_current`) patria do fyzického návrhu a sú uvedené až v kapitole 6. Všetky prvky balíčkov sú pokryté entitami `FlightPrice` a `LaScala`, alebo sú z nich odvoditeľné (označené *odvodená*). Prvky, ktoré by vyžadovali rozšírenie scrapera, sú uvedené samostatne v bodoch 2.3 a 3.3.

---

## 2. Informačný balíček 1: Sledovanie cien a dynamiky predaja leteniek

### 2.1 Biznis kontext a deklarácia zrna
* **Biznis proces:** Periodický zber ponukových cien leteniek z agregátora Kiwi.com a simulovaného predaja na jednosmerných letoch do Milána zo stredoeurópskych uzlov (Viedeň, Budapešť, Bratislava, Košice).
* **Typ faktovej tabuľky:** Periodický snapshot (Periodic Snapshot Fact Table).
* **Deklarácia zrna (Grain):** *Jeden riadok faktovej tabuľky predstavuje jedno pozorovanie ceny a simulovaného predaja letu na trase (origin, destination) s daným časom odletu pri jednom behu scrapera.*
* **Poznámka:** Zdroj neposkytuje identifikátor letu, preto je zrno definované ako dvojica lokalít (odlet z, prílet do) × čas odletu × čas zberu.

### 2.2 Diagram informačného balíčka (Ponniah formát)

| Odlet (Departure) | Zber (Scrape) | Odlet z (Origin) | Prílet do (Destination) | Zdroj (Source) | Predstih (Lead Time) | Mena (Currency) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** |
| Rok odletu | Rok zberu | Krajina odletu | Krajina príletu | Zdroj (`source`, napr. Kiwi) | Kategória predstihu (<7 d, 7–14 d, 14–30 d, 30–60 d, >60 d) | Kód meny (ISO 4217) |
| Mesiac odletu | Mesiac zberu | Mesto odletu | Mesto príletu | | Týždne do odletu | |
| Deň odletu (+ príznaky víkend, sviatok; *odvodené z dim_date*) | Deň zberu | Letisko odletu (podľa obsahu `origin`) | Letisko príletu (podľa obsahu `destination`) | | Dni do odletu | |
| Hodina odletu | Hodina zberu | | | | | |
| Minúta odletu | Minúta zberu | | | | | |

> **Odlet z** a **Prílet do** sú dve roly jednej dimenzie `Dim_Location` (rovnako ako `Dim_Date` vystupuje v rolách odlet a zber). Miláno je v nej jeden riadok, ktorý je cieľom letu a zároveň miestom konania predstavení La Scaly.

> **Simulácia.** Predaj je syntetický (zdroj reálny predaj nezverejňuje), čo vyjadrujú názvy mier `simulated_*`. Samostatná dimenzia simulácie sa nezavádza, pretože všetky riadky vznikajú rovnakou metódou. Metóda a seed (`simulation_method`, `simulation_seed`) ostávajú ako metadáta v staging vrstve.

#### Fakty a miery (Measures / Facts)

| Názov miery | Popis a význam | Typ aditivity | Jednotka | Agregačné pravidlo |
| :--- | :--- | :--- | :--- | :--- |
| `price` | Ponuková cena letenky v mene zdroja (`currency`) | **Neaditívna** | Mena zdroja | `AVG`, `MIN`, `MAX`; nikdy nesčítať cez čas; neagregovať cez rôzne meny |
| `simulated_sold_tickets` | Simulovaný počet predaných lístkov od predchádzajúceho zberu | **Aditívna** | ks | `SUM` cez všetky dimenzie |
| `simulated_revenue` | Simulovaná tržba: `simulated_sold_tickets × price` (*odvodená*) | **Aditívna** (v rámci jednej meny) | Mena zdroja | `SUM` |
| `simulation_capacity` | Simulovaná kapacita letu | **Neaditívna** | ks (sedadlá) | `MAX` alebo `AVG` |
| `remaining_capacity` | Zostávajúca kapacita: `simulation_capacity − kumulatívny predaj` (*odvodená*) | **Semi-aditívna** | ks (sedadlá) | Sčítať cez lety v jednom okamihu, **nie cez čas** |
| `occupancy_pct` | Obsadenosť (*odvodená, neukladá sa*) | **Neaditívna** | % | V dotaze: `SUM(sold) / SUM(capacity) * 100` |

> `lead_days` (rozdiel `departure_time − scraped_at`) je atribút dimenzie Predstih, nie miera, a preto je uvedený len v dimenzii.

### 2.3 Rozšírenia scrapera (mimo súčasných entít)
Entita `FlightPrice` neobsahuje: prepravcu / aerolíniu, číslo letu, príznak priameho letu, vzdialenosť, kurz na EUR a názov letiska. Ak ich scraper doplní, rozšíri sa dimenzia Zdroj o `carrier_name`, `carrier_type` a `is_direct_flight`, miera `distance_km` (je vlastnosťou dvojice lokalít, nie jednej lokality) a miera `price_eur`. Do odovzdanej verzie balíčka patria len vtedy, ak ich skutočne implementujete.

---

## 3. Informačný balíček 2: Sledovanie predstavení a predaja vstupeniek Teatro alla Scala

### 3.1 Biznis kontext a deklarácia zrna
* **Biznis proces:** Zber cenového rozpätia, voľných miest a simulovaného predaja vstupeniek na podujatia v Teatro alla Scala (Miláno).
* **Typ faktovej tabuľky:** Periodický snapshot (Periodic Snapshot Fact Table).
* **Deklarácia zrna (Grain):** *Jeden riadok faktovej tabuľky predstavuje jedno pozorovanie dostupnosti a cenového rozpätia konkrétneho predstavenia (`event_id`) pri jednom behu scrapera.*

### 3.2 Diagram informačného balíčka (Ponniah formát)

| Predstavenie (Performance Time) | Zber (Scrape) | Predstavenie (Performance) | Predstih (Lead Time) | Mena (Currency) |
| :--- | :--- | :--- | :--- | :--- |
| **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** |
| Rok predstavenia | Rok zberu | Kategória (`category`) | Kategória predstihu (<7 d, 7–14 d, 14–30 d, 30–60 d, >60 d) | Kód meny |
| Mesiac predstavenia | Mesiac zberu | Titul (`title`) | Týždne do predstavenia | |
| Deň predstavenia (+ príznaky víkend, sviatok; *odvodené z dim_date*) | Deň zberu | Konkrétne predstavenie (`event_id`) | Dni do predstavenia | |
| Hodina začiatku (+ `time_zone`) | Hodina zberu | | | |
| Minúta začiatku | Minúta zberu | | | |

> Divadlo je jedno (Teatro alla Scala), preto samostatná dimenzia scény by mala jediný riadok. Názov divadla je konštantný atribút a v modeli sa nerozpadá na dimenziu.

#### Fakty a miery (Measures / Facts)

| Názov miery | Popis a význam | Typ aditivity | Jednotka | Agregačné pravidlo |
| :--- | :--- | :--- | :--- | :--- |
| `min_price` | Najnižšia dostupná cena vstupenky | **Neaditívna** | Mena zdroja | `MIN` (nesčítať) |
| `max_price` | Najvyššia dostupná cena vstupenky | **Neaditívna** | Mena zdroja | `MAX` (nesčítať) |
| `available_seats` | Počet voľných sedadiel pri zbere | **Semi-aditívna** | ks (sedadlá) | Sčítať cez predstavenia v rovnakom čase, **nie cez čas** |
| `simulated_sold_tickets` | Simulovaný predaj od predchádzajúceho zberu | **Aditívna** | ks | `SUM` |
| `simulated_sold_price` | Jednotková cena predanej vstupenky v simulácii | **Neaditívna** | Mena zdroja | `AVG` |
| `simulated_revenue` | `simulated_sold_tickets × simulated_sold_price` (*odvodená*) | **Aditívna** | Mena zdroja | `SUM` |
| `simulation_capacity` | Simulovaná kapacita (metadáta simulácie) | **Neaditívna** | ks | `MAX` alebo `AVG` |

> **Obsadenosť.** Vzorec `1 − available_seats / simulation_capacity` mieša reálne dáta (voľné miesta zo zdroja) so syntetickými (kapacita simulácie). Preto `occupancy_pct` do balíčka nezaraďujeme. Ak ju v analýze použijete, musí byť výslovne označená ako čiastočne simulovaná.
>
> **Reálny predaj.** Pole `sold_tickets` je nullable, pretože zdroj reálny predaj nezverejňuje. Do balíčka ho nezaraďujeme.

### 3.3 Rozšírenia scrapera (mimo súčasných entít)
Entita `LaScala` neobsahuje: príznak premiéry / typ predstavenia, sálu, dirigenta, cenový sektor a kapacitu sály. Ak ich scraper doplní, pridajú sa ako atribúty dimenzie Predstavenie (`is_premiere`, `hall_name`, `conductor`) a prípadne ako samostatná dimenzia cenového sektora.

---

## 4. Konformné dimenzie a Bus matica podniku (Enterprise Bus Matrix)

V zmysle Kimballovej metodológie prepájame jednotlivé dátové marty prostredníctvom **konformných (zdieľaných) dimenzií**.

### 4.1 Bus matica procesov a dimenzií

| Obchodný proces / Data Mart | Dim_Date (rola: odlet / predstavenie) | Dim_Date (rola: zber) | Dim_Time_of_Day | Dim_Lead_Time | Dim_Currency | Dim_Location | Dim_Source | Dim_Performance |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Letenky (Flight Prices & Sales)** | **X** | **X** | **X** | **X** | **X** | **X** (roly: odlet z, prílet do) | **X** | |
| **Teatro alla Scala (Performances)** | **X** | **X** | **X** | **X** | **X** | **X** (rola: miesto konania, Miláno) | | **X** |

**Konformné dimenzie:** `Dim_Date` (v rolách), `Dim_Time_of_Day`, `Dim_Lead_Time` (jednotné kategórie predstihu v oboch martoch), `Dim_Currency` a `Dim_Location`.  
**Dimenzie jedného martu:** `Dim_Source` (letenky), `Dim_Performance` (La Scala).

**Geografia.** `Dim_Location` (krajina → mesto → letisko) je zdieľaná. Miláno je v nej jeden riadok, ktorý je v letenkách cieľom (rola *Prílet do*) a v La Scale miestom konania. Entita `LaScala` lokalitu neukladá, preto je `venue_location_key` konštantný (Miláno) a nastavuje sa v ETL. Vďaka tomu sa dajú letenky do Milána a predstavenia v Miláne porovnávať aj cez lokalitu, nielen cez dátum.

### 4.2 Synergia a analytický zmysel prepojenia
Vďaka konformnej dimenzii dátumu a jednotným kategóriám predstihu dokáže analytický tím zodpovedať otázky:
- *Mení sa cena a simulovaný predaj leteniek z Viedne / Budapešti v dňoch, na ktoré pripadajú predstavenia v La Scale (napr. otvorenie sezóny 7. decembra)?*
- *Aký je predstih nákupu vstupeniek v porovnaní s predstihom leteniek?*

Dotazy prebiehajú vzorom **drill-across**: každý fakt sa agreguje samostatne na spoločnú úroveň (dátum, kategória predstihu) a výsledky sa spoja.

---

## 5. Stratégia pomaly sa meniacich dimenzií (SCD)

Pre každý atribút dimenzií je explicitne zvolená stratégia riadenia zmien. Stratégie vychádzajú z toho, čo scraper skutočne ukladá.

| Dimenzia | Atribút | Typ SCD | Zdôvodnenie a mechanizmus |
| :--- | :--- | :--- | :--- |
| **Dim_Performance** | `event_id` | **Typ 0 (Fixed)** | Business kľúč, nemení sa. |
| **Dim_Performance** | `title`, `category`, `booking_url` | **Typ 1 (Overwrite)** | Oprava preklepu, úprava žánru alebo zmena URL. Historická hodnota nemá analytický význam; riadok sa prepíše cez `ON CONFLICT (event_id) DO UPDATE`. |
| **Dim_Performance** | `starts_at`, `time_zone` | **Typ 2 (Verzionovanie)** | Presun predstavenia na iný termín je analyticky zaujímavý (zmena predstihu). Pridá sa nový riadok s novým SK, `valid_from`, `valid_to` a `is_current`. |
| **Dim_Location** | `airport_code`, `city`, `country` | **Typ 0 (Fixed)** | Kódy letísk, mestá a krajiny sa nemenia. Zmena by znamenala novú lokalitu, nie novú verziu. |
| **Dim_Source** | `source_name` | **Typ 1 (Overwrite)** | Zmena oficiálneho názvu zdroja. |
| **Dim_Currency** | `currency_code` | **Typ 0 (Fixed)** | Číselník ISO mien je stabilný. |

---

## 6. Prechod z informačného balíčka na STAR schému (Logická architektúra)

Tu sa zavádzajú SK, BK a technické polia. Dimenzie z bus matice sa mapujú na tabuľky, miery na stĺpce faktových tabuliek.

```
Konformné (zdieľané) dimenzie:

+----------------------+  +----------------------+  +----------------------+
| dim_date             |  | dim_time_of_day      |  | dim_location         |
+----------------------+  +----------------------+  +----------------------+
| PK date_key          |  | PK time_key          |  | PK location_key      |
|    full_date         |  |    hour              |  |    airport_code      |
|    year              |  |    minute            |  |    city              |
|    month             |  +----------------------+  |    country           |
|    day               |                            +----------------------+
|    day_of_week       |
|    is_weekend        |
|    holiday_flag      |
+----------------------+

+----------------------+  +----------------------+
| dim_lead_time        |  | dim_currency         |
+----------------------+  +----------------------+
| PK lead_time_key     |  | PK currency_key      |
|    lead_days         |  |    currency_code     |
|    lead_weeks        |  +----------------------+
|    lead_bucket       |
+----------------------+

Dimenzie jedného martu:

+----------------------+  +----------------------+
| dim_source           |  | dim_performance      |
+----------------------+  +----------------------+
| PK source_key        |  | PK performance_key   |
|    source_name       |  | BK event_id          |
+----------------------+  |    title             |
                          |    category          |
                          |    booking_url       |
                          |    starts_at         |
                          |    time_zone         |
                          |    valid_from        |
                          |    valid_to          |
                          |    is_current        |
                          +----------------------+

Faktové tabuľky:

+------------------------------------------------------------------+
| fact_flight_snapshot                                             |
+------------------------------------------------------------------+
| PK flight_fact_id                                                |
| FK departure_date_key         -> dim_date (rola: odlet)          |
| FK departure_time_key         -> dim_time_of_day                 |
| FK scrape_date_key            -> dim_date (rola: zber)           |
| FK scrape_time_key            -> dim_time_of_day                 |
| FK origin_location_key        -> dim_location (rola: odlet z)    |
| FK destination_location_key   -> dim_location (rola: prílet do)  |
| FK source_key                 -> dim_source                      |
| FK currency_key               -> dim_currency                    |
| FK lead_time_key              -> dim_lead_time                   |
|    price                                                         |
|    simulated_sold_tickets                                        |
|    simulation_capacity                                           |
|    simulated_revenue (odvodená)                                  |
+------------------------------------------------------------------+

+------------------------------------------------------------------+
| fact_lascala_snapshot                                            |
+------------------------------------------------------------------+
| PK lascala_fact_id                                               |
| FK performance_key            -> dim_performance                 |
| FK perf_date_key              -> dim_date (rola: predstavenie)   |
| FK perf_time_key              -> dim_time_of_day                 |
| FK scrape_date_key            -> dim_date (rola: zber)           |
| FK scrape_time_key            -> dim_time_of_day                 |
| FK venue_location_key         -> dim_location (rola: miesto konania)|
| FK currency_key               -> dim_currency                    |
| FK lead_time_key              -> dim_lead_time                   |
|    min_price, max_price                                          |
|    available_seats                                               |
|    simulated_sold_tickets                                        |
|    simulated_sold_price                                          |
|    simulated_revenue (odvodená)                                  |
|    simulation_capacity                                           |
+------------------------------------------------------------------+
```

> `dim_date`, `dim_time_of_day`, `dim_location`, `dim_lead_time` a `dim_currency` sú zdieľané oboma faktovými tabuľkami (konformné dimenzie). `dim_date`, `dim_time_of_day` a `dim_location` sa používajú v rolách (odlet / predstavenie, zber, odlet z / prílet do), pričom ide vždy o jednu fyzickú tabuľku s aliasmi pri dotazovaní.

### 6.1 Surogátne kľúče (Surrogate Keys)
* Každá dimenzionálna tabuľka používa **umelý číselný surogátny kľúč** (`SERIAL` / `INT` generovaný sekvenciou DWH).
* **Výhody:**
  1. Nezávislosť od produkčných kľúčov zdrojov (chráni pred zmenou formátov ID v Kiwi či La Scale).
  2. Umožňuje SCD Typ 2 (viac riadkov pre ten istý `event_id` v čase).
  3. Menšie indexy a rýchlejšie JOIN operácie (porovnanie integerov namiesto dlhých reťazcov ako URL alebo event ID).

### 6.2 Mapovanie na zdrojové entity
| Faktová tabuľka | Zdrojová entita | Poznámka |
| :--- | :--- | :--- |
| `fact_flight_snapshot` | `flight_prices` (`FlightPrice`) | 1 riadok zdroja = 1 riadok faktu |
| `fact_lascala_snapshot` | `lascala` (`LaScala`) | Unikátnosť `(event_id, scraped_at)` zodpovedá zrnu |

`venue_location_key` vo `fact_lascala_snapshot` nemá zdrojový stĺpec; je to konštanta (Miláno) nastavená v ETL.

Stĺpce `simulation_method` a `simulation_seed` sa do dátového skladu nenačítavajú (zostávajú v staging vrstve).

Stĺpec `raw_source` z entity `LaScala` sa do dátového skladu nenačítava (zostáva v staging vrstve).

---