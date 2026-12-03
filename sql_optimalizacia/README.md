# Tutoriál: Heuristická optimalizácia SQL dotazov

**Tím T10** – Mičieta, Michaleková, Mikolaj · PostgreSQL 14+ (testované na 16)

Praktická časť stojí na reálnych dátach z nášho zadania. Na zbehnutie tutoriálu
netreba nič iné ako PostgreSQL a tieto skripty.

**O dátach:** náš scraper každé 2 minúty stiahol ponuky leteniek do Milána z Kiwi a Ryanair
(odlety z Viedne, Budapešti a Bratislavy) a každú ponuku uložil ako nový riadok tabuľky
`flight_prices`. Vzniká tak história ceny každého letu v čase. Scraper bežal niekoľko týždňov
a tabuľka obsahuje 351 913 snapshotov a 1 066 rôznych letov. Scrapy pokrývajú obdobie
6. 10. – 11. 11. 2026.

| Stĺpec | Význam |
|---|---|
| `origin`, `destination` | odkiaľ a kam (`destination` je vždy `milan-italy`) |
| `departure_time` | čas odletu |
| `source` | `kiwi` alebo `ryanair` |
| `price`, `currency` | cena v čase scrapu |
| `scraped_at` | kedy bol snapshot stiahnutý |
| `simulated_sold_tickets` … | simulovaný predaj lístkov; v starších riadkoch je NULL |

Jeden **let** je určený kombináciou `origin + destination + departure_time + source`.
Kiwi a Ryanair používajú rôzne názvy miest: Kiwi píše `Vienna, AT`, Ryanair `Vienna`.

## Obsah priečinka

| Súbor | Čo robí |
|---|---|
| `00_schema.sql` | vytvorí schému `tut` s tabuľkou `flight_prices` a dvoma indexmi, ktoré mala v našom projekte |
| `01_data.sql` | naplní tabuľku reálnymi dátami (351 913 riadkov, ~30 s), posunie sekvenciu a spustí `VACUUM ANALYZE` |
| `02_tutorial.sql` | 9 príkladov „pred → po“ s `EXPLAIN ANALYZE`, dá sa spúšťať opakovane |
| `03_ukazkovy_vystup.txt` | celý výstup tutoriálu ako záloha, keby na cvičení nebežala DB |

```bash
createdb tutorial
psql -d tutorial -f 00_schema.sql -f 01_data.sql
psql -d tutorial            # a potom spúšťať 02_tutorial.sql po blokoch
```

Príklady 6, 7 a 8 v časti `[PRED]` bežia 20 – 45 s. Na cvičení je preto lepšie ukázať
plán z `03_ukazkovy_vystup.txt`, alebo spustiť len `EXPLAIN` bez `ANALYZE`.

## 1. Teória v skratke

Dotaz sa najprv preloží do **stromu relačnej algebry**. Listy stromu sú tabuľky, uzly sú
operácie σ (selekcia), π (projekcia), ⋈ (spojenie) a × (kartézsky súčin). **Heuristická
optimalizácia** tento strom prepisuje podľa pravidiel, ktoré takmer vždy zmenšia
medzivýsledky. Presnú cenu plánu pritom nepočíta:

1. rozdeľ konjunktívnu selekciu `σ(c1 AND c2)` na kaskádu `σc1(σc2(...))`,
2. **posuň selekcie čo najnižšie** k listom stromu,
3. **najreštriktívnejšie** selekcie a spojenia vykonaj ako prvé,
4. nahraď `×` nasledované `σ` operáciou `⋈`,
5. **posuň projekcie čo najnižšie**, aby sa prenášali len potrebné stĺpce,
6. **agregáciu alebo deduplikáciu posuň pod spojenie**, ak je to ekvivalentné.

Potom nastupuje **nákladová (cost-based) optimalizácia**. Z ekvivalentných plánov vyberie
najlacnejší podľa štatistík (`ANALYZE`). PostgreSQL robí oboje a mnohé heuristiky
aplikuje automaticky (príklady 2 a 5). Úlohou vývojára je preto najmä **nebrániť
optimalizátoru** a **dodať mu znalosť dát**, ktorú sám nemá. Napríklad nevie, že
dvojica (let, scraped_at) je unikátna, alebo že cena sa medzi snapshotmi mení.

```
     Príklad 7 – strom pred optimalizáciou          po heuristikách
     π f.*                                          π f.*
      └─ ▷ anti-join (podmienka s OR)                └─ ⋈ (let, scraped_at)
          ├─ σ dep ≥ now (f)        221 192              ├─ f
          └─ newer (index lookup 221 192×)               └─ γ let; max(scraped_at)    645
                                                             └─ σ dep ≥ now (f)
```

### Ako čítať `EXPLAIN ANALYZE`
- **Seq Scan** číta celú tabuľku. **Index / Bitmap / Index Only Scan** ide cez index.
- **Rows Removed by Filter** hovorí, koľko riadkov sa prečítalo zbytočne.
- **loops=N** znamená, že uzol sa vykonal N-krát. Typicky ide o korelovaný poddotaz alebo nested loop.
- **Sort Method: external merge Disk** znamená, že triedenie sa nezmestilo do `work_mem`.
- **Execution Time** je reálny čas. Meraj viackrát, prvé spustenie býva so studenou cache.

## 2. Príklady a namerané výsledky

