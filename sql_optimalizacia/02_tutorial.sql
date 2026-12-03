-- =====================================================================
-- 02_tutorial.sql  –  Praktický tutoriál: Heuristická optimalizácia SQL
-- Tím T10 (Mičieta, Michaleková, Mikolaj)
-- ---------------------------------------------------------------------
-- Dáta: tabuľka flight_prices z nášho scrapera (Kiwi + Ryanair -> Miláno)
--   - 351 913 snapshotov, 1 066 rôznych letov (origin+destination+departure_time+source)
--   - každý let zachytený v stovkách scrapov (cena v čase)
--   - Kiwi píše 'Vienna, AT', 'Budapest, HU', 'Bratislava, SK',
--     Ryanair 'Vienna', 'Budapest' (Bratislava len Kiwi)
--   - simulated_sold_tickets je NULL pri starších riadkoch
--   - "teraz" pre aktívne lety = 2026-11-12 (deň po poslednom scrape)
--
-- Spúšťaj po blokoch (v DataGrip / pgAdmin / psql). Každý príklad má:
--   [PRED]  pôvodný dotaz  -> EXPLAIN ANALYZE
--   [PO]    upravený dotaz -> EXPLAIN ANALYZE
--   heuristické pravidlo, ktoré úpravu zdôvodňuje
-- Pri porovnaní sleduj: typ scanu (Seq/Index/Bitmap/Index Only),
-- "Rows Removed by Filter", "loops=", "Sort Method ... Disk" a Execution Time.
-- =====================================================================
SET search_path TO tut;
SET max_parallel_workers_per_gather = 0;  -- čitateľnejšie plány bez paralelizmu
\timing on

-- reset: tutoriál je opakovateľný od nuly
RESET work_mem; RESET enable_nestloop;


-- #####################################################################
-- PRAVIDLO 1: Selekciu (WHERE) vykonaj čo najskôr
--             a napíš ju tak, aby mohla použiť index ("sargable")
-- #####################################################################

-- ---------------------------------------------------------------------
-- Príklad 1: funkcia / pretypovanie nad indexovaným stĺpcom
-- Úloha: snapshoty letov do Milána s odletom 15. 12. 2026
--        (typické vyhľadávanie "lety v zadaný deň")
-- ---------------------------------------------------------------------

-- [PRED] index (destination, departure_time, scraped_at) existuje,
--        ale ::date ho "schová" -> Seq Scan celej tabuľky
EXPLAIN ANALYZE
SELECT origin, departure_time, price, source
FROM flight_prices
WHERE destination = 'milan-italy'
  AND departure_time::date = DATE '2026-12-15';

-- [PO] holý stĺpec, rozsah [od, do) -> Index Scan
--      (aplikácia pošle začiatok dňa a začiatok nasledujúceho dňa)
EXPLAIN ANALYZE
SELECT origin, departure_time, price, source
FROM flight_prices
WHERE destination = 'milan-italy'
  AND departure_time >= TIMESTAMP '2026-12-15'
  AND departure_time <  TIMESTAMP '2026-12-16';
-- Pozn.: rovnako zlé je date(...), to_char(...), EXTRACT(...).
-- Ak funkciu odstrániť nejde: CREATE INDEX ON flight_prices ((departure_time::date));


-- ---------------------------------------------------------------------
-- Príklad 2: čo optimalizátor spraví sám – × + σ => ⋈, HAVING => WHERE
-- ---------------------------------------------------------------------

-- [a] kartézsky súčin vo FROM + podmienky vo WHERE -> plán má Hash Join
--     a filtre sú pri scanoch (pod joinom). Úloha: Kiwi vs. Ryanair z Viedne
--     pre lety 24. 12., porovnané v rovnaký deň scrapu.
EXPLAIN (COSTS OFF)
SELECT k.departure_time, k.price AS kiwi, r.price AS ryanair
FROM flight_prices k, flight_prices r
WHERE k.departure_time = r.departure_time
  AND k.scraped_at::date = r.scraped_at::date
  AND k.origin = 'Vienna, AT'
  AND r.origin = 'Vienna'
  AND k.departure_time >= TIMESTAMP '2026-12-24'
  AND k.departure_time <  TIMESTAMP '2026-12-25';

