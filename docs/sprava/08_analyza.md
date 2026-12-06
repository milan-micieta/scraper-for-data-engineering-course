# 8. Analýza: drill-down / roll-up a storytelling

Dotazy sú pohľady v [`dwh/flights/10_analyza.sql`](../../dwh/flights/10_analyza.sql) a zjednotené medzitímové
pohľady `v_all_flights_daily` / `v_all_qa..v_all_qe` v [`dwh/external/10_analyza.sql`](../../dwh/external/10_analyza.sql),
výsledky sú exportované do `data/*.csv` ([`tools/export_analyza.sh`](tools/export_analyza.sh)) a grafy generuje
[`tools/grafy.py`](tools/grafy.py) do `img/`. Čísla v 8.1 – 8.7 spájajú náš zber leteniek 6. 10. – 11. 11. 2026
(351 913 snapshotov, EUR) s predajmi leteniek ostatných tímov (skupina 6 Londýn EUR, skupina 2 Mníchov EUR,
skupina 1 Londýn bez meny `XXX` oddelene). Časť 8.8 analyzuje mart La Scala
([`dwh/lascala/10_analyza.sql`](../../dwh/lascala/10_analyza.sql), zber 13. 10. – 3. 11. 2026) a cez konformnú
`dim_date` ho spája s letenkami. Časť 8.9 dopĺňa detailnú analýzu cudzích tímov vrátane divadla a balíkov skupiny 2.

## 8.1 Príbeh, postup a základný pohľad `v_daily`

