# Informačný balíček (Information Package) pre dátový sklad: Letenky, Teatro alla Scala a predaje iných tímov

**Predmet:** Dátové inžinierstvo  
**Tím:** Milan Mičieta, Lucia Michaleková, Kristián Mikolaj  
**Dátum:** December 2026  
**Metodologický rámec:** Paulraj Ponniah: *Data Warehousing Fundamentals: A Comprehensive Guide for IT Professionals*

> **Poznámka k rozsahu.** Informačný balíček je biznisový pohľad: obsahuje dimenzie, ich hierarchie a miery. Surogátne kľúče (SK), business kľúče (BK), degenerované dimenzie a technické atribúty (`valid_from`, `is_current`) patria do fyzického návrhu a sú uvedené až v časti 6. Balíčky zodpovedajú implementácii v `dwh/flights/01_ddl.sql`, `dwh/lascala/01_ddl.sql` a `dwh/external/01_ddl.sql` (kapitola 7). Prvky, ktoré by vyžadovali rozšírenie scrapera, sú uvedené samostatne v bodoch 1.3 a 2.3.

---

## 1. Informačný balíček 1: Sledovanie cien a dynamiky predaja leteniek

### 1.1 Biznis kontext a deklarácia zrna
- **Biznis proces:** Periodický zber najlacnejšej priamej jednosmernej ponuky do Milána z agregátora Kiwi.com (odlet z Viedne, Budapešti a Bratislavy) a z webu aerolínie Ryanair (odlet z Viedne a Budapešti), doplnený simulovaným predajom.
- **Typ faktovej tabuľky:** Periodický snapshot (Periodic Snapshot Fact Table).
- **Deklarácia zrna (Grain):** *Jeden riadok faktovej tabuľky predstavuje najlacnejšiu priamu ponuku jedného zdroja pre jedno miesto odletu a jeden deň odletu, pozorovanú v jednom behu scrapera* (1 riadok `flight_prices` = 1 riadok faktu).
- **Poznámka:** Zdroj neposkytuje identifikátor letu, preto zrno tvorí zdroj × miesto odletu × čas odletu × čas zberu.

### 1.2 Diagram informačného balíčka (Ponniah formát)

| Odlet (Departure) | Zber (Scrape) | Odlet z (Origin) | Prílet do (Destination) | Zdroj (Source) | Predstih (Lead Time) | Mena (Currency) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** |
| Rok odletu | Rok zberu | Krajina odletu | Krajina príletu | Typ zdroja (agregátor / aerolínia) | Kategória predstihu (<7 d, 7–14 d, 14–30 d, 30–60 d, >60 d) | Kód meny (ISO 4217: EUR, HUF) |
| Štvrťrok odletu | Štvrťrok zberu | Mesto odletu | Mesto príletu | Zdroj (Kiwi.com, Ryanair) | Týždne do odletu | |
| Mesiac odletu | Mesiac zberu | Letisko odletu (IATA: VIE, BUD, BTS) | Letisko príletu (MIL = všetky letiská Milána) | | Dni do odletu | |
| Deň odletu | Deň zberu | | | | | |
| Časť dňa odletu | Časť dňa zberu | | | | | |
| Hodina odletu | Hodina zberu | | | | | |
| Minúta odletu | Minúta zberu | | | | | |
| **Atribúty:** ISO týždeň, názov mesiaca, deň v týždni, víkend, štátny sviatok v Taliansku | **Atribúty:** rovnaké ako pri odlete | **Atribúty:** názov letiska, kód krajiny | **Atribúty:** názov letiska, kód krajiny | | | **Atribúty:** názov meny |

> **Odlet z** a **Prílet do** sú dve roly jednej dimenzie `Dim_Location` (rovnako ako `Dim_Date` a `Dim_Time_of_Day` vystupujú v rolách odlet a zber). Miláno je v nej jeden riadok (`MIL`), ktorý je cieľom letu a zároveň miestom konania predstavení La Scaly. Úroveň je mesto, lebo Kiwi vracia iba slug mesta. ISO týždeň tvorí alternatívnu hierarchiu rok → ISO týždeň → deň (týždeň nie je podriadený mesiacu).