-- [PRED b] podmienka na stĺpci z GROUP BY v HAVING
EXPLAIN ANALYZE
SELECT origin, source, round(avg(price), 2) AS avg_price
FROM flight_prices
GROUP BY origin, source
HAVING source = 'ryanair' AND origin = 'Vienna';

-- [PO b] rovnaká podmienka vo WHERE -> plán je ZHODNÝ, PostgreSQL ju presunul sám
EXPLAIN ANALYZE
SELECT origin, source, round(avg(price), 2) AS avg_price
FROM flight_prices
WHERE source = 'ryanair' AND origin = 'Vienna'
GROUP BY origin, source;
-- Zámerne "neúspešný" príklad: nie každú heuristiku treba robiť ručne.
-- Podmienka na agregát (HAVING avg(price) > 50) presunúť nejde.


-- #####################################################################
-- PRAVIDLO 2: Projekciu (zoznam stĺpcov) posuň čo najnižšie
-- #####################################################################

-- ---------------------------------------------------------------------
-- Príklad 3: SELECT * vs. len potrebné stĺpce
-- Úloha: kedy sa scrapovali lety z prvého decembrového týždňa
-- ---------------------------------------------------------------------

-- [PRED] SELECT * potrebuje stĺpce mimo indexu -> Bitmap Heap Scan číta aj tabuľku
EXPLAIN (ANALYZE, BUFFERS)
SELECT *
FROM flight_prices
WHERE destination = 'milan-italy'
  AND departure_time >= TIMESTAMP '2026-12-01'
  AND departure_time <  TIMESTAMP '2026-12-08';

-- [PO] všetky stĺpce sú v indexe -> Index Only Scan (Heap Fetches: 0)
EXPLAIN (ANALYZE, BUFFERS)
SELECT departure_time, scraped_at
FROM flight_prices
WHERE destination = 'milan-italy'
  AND departure_time >= TIMESTAMP '2026-12-01'
  AND departure_time <  TIMESTAMP '2026-12-08';


-- ---------------------------------------------------------------------
-- Príklad 4: široké riadky v triedení
-- Úloha: najlacnejšie ponuky z novembrových scrapov
-- ---------------------------------------------------------------------

-- [PRED] triedi celé riadky -> väčší Sort na disku
EXPLAIN ANALYZE
SELECT *
FROM flight_prices
WHERE scraped_at >= TIMESTAMPTZ '2026-11-01 00:00+00'
ORDER BY price, departure_time;

-- [PO] triedi len 3 stĺpce
EXPLAIN ANALYZE
SELECT origin, departure_time, price
FROM flight_prices
WHERE scraped_at >= TIMESTAMPTZ '2026-11-01 00:00+00'
ORDER BY price, departure_time;
-- Pozn.: ORM frameworky (JPA/Hibernate, Django ORM, SQLAlchemy...) pri načítaní
-- celej entity generujú práve SELECT *. Pre zoznamy je lepšie vyberať len potrebné stĺpce.


-- #####################################################################
-- PRAVIDLO 3: Selekciu posuň dovnútra poddotazu (pushdown) –
--             ale len ak je transformácia EKVIVALENTNÁ
-- #####################################################################

-- ---------------------------------------------------------------------
-- Príklad 5: filter nad okennou funkciou (posledná cena letu)
-- Úloha: aktuálna cena každého letu s odletom 20. – 26. 12.
-- ---------------------------------------------------------------------