> **7. 12. 2026 otvára milánska La Scala sezónu (Prima della Scala, sviatok Sant'Ambrogio).
> Kedy, odkiaľ a u koho kúpiť letenku do Milána z Viedne, Bratislavy alebo Budapešti?**

Postup a operácie OLAP (hierarchie dimenzií sú v 7.1):

| Krok | Pohľad (T9 / všetky tímy) | Operácia | Pohyb v hierarchii |
|---|---|---|---|
| A (8.2) | `v_qa_mesiac` / `v_all_qa_mesiac` | roll-up | tím → `dim_date`: deň → mesiac → rok → spolu |
| B (8.3) | `v_qb_december_den` / `v_all_qb_december_den` | slice (december 2026, 1. – 14. 12.) + drill-down | `dim_date`: mesiac → deň naprieč tímami (T9, sk. 6, sk. 2, sk. 1) |
| C (8.4) | `v_qc_den_mesto_zdroj` / `v_all_qc_den_mesto_zdroj` | slice (2 dni) + drill-down, ROLLUP medzisúčty | deň → spoločné `dim_location` (BTS, BUD, VIE) → tím / zdroj |
| D (8.5) | `v_qd_kedy_kupit` / `v_all_qd_kedy_kupit` | slice (2 dni) + pivot na inú dimenziu | `dim_lead_time` na úrovni týždne naprieč tímami |
| E (8.6) | `v_qe_predstih_den_tyzdna` / `v_all_qe_predstih_den_tyzdna` | roll-up cez všetky odlety, CUBE | `dim_lead_time`: kôš × `dim_date`: deň v týždni (po tímoch a menách) |
| 8.8 C, 8.9 | `v_ls_qc_*`, `v_ext_q*` | drill-across | La Scala, divadlá cudzích tímov a balíky skupiny 2 |

### Základný pohľad `v_daily` a váženie

Všetky dotazy A – E (aj drill-across v 8.8 a 8.9) nečítajú fakt `fact_flight_snapshot` priamo, ale pohľad:

```sql
CREATE OR REPLACE VIEW v_daily AS
SELECT f.scrape_date_key, f.departure_date_key, f.origin_location_key, f.source_key,
       min(f.lead_time_key)  AS lead_time_key,   -- v rámci dňa zberu konštantné
       avg(f.price_eur)      AS price_eur,
       min(f.price_eur)      AS min_price_eur
FROM fact_flight_snapshot f
GROUP BY 1, 2, 3, 4;
```

**Prečo.** Frekvencia zberu nebola rovnomerná (kapitola 1.3): do 13. 10. 15:00 UTC išli behy za sebou ~4× za
hodinu, potom 1× za hodinu. Dni zberu 6. – 12. 10. (7 z 37 dní) preto tvoria 139 018 z 351 913 snapshotov (40 %).
Priamy `avg` cez fakt by dal týmto dňom ~3× väčšiu váhu, a tie zodpovedajú iným predstihom aj iným dňom odletu.
`v_daily` najprv spriemeruje cenu za kombináciu **deň zberu × deň odletu × miesto odletu × zdroj**
(10 196 riadkov) a až nad ním sa agreguje. Každý deň zberu má tak pre danú ponuku váhu 1 bez ohľadu na počet
behov. Celkový priemer sa tým zmení z 51,48 EUR (priamo z faktu) na 51,96 EUR.

- `lead_time_key` = deň odletu − deň zberu, v rámci skupiny je konštantný, `min` iba vyberá jedinú hodnotu.
- Ceny sú neaditívne: nesčítavajú sa, iba priemerujú (priemer denných priemerov) a hľadá sa minimum.
  Minimum je distributívne (`min` z denných `min`), váženie ho neovplyvní.
- Priemer nad `v_daily` je stále vážený počtom riadkov, teda počtom (deň zberu × miesto × zdroj) v skupine
  výsledku. Preto sa decembrový priemer v 8.2 (51,27) líši od priemeru denných priemerov v 8.9 B (51,62).

## 8.2 A – Roll-up: deň → mesiac → rok (`dim_date`)

```sql
CREATE OR REPLACE VIEW v_qa_mesiac AS
SELECT d.year, d.month,
       CASE WHEN GROUPING(d.year) = 1 THEN 'SPOLU'
            WHEN GROUPING(d.month) = 1 THEN 'spolu rok ' || d.year
            ELSE max(d.month_name) END AS uroven,
       round(avg(v.price_eur), 2) AS avg_price_eur,
       count(*)                   AS dni_pozorovani
FROM v_daily v
JOIN dim_date d ON d.date_key = v.departure_date_key
GROUP BY ROLLUP (d.year, d.month)
ORDER BY d.year NULLS LAST, d.month NULLS LAST;
```

`ROLLUP (year, month)` vytvorí grouping sets `(year, month)`, `(year)` a `()`: mesiace, medzisúčet za rok
a celkový súčet. `GROUPING()` odlíši riadok medzisúčtu od skutočnej hodnoty NULL.

![A](img/a_mesiac.png)

*Graf A: zjednotený pohľad `v_all_qa_mesiac` (`data/v_all_qa_mesiac.csv`) pre EUR tímy. Os x = mesiac odletu,
os y = priemer ceny v EUR: Tím 9 (ponuky Miláno), Skupina 6 (predaje Londýn) a Skupina 2 (predaje Mníchov).*

| Mesiac odletu | Tím 9 Miláno (EUR) | Sk. 6 Londýn (EUR) | Sk. 2 Mníchov (EUR) | Sk. 1 Londýn (bez meny `XXX`) |
|---|---:|---:|---:|---:|
| október 2026 | 75,78 | 172,19 | — | — |
| november 2026 | 41,93 | 103,47 | 333,24 | 75,74 |
| december 2026 | 51,27 | 94,00 | 254,49 | 49,11 |
| január 2027 | 105,07 | 103,80 | 109,31 | 32,92 |
| **SPOLU tím** | **51,96** (10 196 riadkov `v_daily`) | **106,97** (95 499 predajov) | **291,25** (8 410 predajov) | **43,27** (31 948 predajov) |

Stĺpec `dni_pozorovani` nie je počet dní, ale počet riadkov `v_daily`, teda kombinácií
(deň zberu × deň odletu × miesto odletu × zdroj) s odletom v danom mesiaci. Október je drahší, lebo ide o odlety
s krátkym predstihom (zber začal 6. 10.). Január má málo riadkov (Ryanair ponúka iba ~60 dní dopredu), jeho
priemer je menej spoľahlivý. December je drahší ako november, preto ideme hlbšie.

## 8.3 B – Slice + drill-down: december → deň odletu

```sql
CREATE OR REPLACE VIEW v_qb_december_den AS
SELECT d.full_date, d.day_name, d.is_weekend, d.holiday_flag,
       round(avg(v.price_eur), 2)     AS avg_price_eur,
       round(min(v.min_price_eur), 2) AS min_price_eur
FROM v_daily v
JOIN dim_date d ON d.date_key = v.departure_date_key
WHERE d.year = 2026 AND d.month = 12 AND d.day <= 14
GROUP BY d.full_date, d.day_name, d.is_weekend, d.holiday_flag
ORDER BY d.full_date;
```

`WHERE` vyberá rez (slice) december 2026, `GROUP BY full_date` je o úroveň nižšie v hierarchii `dim_date`
(mesiac → deň). `is_weekend` a `holiday_flag` sú funkčne závislé od dňa, granularitu nemenia.

![B](img/b_december.png)

*Graf B: zjednotený pohľad `v_all_qb_december_den` (1. – 14. 12. 2026). Stĺpce = Tím 9 Miláno (7. 12. oranžovo),
čiary = Skupina 6 Londýn a Skupina 2 Mníchov (všetko v EUR).*

| Deň | Tím 9 Miláno (EUR) | Tím 9 min | Sk. 6 Londýn (EUR) | Sk. 2 Mníchov (EUR) | Sk. 1 (`XXX`) | Poznámka |
|---|---:|---:|---:|---:|---:|---|
| 5. 12. (So) | 22,29 | 15,95 | 100,73 | 244,70 | 44,37 | najlacnejší deň Miláno |
| 6. 12. (Ne) | 34,56 | 16,77 | 148,72 | 242,79 | 55,76 | nedeľná špička Londýn |
| **7. 12. (Po)** | **82,02** | 29,00 | 96,40 | 304,19 | 38,99 | Prima della Scala |
| **8. 12. (Ut)** | **260,53** | 127,00 | 89,88 | 304,31 | 46,90 | Immacolata (IT sviatok) |
| 9. 12. (St) | 126,47 | 86,00 | 74,03 | 257,08 | 44,79 | návrat po predĺženom víkende |

Odlet do Milána v deň premiéry stojí **3,7×** viac ako o dva dni skôr a 8. 12. vrcholí na **260,53 EUR** (talianske
predĺžené voľno *Immacolata*). Porovnanie s ostatnými tímami potvrdzuje, že ide o **lokálny taliansky efekt**:
Skupina 6 (Londýn) 8. 12. dokonca klesá na 89,88 EUR (pod svoj decembrový priemer).

## 8.4 C – Slice + drill-down: deň → letisko odletu → predajca

```sql
CREATE OR REPLACE VIEW v_qc_den_mesto_zdroj AS
SELECT d.full_date, o.airport_code, s.source_name,
       round(avg(v.price_eur), 2)     AS avg_price_eur,
       round(min(v.min_price_eur), 2) AS min_price_eur
FROM v_daily v
JOIN dim_date d     ON d.date_key = v.departure_date_key
JOIN dim_location o ON o.location_key = v.origin_location_key
JOIN dim_source s   ON s.source_key = v.source_key
WHERE d.full_date IN ('2026-12-05', '2026-12-07')
GROUP BY d.full_date, ROLLUP (o.airport_code, s.source_name)
ORDER BY d.full_date, o.airport_code NULLS FIRST, s.source_name NULLS FIRST;
```

Rez na dva dni z B (5. 12. najlacnejší, 7. 12. premiéra) a drill-down pridaním dimenzií miesto odletu
(`dim_location`, úroveň letisko) a predajca (`dim_source`). Zmiešaný `GROUP BY full_date, ROLLUP (a, s)`
dáva grouping sets `(deň, letisko, predajca)`, `(deň, letisko)` a `(deň)`: deň zostáva vždy, medzisúčty
sú za letisko a za deň.

![C](img/c_den_mesto_zdroj.png)

*Graf C: zjednotený pohľad `v_all_qc_den_mesto_zdroj` na spoločných letiskách (`BTS`, `BUD`, `VIE`). Os x = letisko ×
tím/zdroj (Tím 9 Miláno, Skupina 6 Londýn, Skupina 2 Mníchov), os y = priemer EUR, modrá = 5. 12., oranžová = 7. 12.*

| Odlet | Letisko | Tím / Zdroj (cieľ) | Priemer EUR | Minimum EUR |
|---|---|---|---:|---:|
| 5. 12. | BUD | Tím 9 · Ryanair (Miláno) | **18,20** | 15,95 |
| 5. 12. | BTS | Tím 9 · Kiwi.com (Miláno) | 20,67 | 18,00 |
| 5. 12. | BTS | Skupina 6 (Londýn) | 43,33 | 19,99 |
| 5. 12. | VIE | Tím 9 · Ryanair (Miláno) | 23,98 | 19,99 |
| 5. 12. | VIE | Skupina 6 (Londýn) / Skupina 2 (Mníchov) | 156,70 / 253,91 | 55,14 / 200,17 |
| 7. 12. | **BTS** | **Tím 9 · Kiwi.com (Miláno)** | **54,45** | **29,00** |
| 7. 12. | BTS | Skupina 6 (Londýn) | 69,75 | 19,99 |
| 7. 12. | BUD | Tím 9 · Kiwi.com / Ryanair (Miláno) | 66,28 / 120,70 | 52,00 / 76,44 |
| 7. 12. | BUD | Skupina 6 (Londýn) / Skupina 2 (Mníchov) | 117,14 / 343,44 | 40,99 / 222,52 |
| 7. 12. | VIE | Tím 9 · Ryanair / Kiwi.com (Miláno) | 82,63 / 89,33 | 60,99 / 64,00 |
| 7. 12. | VIE | Skupina 6 (Londýn) / Skupina 2 (Mníchov) | 133,54 / 275,58 | 60,09 / 207,19 |

Poradie sa v deň premiéry otočí. Ryanair z Budapešti je 5. 12. najlacnejší, ale 7. 12. najdrahší
(dynamická cena reaguje na dopyt). Najlepšia voľba na 7. 12. je **Bratislava cez Kiwi.com**. Bez
prepočtu HUF → EUR (kapitoly 1.5 a 7.2) by tento záver nebol možný.

## 8.5 D – Slice + pivot na `dim_lead_time`: koľko týždňov vopred kúpiť

```sql
CREATE OR REPLACE VIEW v_qd_kedy_kupit AS
SELECT d.full_date, l.lead_weeks, min(l.lead_days) AS od_dni, max(l.lead_days) AS do_dni,
       round(avg(v.price_eur), 2)     AS avg_price_eur,
       round(min(v.min_price_eur), 2) AS min_price_eur
FROM v_daily v
JOIN dim_date d      ON d.date_key = v.departure_date_key
JOIN dim_lead_time l ON l.lead_time_key = v.lead_time_key
WHERE d.full_date IN ('2026-12-05', '2026-12-07')
GROUP BY d.full_date, l.lead_weeks
ORDER BY d.full_date, l.lead_weeks DESC;
```

Nie je to ďalší drill-down cesty z C: letisko a predajca sa tu opäť zlúčia. Ostáva rez na dva dni odletu,
ale os analýzy sa otočí (pivot) z „odkiaľ a u koho“ na „kedy kúpiť“: zoskupuje sa podľa inej dimenzie,
`dim_lead_time`, na strednej úrovni jej hierarchie kôš → **týždne** → dni.

![D](img/d_kedy_kupit.png)

*Graf D: pohľad `v_all_qg_cena_predstavenia_predstih` (`data/v_all_qg_cena_predstavenia_predstih.csv`). Os x = predstih
nákupu pred odletom (`>60 d` → `<7 d`), os y = priemerná cena letenky v EUR; plná čiara = odlet v deň divadelného
predstavenia, čiarkovaná = odlet v deň bez predstavenia (Tím 9 Miláno, Skupina 6 Londýn, Skupina 2 Mníchov).*

Keďže počty predajov cudzích tímov sú **generované**, neporovnávame ich objemy, ale **súvislosť medzi cenou
letenky pred odletom a reálnymi termínmi predstavení** (La Scala, London Coliseum, Bayerische Staatsoper):

| Tím (cieľ, mena) | Spolu s predstavením | Spolu bez predstavenia | Rozdiel | 14–30 d (s / bez) | 7–14 d (s / bez) | <7 d (s / bez) |
|---|---:|---:|---:|---:|---:|---:|
| **Tím 9** (Miláno, EUR) | **52,25** (49 d) | 51,65 (47 d) | +0,60 | 44,21 / 42,52 | **61,78** / 49,21 | **80,17** / 76,60 |
| **Skupina 6** (Londýn, EUR) | 97,74 (54 d) | 118,38 (52 d) | −20,64 | 86,49 / 101,56 | 106,49 / 136,00 | 140,39 / 161,60 |
| **Skupina 2** (Mníchov, EUR) | 287,21 (67 d) | 307,90 (19 d) | −20,70 | 234,77 / 242,85 | 299,30 / 307,30 | 381,48 / 371,37 |
| **Skupina 1** (Londýn, `XXX`) | 37,92 (42 d) | 48,57 (50 d) | −10,65 | 33,91 / 58,86 | 36,92 / 35,74 | 55,40 / 81,95 |

**Zistenie:** Bežné divadelné predstavenie samo o sebe ceny leteniek nezvyšuje – v Londýne (Sk. 6 aj Sk. 1) a Mníchove
sú dni bez predstavenia dokonca drahšie (pripadajú na sviatočné termíny mimo repertoáru). V Miláne je celkový rozdiel
iba +0,60 EUR, ale v posledných dvoch týždňoch pred odletom (7–14 d) sú dni s La Scalou drahšie o **+12,56 EUR** a
rozpad podľa typu ukazuje vplyv až pri veľkých podujatiach: bežné predstavenie 48,52 EUR, **Opera 57,52 EUR**,
**Prima 7. 12. 82,02 EUR** a sviatok **8. 12. 260,53 EUR**. Hlavným ťahúňom ceny naprieč všetkými štyrmi tímami je
**predstih pred odletom** – posledný týždeň (`<7 d`) je o **+62 % až +112 %** drahší než optimálny predstih. Pri
samotnom odlete 7. 12. do Milána sa cena 8 až 3 týždne vopred držala na 75–85 EUR (zber skončil 26 dní pred odletom).

## 8.6 E – Roll-up na všeobecné pravidlo: predstih × deň v týždni (CUBE)

```sql
CREATE OR REPLACE VIEW v_qe_predstih_den_tyzdna AS
SELECT l.bucket_order, l.lead_bucket, d.day_of_week, d.day_name,
       round(avg(v.price_eur), 2) AS avg_price_eur
FROM v_daily v
JOIN dim_lead_time l ON l.lead_time_key = v.lead_time_key
JOIN dim_date d      ON d.date_key = v.departure_date_key
GROUP BY CUBE ((l.bucket_order, l.lead_bucket), (d.day_of_week, d.day_name))
ORDER BY l.bucket_order NULLS LAST, d.day_of_week NULLS LAST;
```

Roll-up: rez z D sa zruší (všetky odlety 10/2026 – 1/2027), `dim_lead_time` ide o úroveň vyššie na kôš a
`dim_date` sa agreguje na atribút deň v týždni. Vnútorné zátvorky robia z dvojice stĺpcov (kľúč, názov) jeden
prvok, takže CUBE nad 2 prvkami dáva 2² = 4 grouping sets (48 riadkov):

| Grouping set | Riadkov | Použitie |
|---|---|---|
| `(kôš, deň v týždni)` | 5 × 7 = 35 | heatmapa E |
| `(kôš)` | 5 | prvá tabuľka nižšie |
| `(deň v týždni)` | 7 | druhá tabuľka nižšie |
| `()` | 1 | 51,96 EUR = riadok SPOLU v A (kontrola konzistencie) |

![E](img/e_predstih_den.png)

*Graf E: pohľad `v_qe_predstih_den_tyzdna`, iba grouping set `(kôš, deň v týždni)`. Riadky = kôš predstihu,
stĺpce = deň v týždni odletu, farba a číslo = priemer `price_eur` (EUR).*

| Predstih | <7 d | 7–14 d | 14–30 d | 30–60 d | >60 d |
|---|---|---|---|---|---|
| priemer EUR | 78,85 | 58,39 | **43,44** | 49,22 | 62,33 |

| Deň odletu | Po | Ut | St | Št | Pi | So | Ne |
|---|---|---|---|---|---|---|---|
| priemer EUR | 52,01 | 68,12 | 61,26 | 45,17 | 42,06 | **38,71** | 60,20 |

Cez všetky odlety je najvýhodnejšie kúpiť **14–30 dní (2–4 týždne) vopred** a letieť **v sobotu**. Posledný
týždeň je o 82 % drahší ako 14–30 dní vopred. Utorok vychádza drahý, lebo obsahuje 8. 12. (sviatok).
Obmedzenie: koše sa líšia skladbou mesiacov odletu (riadky `v_daily`): <7 d je z 60 % október, 14–30 d zo 79 %
november (najlacnejší mesiac v A), 30–60 d zo 66 % december a >60 d má iba 160 riadkov (december, január).
Pravidlo preto čiastočne odráža sezónu, nie iba predstih; čistý efekt predstihu pre jeden deň odletu ukazuje D.

## 8.7 Záver príbehu

1. Na Primu della Scala (7. 12.) letieť z **Bratislavy cez Kiwi.com** (priemer 54 EUR, minimum 29 EUR).
2. Ak to program dovolí, priletieť už v **sobotu 5. 12.** (z Budapešti Ryanairom za ~18 EUR) a vyhnúť sa
   návratu 8.–9. 12.
3. Kupovať 2–4 týždne vopred. Pri veľkom podujatí sa skorší nákup v našich dátach neoplatil.

**Obmedzenia dát:** 5 týždňov zberu; iba najlacnejšia priama ponuka za zdroj, miesto a deň (kapitola 1.1);
Kiwi uvádza mesto Miláno bez konkrétneho letiska; o predaji letenky nič nevieme, simulované predaje
(kapitola 3.1) sme do príbehu zámerne nezahrnuli.

## 8.8 La Scala: dá sa na Primu kúpiť lístok?

Dotazy sú pohľady v [`dwh/lascala/10_analyza.sql`](../../dwh/lascala/10_analyza.sql) nad martom La Scala
(kapitola 7.3), výsledky v `data/v_ls_q*.csv`. Dáta: 134 882 snapshotov 92 predstavení, zber 13. 10. – 3. 11. 2026.
Voľné miesta sú opravená miera `seats_by_zone` (kapitola 2.5), sú semi-aditívne: sčítavajú sa iba cez predstavenia
v jednom čase (posledné pozorovanie predstavenia), cez čas sa priemerujú za deň a predstavenie (`v_ls_daily`).

### A – Roll-up / drill-down: rok → mesiac predstavenia → kategória

Pohľad `v_ls_qa_mesiac_kategoria` (skrátené). `ROLLUP` dáva grouping sets `(rok, mesiac, kategória)`,
`(rok, mesiac)`, `(rok)`, `()`; drill-down ide z mesiaca (`dim_date`) do kategórie (`dim_performance`).
Voľné miesta sa tu môžu sčítať (`sum`), lebo `v_ls_last` má jeden stav na predstavenie.

```sql
SELECT d.year, d.month, count(*) AS predstaveni,
       count(*) FILTER (WHERE l.is_sold_out) AS vypredanych,
       sum(l.seats_by_zone) AS volnych_miest, max(l.max_price) AS max_max_price
FROM v_ls_last l JOIN dim_date d ON d.date_key = l.perf_date_key
GROUP BY ROLLUP (d.year, d.month, l.category);
```

| Mesiac predstavenia | Predstavení | Vypredaných | Voľných miest | Ø min EUR | Ø max EUR | max EUR |
|---|---|---|---|---|---|---|
| október 2026 | 15 | 2 | 290 | 9,29 | 183,29 | 300 |
| november 2026 | 17 | 3 | 1 574 | 10,82 | 163,76 | 250 |
| **december 2026** | 18 | **7** | 1 969 | 17,11 | **430,89** | **3 500** |
| ↳ Opera | 7 | **5** | 301 | 30,00 | 800,00 | 3 500 |
| ↳ Ballet | 6 | 2 | 827 | 10,00 | 300,00 | 300 |
| január 2027 | 13 | 0 | 5 209 | 11,15 | 251,92 | 350 |
| február – november 2027 | 29 | 1 | 14 989 | | | |
| **SPOLU** | 92 | 13 | 24 031 | 11,71 | 207,54 | 3 500 |

Stav je pri poslednom pozorovaní (október – 3. 11. pri začiatku predstavenia, ostatné 3. 11.). December je
najvypredanejší a najdrahší mesiac; drill-down ukazuje, že to robí opera (*Otello*, otvorenie sezóny). Január
a neskoršie mesiace majú tisíce voľných miest, lebo ich predaj sa práve otvoril.

### B – Slice (kohorta) + pivot na `dim_lead_time` (úroveň dni): posledný týždeň pred predstavením

Pohľad `v_ls_qb_dni_do_zaciatku` nad `v_ls_daily` (denný priemer za predstavenie, rovnaké váženie ako `v_daily`).
Pevná kohorta 11 predstavení (20. 10. – 3. 11.), ktoré sme sledovali každý deň 7 – 0 dní pred začiatkom
(*Faust*, *Giselle*, Verdiho *Requiem* a detské tituly), aby sa skladba predstavení medzi dňami nemenila.
`GROUP BY ROLLUP (category), lead_days` dáva riadky za kategóriu aj za všetky kategórie.

![F](img/f_lascala_dostupnost.png)

*Graf F: pohľad `v_ls_qb_dni_do_zaciatku`. Os x = dni do začiatku (7 → 0); stĺpce = počet predstavení vypredaných
celý deň (`count FILTER`), čiary = priemer voľných miest `seats_by_zone` za všetky kategórie (ROLLUP riadok)
a za operu.*

| Dni do začiatku | 7 | 6 | 5 | 4 | 3 | 2 | 1 | 0 |
|---|---|---|---|---|---|---|---|---|
| Ø voľných miest (všetky) | 2,0 | 1,5 | 3,3 | 3,8 | 5,5 | 4,8 | 5,8 | **8,2** |
| celý deň vypredaných (z 11) | **7** | **7** | 3 | 4 | 2 | 0 | 0 | 0 |
| Ø voľných miest (Opera, 5) | 4,3 | 1,5 | 1,0 | 2,0 | 7,8 | 6,2 | 9,2 | **14,6** |

Týždeň pred predstavením je väčšina vypredaná, ale **v posledných dňoch sa miesta vracajú** (vrátené
a uvoľnené lístky): posledné 2 dni nie je vypredané ani jedno predstavenie. Je to opačný vzor ako pri letenkách,
kde posledný týždeň je najdrahší (8.6). Ceny sa pritom nemenia (min 10 EUR, kapitola 2.5). Obmedzenie: iba 11
predstavení a voľných miest je jednotky až desiatky.

### C – Drill-across cez konformnú `dim_date`: letenky a predstavenia v ten istý deň

Pohľad `v_ls_qc_drill_across` (skrátené). Každý mart sa najprv agreguje samostatne na spoločnú úroveň
(deň `dim_date`) a až výsledky sa spoja cez konformný kľúč; priame spojenie faktov by násobilo riadky.

```sql
WITH flights AS (SELECT departure_date_key AS date_key, avg(price_eur) AS let_avg_eur
                 FROM v_daily GROUP BY 1),                         -- mart leteniek
     scala   AS (SELECT perf_date_key AS date_key, string_agg(DISTINCT title, '; ') AS tituly,
                        sum(seats_by_zone) AS volnych_miest
                 FROM v_ls_last GROUP BY 1)                        -- mart La Scala
SELECT d.full_date, f.let_avg_eur, s.tituly, s.volnych_miest
FROM dim_date d
LEFT JOIN flights f ON f.date_key = d.date_key
LEFT JOIN scala   s ON s.date_key = d.date_key
WHERE d.full_date BETWEEN '2026-12-01' AND '2026-12-14';
```

| Deň | Letenka Ø / min EUR | Predstavenie | Lístok min – max EUR | Voľných miest |
|---|---|---|---|---|
| 5. 12. (So) | **22,29** / 15,95 | — | | |
| 6. 12. (Ne) | 34,56 / 16,77 | *L'elisir d'amore for children* (2×) | 1 – 48 | 590 |
| **7. 12. (Po)** | 82,02 / 29,00 | ***Otello – Opening Night*** | **150 – 3 500** | **0** |
| 8. 12. (Ut) | 260,53 / 127,00 | — | | |
| 10. 12. (Št) | 42,63 / 26,00 | *Otello* | 10 – 350 | 0 |
| 13. 12. (Ne) | 62,03 / 30,00 | *Otello*, komorný koncert | 10 – 350 | 22 (Otello 0) |

Spojenie dvoch martov cez zdieľanú dimenziu dátumu dopĺňa príbeh: Prima della Scala bola počas zberu
vypredaná v 81 % snapshotov (inak najviac 8 voľných miest) a pri poslednom pozorovaní 3. 11. mala 0 miest.
Reprízy *Otella* 10. a 13. 12. boli vypredané v 82 % a 88 % snapshotov. Bežne voľné miesta má *Otello* až
od 16. 12. (Ø 20 – 675 miest podľa termínu).

### D – Simulovaný predaj nie je miera dopytu

| | Simulovaný predaj | Pokles miest podľa zón | z toho bez skokov > 300 | Skokov > 300 |
|---|---|---|---|---|
| Ballet | 18 137 | 16 008 | 11 472 | 9 |
| Opera | 8 600 | 7 344 | 5 917 | 4 |
| Concerts for Children | 14 456 | 7 232 | 1 885 | 5 |
| **Spolu** | **56 156** | 40 773 | **26 438** | 24 |

Simulátor (kapitola 3.2) počíta zo zdrojového `available_seats`, ktorý každé miesto započíta za každú tarifu,
a stiahnutie zóny považuje za predaj. Po odstránení oboch efektov ostane 26 438 miest, teda **47 %** simulovaného
predaja. Najviac je skreslená kategória *Concerts for Children* (simulácia 14 456, reálny pokles bez skokov 1 885).
Preto príbeh La Scaly stavia na voľných miestach a cenách, nie na simulovanom predaji (4,21 mil. EUR „tržby“).

### Záver La Scala

1. Na Primu della Scala (7. 12.) sa online lístok kúpiť prakticky nedá (150 – 3 500 EUR, vypredané).
   *Otello* s bežne voľnými miestami je až od 16. 12.
2. Ak chce divák na predstavenie počas predĺženého víkendu, ponúka sa *L'elisir d'amore* 6. 12. (od 1 EUR,
   590 miest), čo sa hodí k najlacnejšiemu priletu 5. 12. (8.4).
3. Pri vypredaných predstaveniach sa oplatí sledovať posledné 2 – 3 dni: miesta sa vracajú.

## 8.9 Predaje iných tímov: je december drahý aj do Londýna a Mníchova?

Dotazy sú pohľady v [`dwh/external/10_analyza.sql`](../../dwh/external/10_analyza.sql) nad martom predajov iných
tímov (kapitola 7.4), výsledky v `data/v_ext_q*.csv`. Dáta: skupina 6 = 95 499 predajov leteniek (176 425 leteniek,
EUR, predaj 10. 10. – 3. 12.) a 16 994 predajov vstupeniek (GBP), skupina 1 = 31 948 leteniek a 544 vstupeniek
(predaj 27. 11. – 5. 12., **bez meny**), skupina 2 = 8 410 balíkov letenka + vstupenka (EUR, predaj 6. 11. – 6. 12.).
Lety skupín 1 a 6 smerujú do Londýna, skupiny 2 do Mníchova, naše do Milána. Ceny sa priemerujú iba v rámci jednej
meny; ceny skupiny 1 nie sú v EUR a s ostatnými sa porovnávajú iba relatívne.

### A – Roll-up / drill-down: tím → mesiac odletu → aerolínia

Pohľad `v_ext_qa_tim_mesiac_aerolinka` (skrátené). `(d.year, d.month)` je v ROLLUP jeden prvok, takže grouping sets
sú `(tím, mesiac, aerolínia)`, `(tím, mesiac)`, `(tím)`, `()`. Na rozdiel od cien sú počty predajov a leteniek
aditívne (`count`, `sum`); cena sa priemeruje iba ak je v skupine jediná mena.

```sql
SELECT t.team_code, d.year, d.month, a.airline_code,
       count(*) AS predajov, sum(f.pax) AS leteniek,
       CASE WHEN count(DISTINCT c.currency_code) = 1 THEN round(avg(f.price_per_pax), 2) END AS avg_cena
FROM fact_external_flight_sale f
JOIN dim_team t ON t.team_key = f.team_key      JOIN dim_date d ON d.date_key = f.departure_date_key
JOIN dim_airline a ON a.airline_key = f.airline_key JOIN dim_currency c ON c.currency_key = f.currency_key
GROUP BY ROLLUP (t.team_code, (d.year, d.month), a.airline_code);
```

| Tím | Mesiac odletu | Predajov | Leteniek | Ø cena / letenka | Ø predstih (dni) |
|---|---|---|---|---|---|
| skupina 6 (EUR) | október 2026 | 10 122 | 18 615 | 172,19 | 7,4 |
| | november 2026 | 34 521 | 63 550 | 103,47 | 18,1 |
| | **december 2026** | **38 560** | **71 687** | **94,00** | 34,9 |
| | január 2027 | 12 296 | 22 573 | 103,80 | 62,1 |
| | **spolu** | 95 499 | 176 425 | 106,97 | 29,4 |
| skupina 1 (bez meny) | november 2026 | 612 | 612 | 75,74 | 1,2 |
| | **december 2026** | **19 010** | 19 010 | 49,11 | 14,9 |
| | január – marec 2027 | 12 326 | 12 326 | 27,17 – 41,82 | 44 – 99 |
| | **spolu** | 31 948 | 31 948 | 43,27 | 30,1 |
| skupina 2 (EUR) | november 2026 | 4 324 | 4 324 | 333,24 | 7,1 |
| | **december 2026** | **3 870** | 3 870 | 254,49 | 19,1 |
| | január 2027 | 216 | 216 | 109,31 | 38,1 |
| | **spolu** | 8 410 | 8 410 | 291,25 | 13,5 |

December je u oboch tímov mesiac s najväčším počtom predaných leteniek (40 % u skupiny 6, 60 % u skupiny 1).
Drill-down na aerolínie (december, skupina 6) ukazuje dve cenové hladiny: nízkonákladové Ryanair 57,25,
Wizz Air 61,41, easyJet 88,00 EUR a tradičné British Airways 200,02 a Austrian 186,56 EUR. Vysoký priemer
októbra spôsobuje krátky predstih (Ø 7 dní), nie sezóna.

Pri skupine 2 klesá priemer z novembra (333 EUR) na január (109 EUR), ale **nie je to sezóna**: história má iba
30 dní predaja (6. 11. – 6. 12.), preto novembrové odlety boli kúpené v priemere 7 dní vopred, decembrové 19 a
januárové 38 dní vopred. Mesiac odletu je tu zamenený s predstihom (pozri D). Drill-down na december ukazuje
tradičných dopravcov do Mníchova: Lufthansa 2 712 predajov (Ø 288,84 EUR), Austrian 368 (265,96), Eurowings 291
(203,83), Condor 181 (155,17); nízkonákladové Vueling (51,45) a Pegasus (58,62) majú spolu iba 144 predajov.

### B – Drill-across cez konformnú `dim_date`: naše ceny do Milána vs. predaje do Londýna v decembri

Pohľad `v_ext_qb_drill_across_december` (skrátené). Rovnaký vzor ako 8.8 C: každý mart sa agreguje zvlášť na
deň odletu, potom sa spoja cez `dim_date` (rola deň odletu v oboch faktoch).

```sql
WITH nase AS (SELECT departure_date_key AS date_key, avg(price_eur) AS nase_avg_eur
              FROM v_daily GROUP BY 1),
     ext  AS (SELECT departure_date_key AS date_key,
                     avg(price_per_pax_eur) FILTER (WHERE team_key = 6) AS g6_avg_eur
              FROM fact_external_flight_sale GROUP BY 1)
SELECT d.full_date, n.nase_avg_eur, e.g6_avg_eur
FROM dim_date d
LEFT JOIN nase n ON n.date_key = d.date_key
LEFT JOIN ext  e ON e.date_key = d.date_key
WHERE d.year = 2026 AND d.month = 12;
```

| Deň odletu | Naša Ø / min EUR (Milano) | Sk. 6 predajov | Sk. 6 Ø EUR | Sk. 1 predajov | Sk. 1 Ø (bez meny) | Sk. 2 predajov | Sk. 2 Ø EUR (Mníchov) |
|---|---|---|---|---|---|---|---|
| 5. 12. (So) | 22,29 / 15,95 | 1 408 | 100,73 | 889 | 44,37 | 134 | 244,70 |
| **7. 12. (Po)** | 82,02 / 29,00 | 1 721 | 96,40 | 884 | 38,99 | 268 | 304,19 |
| **8. 12. (Ut, sviatok)** | **260,53** / 127,00 | 1 309 | 89,88 | 769 | 46,90 | 168 | 304,31 |
| 9. 12. (St) | 126,47 / 86,00 | 1 138 | 74,03 | 505 | 44,79 | 64 | 257,08 |
| 25. 12. (Pi, sviatok) | 90,51 / 20,00 | **404** | 98,97 | 445 | 86,81 | 83 | 164,95 |
| 29. 12. (Ut) | 27,79 / 16,90 | 765 | 171,58 | 468 | 85,06 | 73 | 171,71 |
| **30. 12. (St)** | 55,94 / 25,62 | 491 | **187,81** | 436 | 85,11 | 49 | 165,67 |
| **december Ø** | **51,62** | 38 560 (spolu) | **98,83** | 19 010 (spolu) | | 3 870 (spolu) | 232,92 |

Riadok „december Ø“ je priemer 31 denných hodnôt tabuľky (každý deň odletu má váhu 1). Preto sa líši od
priemerov v 8.2 (51,27) a v 8.9 A (94,00): tie sú priemerom cez všetky riadky mesiaca, kde dni s viac
pozorovaniami (resp. predajmi) vážia viac. Počet riadkov `v_daily` na deň odletu klesá ku koncu mesiaca
(177 pre 3. – 6. 12., 36 pre 25. 12.), lebo neskoré odlety boli v dosahu ponuky (Ryanair ~60 dní) menej dní
zberu; drahé 8. 12. (136 riadkov, 260,53 EUR) a 25. 12. (36 riadkov, 90,51 EUR) tak v 8.2 vážia menej, preto
51,27 < 51,62. Ani jeden priemer nie je chybný,
odpovedajú na inú otázku (typický deň vs. typická ponuka/predaj).

Spojenie martov cez zdieľanú `dim_date` potvrdzuje, že špička okolo 7. – 9. 12. je **miestny milánsky efekt**
(Sant'Ambrogio, Immacolata, otvorenie La Scaly): na lety do Londýna sa v tie dni nepredáva viac ani draho
(skupina 6 Ø 89,88 EUR 8. 12., pod priemerom decembra). Londýnska špička je **medzi sviatkami a Silvestrom**
(29. – 30. 12.: skupina 6 171 – 188 EUR, skupina 1 85 oproti decembrovému priemeru 49). Korelácia dennej ceny do Milána
s cenami do Londýna je nulová (r = −0,09 so skupinou 6), ceny dvoch cudzích tímov spolu korelujú (r = 0,58).
Ceny skupiny 2 do Mníchova sú najvyššie 7. – 8. 12. (304 EUR) a ku koncu decembra klesajú na ≈ 165 EUR
(r = 0,22 s Milánom, −0,42 so skupinou 6). Zhoda s milánskou špičkou je však **náhodná**: skupina 2 predávala
iba od 6. 11., takže začiatkom decembra sa lietalo s kratším predstihom než koncom mesiaca (A, D). Denné ceny
skupiny 2 preto o sezóne nevypovedajú.

### C – Drill-across cez konformnú `dim_location`: rovnaké letisko odletu

Pohľad `v_ext_qc_spolocne_letiska`: rovnaký vzor ako B, spoločná úroveň je letisko (rola miesto odletu),
`JOIN` (nie `LEFT JOIN`) ponechá iba letiská prítomné v našom marte aj v predajoch skupiny 6 alebo 2.

| Letisko | Naša Ø / min EUR (do Milána, ponuka) | Sk. 6 predajov | Sk. 6 Ø / min EUR (do Londýna, predaj) | Sk. 2 predajov | Sk. 2 Ø / min EUR (do Mníchova, predaj) |
|---|---|---|---|---|---|
| BUD | 51,14 / 14,85 | 20 290 | 112,09 / 14,99 | 458 | 311,85 / 217,08 |
| VIE | 55,04 / 14,99 | 16 542 | 156,04 / 16,99 | 1 005 | 312,60 / 178,48 |
| BTS | 46,36 / 15,00 | 7 192 | 68,73 / 14,99 | – | – |

Minimálne ceny z rovnakých letísk sú prakticky rovnaké (≈ 15 EUR, Ryanair), priemery sa však nedajú porovnať
1 : 1: náš priemer je najlacnejšia ponuka dňa, priemer skupiny 6 je skutočne predaná letenka vrátane British
Airways a Austrian (preto VIE 156 EUR). KSC v našom marte nemá dáta, skupina 6 má z Košíc 4 190 predajov.
Skupina 2 predáva z Viedne a Budapešti iba tradičných dopravcov (Austrian, Lufthansa), preto je jej minimum
178 – 217 EUR, teda 12 – 15× viac ako najlacnejšia ponuka do Milána či Londýna z toho istého letiska.

### D – Porovnanie cez konformnú `dim_lead_time` (úroveň kôš): predstih nákupu

Pohľad `v_ext_qe_predstih`: `GROUP BY team, mena, kôš` (roll-up dní predstihu na kôš, oddelene za tím a menu),
medián `percentile_cont(0.5)`. Koše sú rovnaké ako v našom E (8.6), lebo dimenzia je zdieľaná.

| Predstih | <7 d | 7–14 d | 14–30 d | 30–60 d | >60 d |
|---|---|---|---|---|---|
| Náš priemer EUR (8.6, ponuka) | **78,85** | 58,39 | **43,44** | 49,22 | 62,33 |
| Sk. 6 medián EUR (predaj) | **121,99** | 90,00 | 74,00 | **69,00** | 76,00 |
| Sk. 1 medián (bez meny, predaj) | **58** | 28 | 37 | 26 | **23** |
| Sk. 2 medián EUR (predaj) | **359,53** | 282,98 | **223,28** | 52,00 | – |

Zhoda s naším pravidlom z 8.6 je iba čiastočná. **Zhoduje sa** to, že posledný týždeň je najdrahší
(skupina 6 o 77 % drahšie než 30 – 60 dní vopred, my o 82 % než 14 – 30 dní). **Nezhoduje sa** optimum:
u nás je najlacnejší kôš 14 – 30 dní, pri Londýne 30 – 60 dní (skupina 6) a > 60 dní (skupina 1), kým 14 – 30 dní
je u skupiny 1 dokonca drahšie ako 7 – 14 dní. Porovnanie je navyše nerovnaké: náš priemer je cena najlacnejšej
ponuky, ich medián je cena simulovaného predaja, a koše majú u nás odlišnú skladbu mesiacov odletu (8.6).
Spoľahlivý je teda iba záver „nekupovať posledný týždeň“, nie konkrétne optimálne okno.

Skupina 2 ukazuje, prečo treba pri predstihu robiť drill-down na zdroj. Kôš 30 – 60 dní (52 EUR) tvorí **iba**
Aviasales (348 predajov, nízkonákladoví dopravcovia, napr. Barcelona Ø 53 EUR); Austrian.com predáva najviac 14 dní
vopred, eSky.sk najviac 30. V rámci jedného zdroja pravidlo platí: eSky.sk < 7 d 406,08, 7 – 14 d 318,95,
14 – 30 d 241,27 EUR (−41 %); Austrian.com < 7 d 336,61, 7 – 14 d 285,16 EUR. Bez rozdelenia podľa zdroja by
skok na 52 EUR vyzeral ako efekt predstihu, hoci ide o inú skladbu ponuky (Simpsonov paradox).

### E – Vstupenky (roll-up / drill-down tím → mesiac predstavenia → titul)

Pohľad `v_ext_qd_divadlo` (poradie pohľadov v SQL je D = vstupenky, E = predstih, v texte naopak).

Skupina 6 predala 37 378 vstupeniek do London Coliseum (2,60 mil. GBP, Ø 69,49 GBP), v decembri 17 772, z toho
*Nutcracker* 10 809. Skupina 1 poslala 544 vstupeniek na 90 predstavení (Ø 27,92, bez meny a miesta konania),
v decembri hlavne *The Afronauts* (137). Skupina 2 predala 8 410 miest v Bayerische Staatsoper (297 413 EUR,
Ø 35,36 EUR), z toho 4 118 na decembrové predstavenia (Ø 27,65 EUR); najčastejšie *La Bohème* (1 523),
*La Traviata* (1 329) a *Die Zauberflöte* (1 022). GBP ani neuvedenú menu nevieme prepočítať na EUR
(`staging.ecb_rate` má iba HUF), preto sa vstupenky skupín 1 a 6 s La Scalou porovnávajú iba počtom; ceny skupiny 2
sú v EUR priamo porovnateľné.

### F – Drill-across dvoch faktov skupiny 2: balík letenka + vstupenka

Pohľad `v_ext_qf_balik_skupina2` spája `fact_external_flight_sale` a `fact_external_theatre_sale` cez degenerovanú
dimenziu `bundle-<bundle_id>` (`booking_ref` = `order_ref`) a robí roll-up na mesto odletu (`GROUP BY ROLLUP`,
mestá s aspoň 100 balíkmi; tabuľka je skrátená na 6 z 10 miest). Odpovedá na otázku, koľko z ceny výletu na operu tvorí let.

```sql
SELECT coalesce(l.city, 'SPOLU') AS odkial, count(*) AS balikov,
       avg(f.price_per_pax_eur) AS letenka, avg(t.total_price_eur) AS vstupenka,
       100 * sum(t.total_price_eur) / sum(f.price_per_pax_eur + t.total_price_eur) AS podiel_vstupenky
FROM fact_external_flight_sale f
JOIN fact_external_theatre_sale t ON t.team_key = 2 AND t.order_ref = f.booking_ref
JOIN dim_location l ON l.location_key = f.origin_location_key
WHERE f.team_key = 2
GROUP BY ROLLUP (l.city);
```

| Odkiaľ | Balíkov | Ø letenka EUR | Ø vstupenka EUR | Ø balík EUR | Podiel vstupenky | Ø predstih (dni) |
|---|---|---|---|---|---|---|
| Frankfurt | 1 941 | 308,50 | 33,50 | 342,00 | 9,8 % | 15,0 |
| Hamburg | 1 640 | 295,51 | 33,72 | 329,23 | 10,2 % | 14,1 |
| Viedeň | 1 005 | 312,60 | 38,84 | 351,43 | 11,1 % | 12,5 |
| Budapešť | 458 | 311,85 | 30,07 | 341,93 | 8,8 % | 14,7 |
| Paríž | 432 | 246,40 | 47,99 | 294,39 | 16,3 % | 7,3 |
| Barcelona | 100 | 52,85 | 31,18 | 84,03 | 37,1 % | 32,0 |
| **spolu** | **8 410** | **291,25** | **35,36** | **326,61** | **10,8 %** | 14,4 |

Vstupenka tvorí v priemere iba 10,8 % ceny výletu; o cene rozhoduje let. Výnimkou je Barcelona: 90 zo 100 predajov
má nízkonákladový Vueling s dlhým predstihom (Ø 32 dní), takže vstupenka tvorí 37 %. Pre náš príbeh (Prima della
Scala) to znamená, že pri lete z Viedne za ≈ 55 EUR (C) by vstupenka do opery bola najväčšou položkou, kým
skupina 2 predáva let tradičnými dopravcami takmer za šesťnásobok (312,60 EUR).

**Záver:** dáta všetkých troch tímov sú v sklade (135 857 predajov leteniek, 25 948 predajov vstupeniek) a cez
konformné dimenzie dátumu, lokality a predstihu sa dajú spojiť s našimi martmi. Potvrdzujú, že december je
hlavná sezóna (skupiny 1 a 6), že posledný týždeň pred odletom je najdrahší (všetky tri tímy, pri skupine 2
v rámci zdroja o 41 %) a že decembrová špička cien do Milána je viazaná na Sant'Ambrogio, nie na všeobecný
sviatočný dopyt. Skupina 2 navyše ukazuje, že pri výlete na operu tvorí vstupenka len ≈ 11 % ceny. Obmedzenia:
rôzne destinácie (Miláno, Londýn, Mníchov), simulované predaje iných tímov, iba 30 dní histórie skupiny 2,
chýbajúca mena skupiny 1 a kurz GBP.