> **Simulácia.** Predaj je syntetický (zdroj reálny predaj nezverejňuje), čo vyjadrujú názvy mier `simulated_*`. Samostatná dimenzia simulácie sa nezavádza, pretože všetky riadky vznikajú rovnakou metódou. Metóda a seed (`simulation_method`, `simulation_seed`) ostávajú ako metadáta v staging vrstve.

#### Fakty a miery (Measures / Facts)

| Názov miery | Popis a význam | Typ aditivity | Jednotka | Agregačné pravidlo |
| :--- | :--- | :--- | :--- | :--- |
| `price` | Ponuková cena letenky v mene zdroja (Ryanair z Budapešti vracia HUF) | **Neaditívna** | Mena zdroja | `AVG`, `MIN`, `MAX`; nesčítať; neagregovať cez rôzne meny |
| `eur_rate` | Kurz ECB (jednotiek meny za 1 EUR) platný k dňu zberu; EUR = 1 | **Neaditívna** | jednotky / EUR | iba informatívne, `AVG` v rámci meny |
| `price_eur` | Cena prepočítaná na EUR: `price / eur_rate` | **Neaditívna** | EUR | `AVG`, `MIN`, `MAX` cez všetky zdroje a meny |
| `simulated_sold_tickets` | Simulovaný počet predaných leteniek od predchádzajúceho zberu (`NULL` pred nasadením generátora) | **Aditívna** | ks | `SUM` cez všetky dimenzie |
| `simulated_revenue_eur` | Simulovaná tržba: `simulated_sold_tickets × price_eur` | **Aditívna** | EUR | `SUM` cez všetky dimenzie |
| `simulation_capacity` | Simulovaná kapacita letu (metadáta generátora) | **Neaditívna** | ks (sedadlá) | `MAX` alebo `AVG`, iba informatívne |

> `lead_days` (deň odletu − deň zberu v UTC) je atribút dimenzie Predstih, nie miera. Zostávajúca kapacita a obsadenosť sa neukladajú, lebo generátor kapacitu nevynucuje (kapitola 3.1).

### 1.3 Rozšírenia scrapera (mimo súčasných entít)
Entita `FlightPrice` neobsahuje číslo letu, prevádzkujúceho prepravcu pri ponukách z Kiwi, konkrétne letisko v Miláne (Kiwi vracia iba mesto) a vzdialenosť. Ak ich scraper doplní, pribudne dimenzia prepravcu (možno zdieľať `Dim_Airline` z balíčka 3), atribút letiska príletu na úrovni IATA (MXP, LIN, BGY) a miera `distance_km` (vlastnosť dvojice lokalít).

---

## 2. Informačný balíček 2: Sledovanie predstavení a predaja vstupeniek Teatro alla Scala

### 2.1 Biznis kontext a deklarácia zrna
- **Biznis proces:** Zber cenového rozpätia, voľných miest (aj podľa zón hľadiska) a simulovaného predaja vstupeniek na podujatia v Teatro alla Scala (Miláno).
- **Typ faktovej tabuľky:** Periodický snapshot (Periodic Snapshot Fact Table).
- **Deklarácia zrna (Grain):** *Jeden riadok faktovej tabuľky predstavuje jedno pozorovanie dostupnosti a cenového rozpätia konkrétneho predstavenia (`event_id`) pri jednom behu scrapera* (unikátnosť `(event_id, scraped_at)`).

### 2.2 Diagram informačného balíčka (Ponniah formát)