-- departure_time je v PARTITION BY -> PostgreSQL filter posunie pod WindowAgg sám
-- (Filter je pri Seq Scan, triedi sa ~14 000 riadkov, nie 352 000)
EXPLAIN ANALYZE
SELECT origin, departure_time, source, price
FROM (SELECT origin, destination, departure_time, source, price,
             row_number() OVER (PARTITION BY origin, destination, departure_time, source
                                ORDER BY scraped_at DESC, id DESC) AS rn
      FROM flight_prices) x
WHERE rn = 1
  AND departure_time >= TIMESTAMP '2026-12-20'
  AND departure_time <  TIMESTAMP '2026-12-27';

-- POZOR: price sa medzi snapshotmi MENÍ (nie je v PARTITION BY).
-- [OK]   "lety, ktoré sú TERAZ pod 30 €"           - filter až po ROW_NUMBER
-- [ZLE]  "posledný snapshot, keď BOLI pod 30 €"    - filter posunutý dovnútra
SELECT 'OK: filter von (aktualne pod 30 EUR)' AS variant, count(*) AS letov
FROM (SELECT price,
             row_number() OVER (PARTITION BY origin, destination, departure_time, source
                                ORDER BY scraped_at DESC, id DESC) AS rn
      FROM flight_prices
      WHERE departure_time >= TIMESTAMP '2026-11-12') x
WHERE rn = 1 AND price < 30
UNION ALL
SELECT 'ZLE: filter dnu (niekedy boli pod 30 EUR)', count(*)
FROM (SELECT row_number() OVER (PARTITION BY origin, destination, departure_time, source
                                ORDER BY scraped_at DESC, id DESC) AS rn
      FROM flight_prices
      WHERE departure_time >= TIMESTAMP '2026-11-12'
        AND price < 30) x
WHERE rn = 1;
-- Podmienku smieš posunúť pod okennú funkciu / GROUP BY / DISTINCT ON
-- len ak je pre celú skupinu (partíciu) konštantná.


-- #####################################################################
-- PRAVIDLO 4: Zmenši medzivýsledok PRED spojením (skorá agregácia)
-- #####################################################################

-- ---------------------------------------------------------------------
-- Príklad 6: priemerná cena Kiwi vs. Ryanair z Viedne podľa dňa odletu
-- ---------------------------------------------------------------------

-- [PRED] spojí každý Kiwi snapshot s každým Ryanair snapshotom v ten istý
--        deň (M:N) -> 67 mil. riadkov medzivýsledku, až potom AVG
EXPLAIN ANALYZE
SELECT k.departure_time::date AS den,
       round(avg(k.price), 2) AS kiwi,
       round(avg(r.price), 2) AS ryanair
FROM flight_prices k
JOIN flight_prices r ON r.departure_time::date = k.departure_time::date
WHERE k.source = 'kiwi'    AND k.origin = 'Vienna, AT'
  AND r.source = 'ryanair' AND r.origin = 'Vienna'
GROUP BY k.departure_time::date
ORDER BY den;

-- [PO] najprv agreguj každú stranu na kľúči spojenia (deň), potom spájaj 91 x 91
EXPLAIN ANALYZE
SELECT k.den, k.avg_price AS kiwi, r.avg_price AS ryanair
FROM (SELECT departure_time::date AS den, round(avg(price), 2) AS avg_price
      FROM flight_prices
      WHERE source = 'kiwi' AND origin = 'Vienna, AT'
      GROUP BY departure_time::date) k
JOIN (SELECT departure_time::date AS den, round(avg(price), 2) AS avg_price
      FROM flight_prices
      WHERE source = 'ryanair' AND origin = 'Vienna'
      GROUP BY departure_time::date) r USING (den)
ORDER BY den;
-- Výsledky sú zhodné (AVG jednej strany sa M:N násobením nezmení).
-- COUNT(*) alebo SUM v [PRED] by však boli ZLÉ – každý riadok sa započíta
-- toľkokrát, koľko má partnerov na druhej strane.