| # | Pravidlo | Problém → riešenie | Pred | Po |
|---|---|---|---|---|
| 1 | selekcia + sargability | `departure_time::date = …` → rozsah `>= … AND < …` (lety v zadaný deň) | 34 ms | 1,5 ms |
| 2 | × → ⋈, HAVING → WHERE | kartézsky súčin vo `FROM`, filter v `HAVING`; optimalizátor to rieši sám | 38 ms | 32 ms |
| 3 | projekcia | `SELECT *` → len stĺpce z indexu (Index Only Scan) | 15 ms | 7 ms |
| 4 | projekcia | `SELECT *` v `ORDER BY` → 3 stĺpce (Sort na disku 9 MB → 2,7 MB) | 91 ms | 64 ms |
| 5 | pushdown | filter nad `ROW_NUMBER()`: optimalizátor ho posunie sám; nesprávny ručný presun vráti **282 letov namiesto 133** | 52 ms | zlý výsledok |
| 6 | skorá agregácia | M:N join Kiwi × Ryanair (67 mil. riadkov), potom AVG → najprv AVG po dňoch, potom join | 17 830 ms | 78 ms |
| 7 | skorá redukcia | **aktuálna cena každého letu (dotaz z nášho projektu)**: korelovaný `NOT EXISTS` s `OR` → `GROUP BY` letu + join | **42 742 ms** | **88 ms** |
| 8 | poddotaz → anti-join | `NOT IN` → `NOT EXISTS`; navyše `NOT IN` vráti **0 namiesto 459** (NULL v `simulated_sold_tickets`) | 21 686 ms | 145 ms |
| 9 | nerob zbytočnú prácu | `UNION` → `UNION ALL`; `UNION` potichu zredukoval 71 727 riadkov na 11 603 | 111 ms | 25 ms |

Časy sú z jedného behu (PostgreSQL 16, bez paralelizmu). U vás sa budú líšiť, pomer by mal zostať podobný.

### Kľúčové pointy k jednotlivým príkladom
- **1:** index funguje len vtedy, keď podmienka obsahuje **holý stĺpec** porovnaný s konštantou.
  Aplikácia má preto posielať začiatok dňa a začiatok nasledujúceho dňa, nie dátum na porovnanie s `::date`.
- **2:** zámerne „neúspešný“ príklad. Nie každú heuristiku treba robiť ručne, overuj to plánom, nie intuíciou.
- **3–4:** ORM frameworky (JPA/Hibernate, Django ORM, SQLAlchemy…) pri načítaní celej entity generujú práve `SELECT *`.
- **5:** podmienku smieš posunúť pod okennú funkciu, `GROUP BY` alebo `DISTINCT ON` len vtedy,
  keď je pre celú partíciu konštantná. `departure_time` takou je, `price` nie.
- **6:** prepis je ekvivalentný len pre AVG, MIN a MAX jednej strany. COUNT a SUM by v pôvodnom dotaze vyšli zle.
- **7:** reálny problém z nášho projektu: zoznam aktuálnych ponúk sa na týchto dátach načítal ~45 s.
  Index `idx_flight_prices_route` nemá `origin` ani `source`, preto každé vyhľadanie v `NOT EXISTS`
  prechádza všetky snapshoty pre daný čas odletu. Tutoriál overuje aj predpoklad prepisu
  (unikátna dvojica let + scraped_at) a ekvivalenciu výsledku (645 = 645, rozdiel 0).
- **8:** `x NOT IN (…, NULL)` nikdy nie je TRUE. Výkonový rozdiel ukazujeme so zníženým `work_mem`.
  Pri predvolených 4 MB sa poddotaz zahashuje a `NOT IN` je rýchly. Keď sa výsledok poddotazu
  do `work_mem` nezmestí, poddotaz sa vykonáva pre každý riadok.
- **9:** `UNION` deduplikuje aj vnútri jednej vetvy. Ak duplicity naozaj nechceme, napíšme explicitne `SELECT DISTINCT`.

## 3. Scenár na cvičení (~30 min)

1. Teória a čítanie plánu (5 min).
2. Pre každý príklad: ukázať `[PRED]` → nechať publikum odhadnúť problém → ukázať `[PO]` a porovnať plány.
3. Otvorené otázky pre ostatné tímy:
   - Príklad 1: kedy je lepší funkčný index `((departure_time::date))` a kedy prepis podmienky?
   - Príklad 5: nájdite ďalšiu podmienku, ktorú do poddotazu s `ROW_NUMBER()` presunúť nesmieme.
   - Príklad 6: prečo AVG po M:N spojení vyjde správne, ale COUNT a SUM nie?
   - Príklad 7: dalo by sa to namiesto prepisu vyriešiť indexom
     `(origin, destination, departure_time, source, scraped_at DESC)`? Čo stojí index pri zápisoch
     zo scrapera každé 2 minúty?
   - Príklad 7: ako by ste upravili prepis, keby dvojica (let, scraped_at) nebola unikátna?
   - Príklad 8: pri akej veľkosti tabuľky sa `NOT IN` pri predvolenom `work_mem` zlomí?
   - Kvalita dát: `Vienna, AT` (Kiwi) a `Vienna` (Ryanair) sú to isté mesto. Kde v pipeline by ste ich zjednotili?

## 4. Užitočné nastavenia
```sql
EXPLAIN (ANALYZE, BUFFERS) ...;           -- aj počet načítaných stránok
SET max_parallel_workers_per_gather = 0;  -- jednoduchšie plány na výuku
SET enable_seqscan = off;                 -- len na experiment, nie v produkcii!
```