| Termín predstavenia (Performance Time) | Zber (Scrape) | Predstavenie (Performance) | Miesto konania (Venue) | Predstih (Lead Time) | Mena (Currency) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** |
| Rok predstavenia | Rok zberu | Kategória (`category`) | Krajina (Taliansko) | Kategória predstihu (<7 d, 7–14 d, 14–30 d, 30–60 d, >60 d) | Kód meny (EUR) |
| Štvrťrok predstavenia | Štvrťrok zberu | Titul (`title`) | Mesto (Miláno, `MIL`) | Týždne do predstavenia | |
| Mesiac predstavenia | Mesiac zberu | Konkrétne predstavenie (`event_id`) | | Dni do predstavenia | |
| Deň predstavenia (miestny čas Europe/Rome) | Deň zberu (UTC) | | | | |
| Časť dňa začiatku | Časť dňa zberu | | | | |
| Hodina začiatku | Hodina zberu | | | | |
| Minúta začiatku | Minúta zberu | | | | |
| **Atribúty:** ISO týždeň, deň v týždni, víkend, štátny sviatok | **Atribúty:** rovnaké | **Atribúty:** abonentný cyklus (`subscription`), odkaz na predaj (`booking_url`), začiatok (`starts_at`) a časová zóna (`time_zone`) | | | **Atribúty:** názov meny |

> Divadlo je jedno, preto sa na samostatnú dimenziu scény nerozpadá. Miesto konania je rola konformnej `Dim_Location` s konštantnou hodnotou `MIL`, nastavenou v ETL (entita `LaScala` lokalitu neukladá).

#### Fakty a miery (Measures / Facts)

| Názov miery | Popis a význam | Typ aditivity | Jednotka | Agregačné pravidlo |
| :--- | :--- | :--- | :--- | :--- |
| `min_price` | Najnižšia dostupná cena vstupenky (`NULL` v prvých 61 behoch) | **Neaditívna** | EUR | `MIN`, `AVG` (nesčítať) |
| `max_price` | Najvyššia dostupná cena vstupenky | **Neaditívna** | EUR | `MAX`, `AVG` (nesčítať) |
| `available_seats` | Voľné miesta podľa zdroja (`evpAvailability`, nadhodnotené, počíta každú tarifu) | **Semi-aditívna** | ks (sedadlá) | Sčítať cez predstavenia v jednom behu, **nie cez čas** |
| `seats_by_zone` | Opravené voľné miesta (súčet zón hľadiska) | **Semi-aditívna** | ks (sedadlá) | Sčítať cez predstavenia v jednom behu, **nie cez čas** |
| `zones_open` | Počet zón s aspoň jedným voľným miestom | **Semi-aditívna** | ks (zóny) | Sčítať cez predstavenia v jednom behu, **nie cez čas** |
| `is_sold_out` | Príznak vypredania (`seats_by_zone = 0`) | **Neaditívna** | áno / nie | `COUNT(*) FILTER (WHERE is_sold_out)` |
| `simulated_sold_tickets` | Simulovaný predaj od predchádzajúceho zberu | **Aditívna** | ks | `SUM` |
| `simulated_sold_price` | Jednotková cena predanej vstupenky v simulácii | **Neaditívna** | EUR | `AVG` |
| `simulated_revenue_eur` | `simulated_sold_tickets × simulated_sold_price` | **Aditívna** | EUR | `SUM` |
| `simulation_capacity` | Simulovaná kapacita (metadáta simulácie) | **Neaditívna** | ks | `MAX` alebo `AVG`, iba informatívne |

> **Obsadenosť.** Vzorec `1 − seats_by_zone / simulation_capacity` mieša reálne dáta (voľné miesta zo zdroja) so syntetickými (kapacita simulácie). Preto `occupancy_pct` do balíčka nezaraďujeme. Ak ju analýza použije, musí byť výslovne označená ako čiastočne simulovaná.
>
> **Reálny predaj.** Pole `sold_tickets` je nullable, pretože zdroj reálny predaj nezverejňuje. Do balíčka ho nezaraďujeme.

### 2.3 Rozšírenia scrapera (mimo súčasných entít)
Entita `LaScala` neobsahuje príznak premiéry, sálu, dirigenta ani kapacitu sály. Voľné miesta podľa zón sú v staging vrstve (`staging.lascala_zone`), do skladu ide iba agregát. Ďalšou verziou by mohla byť dimenzia zóny / cenového sektora a fakt na zrne predstavenie × zóna × beh scrapera, prípadne atribúty `is_premiere`, `hall_name`, `conductor` v dimenzii Predstavenie.