-- ---------------------------------------------------------------------
-- Príklad 7: aktuálna cena každého budúceho letu (najnovší snapshot letu)
-- Tento dotaz reálne používal náš projekt na zoznam aktuálnych ponúk.
-- Logika: vráť snapshot, ku ktorému NEEXISTUJE novší snapshot toho istého letu.
-- ---------------------------------------------------------------------

-- [PRED] pre každý z 221 000 aktívnych snapshotov hľadá cez index "novší".
--        Index nemá origin ani source -> každý lookup prejde všetky snapshoty
--        všetkých letov v daný čas odletu. !!! beží ~50 s !!!
EXPLAIN (ANALYZE, BUFFERS)
SELECT f.*
FROM flight_prices f
WHERE f.departure_time >= TIMESTAMP '2026-11-12'          -- "teraz"
  AND NOT EXISTS (SELECT newer.id
                  FROM flight_prices newer
                  WHERE newer.origin = f.origin
                    AND newer.destination = f.destination
                    AND newer.departure_time = f.departure_time
                    AND newer.source = f.source
                    AND (newer.scraped_at > f.scraped_at
                         OR (newer.scraped_at = f.scraped_at AND newer.id > f.id)))
LIMIT 500;                                                -- max. 500 ponúk na stránku

-- [PO] najprv GROUP BY kľúč letu (645 riadkov = 1 na let), potom join
EXPLAIN (ANALYZE, BUFFERS)
WITH latest AS (
    SELECT origin, destination, departure_time, source, max(scraped_at) AS scraped_at
    FROM flight_prices
    WHERE departure_time >= TIMESTAMP '2026-11-12'
    GROUP BY origin, destination, departure_time, source
)
SELECT f.*
FROM flight_prices f
JOIN latest l USING (origin, destination, departure_time, source, scraped_at)
LIMIT 500;

-- Predpoklad prepisu: (let, scraped_at) je unikátne -> musí vyjsť 0
SELECT count(*) AS duplicitne_snapshoty
FROM (SELECT 1
      FROM flight_prices
      GROUP BY origin, destination, departure_time, source, scraped_at
      HAVING count(*) > 1) d;

-- Kontrola ekvivalencie bez LIMIT (symetrický rozdiel musí byť 0).
-- enable_nestloop = off len aby [PRED] nebežal pol minúty.
SET enable_nestloop = off;
WITH povodny AS (
    SELECT f.id
    FROM flight_prices f
    WHERE f.departure_time >= TIMESTAMP '2026-11-12'
      AND NOT EXISTS (SELECT 1
                      FROM flight_prices n
                      WHERE n.origin = f.origin AND n.destination = f.destination
                        AND n.departure_time = f.departure_time AND n.source = f.source
                        AND (n.scraped_at > f.scraped_at
                             OR (n.scraped_at = f.scraped_at AND n.id > f.id)))
), prepisany AS (
    SELECT f.id
    FROM flight_prices f
    JOIN (SELECT origin, destination, departure_time, source, max(scraped_at) AS scraped_at
          FROM flight_prices
          WHERE departure_time >= TIMESTAMP '2026-11-12'
          GROUP BY origin, destination, departure_time, source) l
      USING (origin, destination, departure_time, source, scraped_at)
)
SELECT (SELECT count(*) FROM povodny)   AS povodny,
       (SELECT count(*) FROM prepisany) AS prepisany,
       (SELECT count(*)
        FROM ((SELECT id FROM povodny EXCEPT SELECT id FROM prepisany)
              UNION ALL
              (SELECT id FROM prepisany EXCEPT SELECT id FROM povodny)) d) AS rozdiel;
RESET enable_nestloop;


-- #####################################################################
-- PRAVIDLO 5: Poddotaz prepíš na (anti-)join
-- #####################################################################

-- ---------------------------------------------------------------------
-- Príklad 8: NOT IN vs. NOT EXISTS
-- Úloha: lety, ktoré sa v októbri ponúkali, ale v poslednom scrape
--        (11. 11.) už nie sú (vypredané alebo zrušené)
-- ---------------------------------------------------------------------