---

## 3. Informačný balíček 3: Predaje leteniek a vstupeniek od iných tímov

### 3.1 Biznis kontext a deklarácia zrna
- **Biznis proces:** Príjem udalostí o predaji leteniek a vstupeniek od ostatných tímov (skupina 1: Kafka a RabbitMQ, skupina 2: MQTT a RabbitMQ so streamom histórie, skupina 6: REST a SSE). Predaj skupiny 2 je balík letenka + vstupenka spojený cez `bundle_id`.
- **Typ faktových tabuliek:** Transakčné (Transaction Fact Table), dve tabuľky s rovnakým súborom konformných dimenzií.
- **Deklarácia zrna (Grain):**
  - *Predaj leteniek: jeden riadok = jedna udalosť predaja letenky (jedno `event_id` tímu; skupina 6 `ticket.sold`, skupina 1 správa z `flights.sales`, skupina 2 správa z `di/SKUPINA2/flights`).*
  - *Predaj vstupeniek: jeden riadok = jedna udalosť predaja vstupeniek (skupina 6 `theatre_ticket.sold`, skupina 1 správa z `theatre.sales.team9`, skupina 2 správa z `di.SKUPINA2.theatre` = 1 miesto).*

### 3.2 Diagram informačného balíčka (Ponniah formát)

| Predaj (Sale) | Odlet / predstavenie | Tím (Team) | Odkiaľ / Kam (Location) | Aerolínia (Airline) | Predstavenie iného tímu | Predstih (Lead Time) | Mena (Currency) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** | **Hierarchia:** |
| Rok predaja | Rok odletu / predstavenia | Vlastný / cudzí tím (`is_own`) | Krajina | Aerolínia (IATA kód, napr. FR, U2, W6) | Tím | Kategória predstihu | Kód meny (EUR, GBP, `XXX` = neuvedená) |
| Štvrťrok predaja | Štvrťrok | Tím (skupina 1, 2, 6, 9) | Mesto | | Miesto konania (`venue`) | Týždne do odletu / predstavenia | |
| Mesiac predaja | Mesiac | | Letisko (IATA) | | Titul | Dni do odletu / predstavenia | |
| Deň predaja (UTC) | Deň | | | | Predstavenie (`performance_bk`) | | |
| Časť dňa, hodina, minúta predaja | Časť dňa, hodina, minúta odletu (iba letenky) | | | | | | |
| **Atribúty:** ISO týždeň, deň v týždni, víkend, sviatok | **Atribúty:** rovnaké | **Atribúty:** kanál leteniek, kanál vstupeniek, príznak `has_data` | **Atribúty:** názov letiska | **Atribúty:** názov aerolínie | **Atribúty:** začiatok (`starts_at`) | | **Atribúty:** názov meny |
| letenky, vstupenky | letenky (odlet), vstupenky (predstavenie) | letenky, vstupenky | iba letenky (roly odkiaľ, kam) | iba letenky | iba vstupenky | letenky, vstupenky | letenky, vstupenky |

> Posledný riadok tabuľky uvádza, ktorá faktová tabuľka dimenziu používa. Kanál predaja (`sales_channel`), typ tarify, rezervácia, objednávka a sektor hľadiska sú degenerované dimenzie (atribúty transakcie bez vlastnej tabuľky).

#### Fakty a miery: predaj leteniek

| Názov miery | Popis a význam | Typ aditivity | Jednotka | Agregačné pravidlo |
| :--- | :--- | :--- | :--- | :--- |
| `pax` | Počet cestujúcich v predaji (skupiny 1 a 2 neuvádzajú, 1 správa = 1 letenka) | **Aditívna** | ks | `SUM` |
| `price_per_pax` | Cena za cestujúceho v pôvodnej mene | **Neaditívna** | mena tímu | `AVG`, `MIN`, `MAX` v rámci jednej meny |
| `total_price` | Tržba predaja v pôvodnej mene | **Aditívna** (v rámci meny) | mena tímu | `SUM` zoskupené podľa meny |
| `eur_rate` | Kurz ECB k dňu predaja (`NULL` = kurz nie je k dispozícii) | **Neaditívna** | jednotky / EUR | iba informatívne |
| `price_per_pax_eur` | Cena za cestujúceho v EUR | **Neaditívna** | EUR | `AVG`, `MIN`, `MAX` |
| `total_price_eur` | Tržba v EUR (`NULL` pri mene `XXX`) | **Aditívna** | EUR | `SUM` |

#### Fakty a miery: predaj vstupeniek

| Názov miery | Popis a význam | Typ aditivity | Jednotka | Agregačné pravidlo |
| :--- | :--- | :--- | :--- | :--- |
| `tickets` | Počet vstupeniek v predaji (skupina 1 predpoklad 1, skupina 2 = 1 miesto) | **Aditívna** | ks | `SUM` |
| `price_per_ticket` | Cena vstupenky v pôvodnej mene (`NULL` = skupina 1 bez ceny) | **Neaditívna** | mena tímu | `AVG` v rámci meny |
| `total_price` | Tržba predaja v pôvodnej mene | **Aditívna** (v rámci meny) | mena tímu | `SUM` zoskupené podľa meny |
| `eur_rate` | Kurz ECB (pri GBP a `XXX` zatiaľ `NULL`) | **Neaditívna** | jednotky / EUR | iba informatívne |
| `total_price_eur` | Tržba v EUR (`NULL` pri GBP a `XXX`) | **Aditívna** | EUR | `SUM` |

> Na rozdiel od snapshotov z balíčkov 1 a 2 sú tu aditívne všetky počty kusov aj tržby, lebo každý riadok je samostatná udalosť. Ceny z rôznych mien sa nikdy nemiešajú; prepočet GBP sa doplní automaticky, keď pribudnú kurzy v `staging.ecb_rate`.

---

## 4. Konformné dimenzie a Bus matica podniku (Enterprise Bus Matrix)

V zmysle Kimballovej metodológie prepájame jednotlivé dátové marty prostredníctvom **konformných (zdieľaných) dimenzií**. Všetky marty sú v jednej schéme `dwh`, takže konformné dimenzie sú fyzicky tie isté tabuľky.

### 4.1 Bus matica procesov a dimenzií

| Obchodný proces / faktová tabuľka | Dim_Date | Dim_Time_of_Day | Dim_Lead_Time | Dim_Currency | Dim_Location | Dim_Source | Dim_Performance | Dim_Team | Dim_Airline | Dim_Ext_Performance |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Ceny leteniek** (`fact_flight_snapshot`) | **X** (odlet, zber) | **X** (odlet, zber) | **X** | **X** | **X** (odlet z, prílet do) | **X** | | | | |
| **Predstavenia La Scala** (`fact_lascala_snapshot`) | **X** (predstavenie, zber) | **X** (predstavenie, zber) | **X** | **X** | **X** (miesto konania = MIL) | | **X** | | | |
| **Predaj leteniek iných tímov** (`fact_external_flight_sale`) | **X** (predaj, odlet) | **X** (predaj, odlet) | **X** | **X** | **X** (odkiaľ, kam) | | | **X** | **X** | |
| **Predaj vstupeniek iných tímov** (`fact_external_theatre_sale`) | **X** (predaj, predstavenie) | **X** (predaj) | **X** | **X** | | | | **X** | | **X** |

**Konformné dimenzie:** `Dim_Date` (v rolách), `Dim_Time_of_Day`, `Dim_Lead_Time` (jednotné kategórie predstihu vo všetkých martoch), `Dim_Currency` a `Dim_Location`.  
**Dimenzie jedného martu:** `Dim_Source` (ceny leteniek), `Dim_Performance` (La Scala), `Dim_Team`, `Dim_Airline` a `Dim_Ext_Performance` (predaje iných tímov).