-- Malým work_mem simulujeme veľkú tabuľku (pri 4 MB by tu NOT IN ešte hashoval).
SET work_mem = '64kB';

-- [PRED] NOT IN -> SubPlan, poddotaz sa prechádza pre KAŽDÝ riadok (loops=...)
EXPLAIN ANALYZE
SELECT DISTINCT origin, departure_time, source
FROM flight_prices f
WHERE f.departure_time >= TIMESTAMP '2026-11-12'
  AND f.scraped_at < TIMESTAMPTZ '2026-10-20 00:00+00'
  AND (f.origin, f.departure_time, f.source) NOT IN
      (SELECT origin, departure_time, source
       FROM flight_prices
       WHERE scraped_at >= TIMESTAMPTZ '2026-11-11 00:00+00');

-- [PO] NOT EXISTS -> Anti Join
EXPLAIN ANALYZE
SELECT DISTINCT origin, departure_time, source
FROM flight_prices f
WHERE f.departure_time >= TIMESTAMP '2026-11-12'
  AND f.scraped_at < TIMESTAMPTZ '2026-10-20 00:00+00'
  AND NOT EXISTS (SELECT 1
                  FROM flight_prices n
                  WHERE n.origin = f.origin
                    AND n.departure_time = f.departure_time
                    AND n.source = f.source
                    AND n.scraped_at >= TIMESTAMPTZ '2026-11-11 00:00+00');

RESET work_mem;

-- Správnosť: simulated_sold_tickets obsahuje NULL.
-- Úloha: ktoré počty predaných lístkov 0..700 sa v simulácii nikdy nevyskytli?
SELECT 'NOT IN' AS variant, count(*) AS pocet
FROM generate_series(0, 700) g
WHERE g NOT IN (SELECT simulated_sold_tickets FROM flight_prices)
UNION ALL
SELECT 'NOT EXISTS', count(*)
FROM generate_series(0, 700) g
WHERE NOT EXISTS (SELECT 1 FROM flight_prices f WHERE f.simulated_sold_tickets = g);
-- NOT IN vráti 0: g <> NULL je UNKNOWN, takže neprejde žiadny riadok.


-- #####################################################################
-- PRAVIDLO 6: Nerob zbytočnú prácu – UNION ALL namiesto UNION
-- #####################################################################

-- ---------------------------------------------------------------------
-- Príklad 9: spoločný zoznam novembrových ponúk z oboch zdrojov
-- ---------------------------------------------------------------------

-- [PRED] UNION = UNION ALL + odstránenie duplicít (Sort + Unique)
EXPLAIN ANALYZE
SELECT origin, departure_time, price, scraped_at::date AS den
FROM flight_prices
WHERE source = 'kiwi' AND scraped_at >= TIMESTAMPTZ '2026-11-01 00:00+00'
UNION
SELECT origin, departure_time, price, scraped_at::date
FROM flight_prices
WHERE source = 'ryanair' AND scraped_at >= TIMESTAMPTZ '2026-11-01 00:00+00';

-- [PO] UNION ALL -> len Append
EXPLAIN ANALYZE
SELECT origin, departure_time, price, scraped_at::date AS den
FROM flight_prices
WHERE source = 'kiwi' AND scraped_at >= TIMESTAMPTZ '2026-11-01 00:00+00'
UNION ALL
SELECT origin, departure_time, price, scraped_at::date
FROM flight_prices
WHERE source = 'ryanair' AND scraped_at >= TIMESTAMPTZ '2026-11-01 00:00+00';
-- UNION navyše deduplikuje aj VNÚTRI vetvy: opakované scrapy s rovnakou
-- cenou v ten istý deň zmiznú (71 727 -> 11 603 riadkov). Ak duplicity
-- naozaj nechceme, napíšme to explicitne cez SELECT DISTINCT.