**Geografia.** `Dim_Location` (krajina → mesto → letisko) je zdieľaná. Riadky VIE, BUD, BTS a KSC sú spoločné pre naše letenky aj predaje iných tímov (mart predajov doplnil ďalších 162 letísk); KSC je v dimenzii, ale náš zdroj z Košíc nemá žiadne pozorovania. Miláno (`MIL`) je v letenkách cieľom a v La Scale miestom konania.

### 4.2 Synergia a analytický zmysel prepojenia
Vďaka konformným dimenziám dokáže analytický tím zodpovedať otázky:
- *Mení sa cena a simulovaný predaj leteniek do Milána v dňoch, na ktoré pripadajú predstavenia v La Scale (napr. otvorenie sezóny 7. decembra)?* (dátum)
- *Aký je predstih nákupu vstupeniek v porovnaní s predstihom leteniek, a to pri našich pozorovaniach aj pri predajoch iných tímov?* (predstih)
- *Ako sa naše pozorované ceny z VIE, BUD a BTS líšia od cien, za ktoré iné tímy z tých istých letísk predávajú letenky?* (lokalita, dátum odletu)

Dotazy prebiehajú vzorom **drill-across**: každý fakt sa agreguje samostatne na spoločnú úroveň konformnej dimenzie (dátum, letisko, kategória predstihu) a výsledky sa spoja.

---

## 5. Stratégia pomaly sa meniacich dimenzií (SCD)

Pre každý atribút dimenzií je zvolený typ SCD. Súčasné ETL je **dávkové a idempotentné**: konformné dimenzie sa iba dopĺňajú, dimenzie martov s históriou zo snapshotov a všetky fakty sa v jednej transakcii vyprázdnia (`TRUNCATE ... RESTART IDENTITY`) a načítajú nanovo z celého stagingu. Výsledok je rovnaký, ako keby sa SCD spracúvalo postupne, lebo staging obsahuje celú históriu snapshotov. Stĺpec *Inkrementálna verzia* opisuje, ako by sa to isté robilo pri dennom dopĺňaní nových riadkov.

| Dimenzia | Atribút | Typ SCD | Čo robí ETL teraz | Inkrementálna verzia |
| :--- | :--- | :--- | :--- | :--- |
| **Dim_Date**, **Dim_Time_of_Day**, **Dim_Lead_Time** | všetky | **Typ 0 (Fixed)** | generované cez `generate_series`, `INSERT ... ON CONFLICT DO NOTHING` (sviatky jednorazovým `UPDATE`) | rovnako; pri potrebe sa doplní ďalší rok |
| **Dim_Location**, **Dim_Currency** | `airport_code`, `city`, `country`, `currency_code` | **Typ 0 (Fixed)** | každý mart doplní svoje riadky cez `ON CONFLICT DO NOTHING`, existujúce sa neprepisujú | rovnako |
| **Dim_Source** | `source_name` | **Typ 1 (Overwrite)** | `ON CONFLICT (source_code) DO UPDATE` | rovnako |
| **Dim_Team** | popis tímu a kanálov | **Typ 1 (Overwrite)** | `ON CONFLICT (team_key) DO UPDATE` | rovnako |
| **Dim_Performance** | `event_id` | **Typ 0 (Fixed)** | business kľúč | rovnako |
| **Dim_Performance** | `title`, `category`, `subscription`, `booking_url` | **Typ 1 (Overwrite)** | full reload; hodnota z posledného snapshotu predstavenia sa zapíše do všetkých jeho verzií | `UPDATE` všetkých verzií daného `event_id` pri zmene |
| **Dim_Performance** | `starts_at`, `time_zone` | **Typ 2 (Verzionovanie)** | full reload; verzie sa rekonštruujú z celej histórie snapshotov (gaps-and-islands cez `lag` a `sum() OVER`), `valid_from` = prvý zber verzie, `valid_to` = začiatok ďalšej verzie / `infinity`, `is_current` | pri novom snapshote porovnať s riadkom `is_current`; pri zmene uzavrieť starý (`valid_to`, `is_current = false`) a vložiť nový riadok s novým SK |
| **Dim_Airline**, **Dim_Ext_Performance** | názov aerolínie; titul, miesto konania, začiatok | **Typ 1 (Overwrite)** | full reload zo stagingu; popis predstavenia z posledného predaja | `INSERT ... ON CONFLICT (airline_code)` / `(team_key, performance_bk) DO UPDATE` |

**Fakty.** Všetky štyri faktové tabuľky sa teraz plnia full reloadom (`TRUNCATE` + `INSERT ... SELECT` v transakcii), preto môžu byť SK dimenzií martov po reloade iné (fakty sa načítavajú v tej istej transakcii). Inkrementálne by sa vkladali iba nové riadky: snapshoty s `source_row_id` väčším ako posledný načítaný (watermark), predaje iných tímov cez `ON CONFLICT (team_key, event_id) DO NOTHING`. Fakt La Scaly by sa pri tom napájal na verziu `Dim_Performance` platnú v čase zberu (`scraped_at` medzi `valid_from` a `valid_to`), čo robí už súčasné ETL.

---

## 6. Prechod z informačného balíčka na STAR schému (Logická architektúra)

Tu sa zavádzajú SK, BK, degenerované dimenzie a technické polia. Dimenzie z bus matice sa mapujú na tabuľky, miery na stĺpce faktových tabuliek. Fyzické DDL a ER diagramy sú v kapitole 7.

### 6.1 Dimenzie

| Tabuľka | Kľúč | Atribúty | Použitie |
| :--- | :--- | :--- | :--- |
| `dim_date` | `date_key` (YYYYMMDD) | `full_date`, `year`, `quarter`, `month`, `month_name`, `iso_week`, `day`, `day_of_week`, `day_name`, `is_weekend`, `holiday_flag`, `holiday_name` | konformná, roly |
| `dim_time_of_day` | `time_key` (HHMM) | `hour`, `minute`, `day_part` | konformná, roly |
| `dim_location` | `location_key` | `airport_code` (UNIQUE), `airport_name`, `city`, `country_code`, `country` | konformná, roly |
| `dim_lead_time` | `lead_time_key` (= `lead_days`) | `lead_days`, `lead_weeks`, `lead_bucket`, `bucket_order` | konformná |
| `dim_currency` | `currency_key` | `currency_code` (UNIQUE), `currency_name` | konformná |
| `dim_source` | `source_key` | BK `source_code` (kiwi, ryanair), `source_name`, `source_type` | ceny leteniek |
| `dim_performance` | `performance_key` | BK `event_id`, `title`, `category`, `subscription`, `booking_url`, `starts_at`, `time_zone`, `valid_from`, `valid_to`, `is_current` | La Scala |
| `dim_team` | `team_key` (= číslo skupiny) | BK `team_code`, `team_name`, `flights_channel`, `theatre_channel`, `is_own`, `has_data` | predaje iných tímov |
| `dim_airline` | `airline_key` | BK `airline_code`, `airline_name` | predaj leteniek iných tímov |
| `dim_ext_performance` | `performance_key` | BK (`team_key`, `performance_bk`), `title`, `venue`, `starts_at` | predaj vstupeniek iných tímov |

### 6.2 Faktové tabuľky

| Tabuľka | Cudzie kľúče (roly) | Degenerované dimenzie / lineage | Miery |
| :--- | :--- | :--- | :--- |
| `fact_flight_snapshot` | `departure_date_key`, `departure_time_key`, `scrape_date_key`, `scrape_time_key`, `origin_location_key`, `destination_location_key`, `source_key`, `currency_key`, `lead_time_key` | `source_row_id`, `scraped_at` | `price`, `eur_rate`, `price_eur`, `simulated_sold_tickets`, `simulated_revenue_eur`, `simulation_capacity` |
| `fact_lascala_snapshot` | `performance_key`, `perf_date_key`, `perf_time_key`, `scrape_date_key`, `scrape_time_key`, `venue_location_key`, `currency_key`, `lead_time_key` | `source_row_id`, `scraped_at` | `min_price`, `max_price`, `available_seats`, `seats_by_zone`, `zones_open`, `is_sold_out`, `simulated_sold_tickets`, `simulated_sold_price`, `simulated_revenue_eur`, `simulation_capacity` |
| `fact_external_flight_sale` | `team_key`, `sale_date_key`, `sale_time_key`, `departure_date_key`, `departure_time_key`, `origin_location_key`, `destination_location_key`, `airline_key`, `currency_key`, `lead_time_key` | `event_id`, `booking_ref`, `sales_channel`, `fare_type`, `sold_at` | `pax`, `price_per_pax`, `total_price`, `eur_rate`, `price_per_pax_eur`, `total_price_eur` |
| `fact_external_theatre_sale` | `team_key`, `sale_date_key`, `sale_time_key`, `perf_date_key`, `performance_key`, `currency_key`, `lead_time_key` | `event_id`, `order_ref`, `section`, `sold_at` | `tickets`, `price_per_ticket`, `total_price`, `eur_rate`, `total_price_eur` |

> `dim_date`, `dim_time_of_day` a `dim_location` sa používajú v rolách (odlet / predstavenie / predaj, zber, odkiaľ / kam), pričom ide vždy o jednu fyzickú tabuľku s aliasmi pri dotazovaní.

### 6.3 Surogátne kľúče (Surrogate Keys)
- Dimenzie s premenlivým obsahom (`dim_location`, `dim_currency`, `dim_source`, `dim_performance`, `dim_airline`, `dim_ext_performance`) majú **umelý číselný SK** (`SERIAL` / `SMALLSERIAL`).
- Generované dimenzie majú **inteligentný kľúč** odvodený z hodnoty: `date_key` = YYYYMMDD, `time_key` = HHMM, `lead_time_key` = počet dní; `dim_team` používa číslo skupiny. Kľúč sa dá vypočítať priamo v ETL bez lookupu a je stabilný medzi reloadmi.
- **Výhody umelých SK:**
  1. Nezávislosť od kľúčov zdrojov (chráni pred zmenou formátov ID v Kiwi, Ryanair, La Scale či u iných tímov).
  2. Umožňujú SCD Typ 2 (viac riadkov pre ten istý `event_id` v čase).
  3. Menšie indexy a rýchlejšie JOIN operácie (porovnanie celých čísel namiesto reťazcov).

### 6.4 Mapovanie na zdrojové entity
| Faktová tabuľka | Zdroj | Poznámka |
| :--- | :--- | :--- |
| `fact_flight_snapshot` | `flight_prices` (`FlightPrice`) → `staging.flight_prices` | 1 riadok zdroja = 1 riadok faktu; kurzy z `staging.ecb_rate` |
| `fact_lascala_snapshot` | `lascala` (`LaScala`) → `staging.lascala`, `staging.lascala_snapshot_ext` | unikátnosť `(event_id, scraped_at)` zodpovedá zrnu; voľné miesta podľa zón z XML v `raw_source` |
| `fact_external_flight_sale` | JSONL skupín 1 a 6 → `staging.team1_flight_sale`, `staging.team6_flight_sale` | 1 `event_id` = 1 riadok, unikátnosť `(team_key, event_id)` |
| `fact_external_theatre_sale` | JSONL skupín 1 a 6 → `staging.team1_theatre_sale`, `staging.team6_theatre_event` (iba predaje) | 1 `event_id` = 1 riadok, unikátnosť `(team_key, event_id)` |

`venue_location_key` vo `fact_lascala_snapshot` nemá zdrojový stĺpec; je to konštanta (`MIL`) nastavená v ETL.

Stĺpce `simulation_method` a `simulation_seed` sa do dátového skladu nenačítavajú (zostávajú v staging vrstve). Z `raw_source` entity `LaScala` sa do skladu dostáva iba abonentný cyklus (`subsDescr` → `subscription`) a agregát voľných miest podľa zón; samotný `raw_source` ostáva v staging vrstve.
