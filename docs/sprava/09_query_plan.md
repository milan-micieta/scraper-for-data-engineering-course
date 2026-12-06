# 9. Plán vykonania komplexného dotazu

Skript [`dwh/flights/11_query_plan.sql`](../../dwh/flights/11_query_plan.sql),
úplný výstup [`dwh/flights/plans/11_query_plan_output.txt`](../../dwh/flights/plans/11_query_plan_output.txt),
doplnkové štatistiky [`dwh/flights/plans/11_query_plan_stats.txt`](../../dwh/flights/plans/11_query_plan_stats.txt).
Prostredie: Postgres 16 (Docker), `fact_flight_snapshot` 351 913 riadkov na 4 723 stránkach (8 kB),
paralelizmus vypnutý (`max_parallel_workers_per_gather = 0`), aby bol plán čitateľný. Všetky stránky boli
v cache (`shared hit`, žiadne `read`), časy teda merajú CPU, nie disk.

## 9.1 Dotaz (5 tabuliek)

```sql
SELECT d.full_date, o.airport_code, s.source_name, l.lead_bucket,
       count(*) AS snapshotov, round(avg(f.price_eur), 2) AS avg_eur, min(f.price_eur) AS min_eur
FROM fact_flight_snapshot f
JOIN dim_date      d ON d.date_key      = f.departure_date_key
JOIN dim_location  o ON o.location_key  = f.origin_location_key
JOIN dim_source    s ON s.source_key    = f.source_key
JOIN dim_lead_time l ON l.lead_time_key = f.lead_time_key
WHERE d.full_date BETWEEN '2026-12-05' AND '2026-12-09'          -- P1, P2
--WHERE f.departure_date_key BETWEEN 20261205 AND 20261209       -- P3
GROUP BY d.full_date, o.airport_code, s.source_name, l.bucket_order, l.lead_bucket
ORDER BY d.full_date, avg_eur;
```

Výsledok: 56 skupín z 26 516 snapshotov (7,5 % faktu). Dotaz má rovnakú tému ako drill-down C
(kapitola 8.4), ale **nie sú to tie isté čísla**: tu sa priemeruje priamo nad faktom (každý snapshot má
rovnakú váhu, teda prvý týždeň so zberom 4× za hodinu váži viac), kým 8.4 počíta nad pohľadom `v_daily`
s váhou dňa zberu. Dotaz slúži ako typický „hviezdicový“ dotaz pre analýzu plánu, nie ako zdroj výsledkov.

## 9.2 Porovnanie variantov

| Variant | Indexy na FK faktu | Selekcia | Prístup k faktu | Joiny | Riadky po selekcii odhad / skutočnosť | Odhad ceny (total) | Buffre | Čas |
|---|---|---|---|---|---|---|---|---|
| **P1** | nie (`DROP INDEX` v transakcii, `ROLLBACK`) | `dim_date.full_date` | Seq Scan 351 913 | Hash Join + 3× Nested Loop s Memoize | 2 410 / 26 516 (**11× menej**) | 9 597 | 4 815 | 80,7 ms |
| **P2** | áno | `dim_date.full_date` | Seq Scan 351 913 | rovnaké ako P1 | 2 410 / 26 516 | 9 597 | 4 812 | 76,1 ms |
| **P3** | áno | `fact.departure_date_key` | Bitmap Index Scan → Bitmap Heap Scan | 4× Hash Join | 26 511 / 26 516 (**presne**) | 11 807 | 3 756 | **49,7 ms** |

Ako čítať uzol: `cost=A..B` sú odhady v abstraktných jednotkách plánovača (`seq_page_cost = 1`,
`cpu_tuple_cost = 0,01`, `cpu_operator_cost = 0,0025`), A = cena do prvého riadku (startup), B = cena
celého uzla vrátane podstromu. `rows` je odhad, `actual time=x..y rows=n loops=k` je skutočnosť **na jedno
vykonanie**, celkovo teda `n × k` riadkov. `Buffers: shared hit` sú stránky nájdené v cache, `read` by boli
čítania z disku. Príklad overenia: Seq Scan faktu má cenu 4 723 × 1 + 351 913 × 0,01 = **8 242,13**, čo
presne sedí s plánom.

## 9.3 Plán P1 (P2 je identický)

```text
Sort  (cost=9591.25..9597.28 rows=2410) (actual time=80.279..80.285 rows=56 loops=1)
  ->  HashAggregate  (cost=9419.72..9455.87 rows=2410) (actual rows=56 loops=1)   Memory Usage: 145kB
    ->  Nested Loop  (rows=2410) (actual time=..69.926 rows=26516 loops=1)
      ->  Nested Loop  (rows=2410) (actual time=..61.063 rows=26516 loops=1)
        ->  Nested Loop  (rows=2410) (actual time=..53.487 rows=26516 loops=1)
          ->  Hash Join  (cost=8.61..9179.88 rows=2410) (actual time=0.085..45.887 rows=26516 loops=1)
                Hash Cond: (f.departure_date_key = d.date_key)
            ->  Seq Scan on fact_flight_snapshot f  (cost=0.00..8242.13 rows=351913)
                  (actual time=0.010..19.597 rows=351913 loops=1)  Buffers: shared hit=4723
            ->  Hash  ->  Index Scan using dim_date_full_date_key on dim_date d  (rows=5) (actual rows=5)
          ->  Memoize  (cost=0.15..0.17 rows=1) (actual rows=1 loops=26516)
                Cache Key: f.origin_location_key   Hits: 26513  Misses: 3   Buffers: shared hit=6
                ->  Index Scan using dim_location_pkey on dim_location o  (actual rows=1 loops=3)
        ->  Memoize  Cache Key: f.source_key       Hits: 26514  Misses: 2   Buffers: shared hit=4
      ->  Memoize    Cache Key: f.lead_time_key    Hits: 26478  Misses: 38  Buffers: shared hit=76
Execution Time: 80.689 ms
```

Uzol po uzle (zdola nahor):

1. **Index Scan `dim_date_full_date_key`** nájde 5 dátumov (3 stránky) a **Hash** z nich postaví hashovú
   tabuľku (9 kB).
2. **Seq Scan faktu** prečíta všetkých 4 723 stránok a 351 913 riadkov (19,6 ms). **Hash Join** každý riadok
   porovná s 5 kľúčmi a ponechá 26 516 (do 45,9 ms). Index `ix_ffs_departure_date` sa nepoužije, lebo
   podmienka je na `full_date` dimenzie. Postgres prenáša cez rovnosť `f.departure_date_key = d.date_key`
   iba konštanty v rovnosti, nie rozsah, a nemá „star join“ (prenos filtra z dimenzie do faktu). Preto sú
   P1 a P2 rovnaké a indexy na FK v P2 nič nezmenia.
3. **Chybný odhad.** Plánovač predpokladá rovnomerné rozdelenie faktu do 730 dní `dim_date`:
   351 913 × 5 / 730 ≈ **2 410**. Odlety sú však iba v 96 dňoch (7. 10. 2026 – 10. 1. 2027), takže
   skutočnosť je **26 516** (11×). Plánovač nevie, ktoré kľúče dimenzie sa vo fakte skutočne vyskytujú.
4. Pre ~2 410 riadkov sa mu oplatí **Nested Loop** do troch dimenzií (vyhľadanie v PK indexe na riadok)
   namiesto budovania hashov. V skutočnosti beží 26 516 slučiek (`loops=26516`). Zachráni ho **Memoize**:
   výsledok vyhľadania si pamätá podľa kľúča. Počet `Misses` = počet rôznych kľúčov (3 letiská, 2 predajcovia,
   38 hodnôt predstihu 24–61 dní), zvyšok sú `Hits`. Index sa tak číta iba 3×, 2× a 38× (2 stránky na
   vyhľadanie: `shared hit=6, 4, 76`). Každá úroveň slučky aj tak pridá ~8 ms (45,9 → 53,5 → 61,1 → 69,9 ms).
5. **HashAggregate** zoskupí 26 516 riadkov do 56 skupín (145 kB), **Sort** zoradí 56 riadkov (quicksort).

## 9.4 Plán P3 (skorá selekcia na fakte)

```text
Incremental Sort  (cost=9781.74..11806.56 rows=26511) (actual time=47.088..49.340 rows=56 loops=1)
    Presorted Key: d.full_date   Full-sort Groups: 2
  ->  GroupAggregate  (cost=9779.43..10773.60 rows=26511) (actual time=42.281..49.273 rows=56 loops=1)
    ->  Sort  (cost=9779.43..9845.71 rows=26511) (actual rows=26516)  Sort Method: quicksort  Memory: 2424kB
      ->  Hash Join (lead_time) -> Hash Join (source) -> Hash Join (location)
        ->  Hash Join  (cost=391.46..5582.12 rows=26511) (actual time=11.740..21.186 rows=26516 loops=1)
              Hash Cond: (f.departure_date_key = d.date_key)
          ->  Bitmap Heap Scan on fact_flight_snapshot f  (cost=368.04..5488.70 rows=26511)
                (actual time=11.600..16.245 rows=26516 loops=1)
                Heap Blocks: exact=3714   Buffers: shared hit=3738
            ->  Bitmap Index Scan on ix_ffs_departure_date  (cost=0.00..361.41 rows=26511)
                  (actual time=11.046..11.047 rows=26516 loops=1)   Buffers: shared hit=24
          ->  Hash  ->  Seq Scan on dim_date d  (rows=730) (actual rows=730)
Execution Time: 49.683 ms
```

1. **Bitmap Index Scan** prejde 24 stránok indexu `ix_ffs_departure_date` a vytvorí bitmapu 26 516 adries
   riadkov (TID) zoradenú podľa stránok (11,0 ms). **Bitmap Heap Scan** potom číta každú stránku iba raz a
   v poradí (`Heap Blocks: exact=3714`, spolu s indexom 3 714 + 24 = 3 738 bufferov).
2. **Odhad je presný** (26 511 vs. 26 516), lebo podmienka je na stĺpci faktu, pre ktorý `ANALYZE` uložil
   histogram (`pg_stats.histogram_bounds` pre `departure_date_key`).
3. Pri správnom počte riadkov plánovač volí **Hash Join** pre všetky dimenzie: malé dimenzie sa celé
   načítajú `Seq Scan` (1–7 stránok) do hashu a fakt sa nimi raz prejde. `dim_date` nemá filter (rozsah sa,
   ako vyššie, neprenesie cez join), preto sa hashuje všetkých 730 dní.
4. **Sort + GroupAggregate** (2,4 MB quicksort v pamäti) namiesto HashAggregate: pri odhade 26 511 skupín
   vyšla táto kombinácia lacnejšie a dodá výstup už zoradený podľa `full_date`. Záverečné triedenie podľa
   `(full_date, avg_eur)` je preto iba **Incremental Sort** (triedi zvlášť v rámci každého dňa).

**Odhad skupín 26 511 vs. skutočnosť 56.** Plánovač násobí počty rôznych hodnôt (`n_distinct`)
zoskupovacích stĺpcov a výsledok orezá na počet vstupných riadkov. `dim_location` a `dim_source` v čase
merania neboli analyzované (predvolený odhad 200 hodnôt), súčin je teda obrovský a orezanie dá 26 511.
Skutočnosť je 5 dní × 3 letiská × 2 predajcovia × 3 koše predstihu = najviac 90 kombinácií, z toho 56
obsadených. Plánovač navyše nevie o **korelácii** medzi dátumom odletu a košom predstihu: zber bežal
6. 10. – 11. 11., takže decembrové odlety majú iba predstih 24–61 dní (koše `14-30 d`, `30-60 d`, `>60 d`).
Rovnaké orezanie spôsobuje aj `rows=2410` v HashAggregate P1.

### Prečo má P3 vyššiu cenu (11 807 > 9 597), ale beží rýchlejšie

Ceny sú porovnateľné iba medzi alternatívami **toho istého dotazu**. P1 a P3 majú iný text `WHERE`, teda aj
iné odhady kardinality:

- P1 si myslí, že nad Hash Joinom tečie 2 410 riadkov. Tri Nested Loop + Memoize a HashAggregate preto
  pridajú iba ~276 jednotiek (9 180 → 9 456). Pri skutočných 26 516 riadkoch by tá istá časť stála ~11× viac
  (rádovo +3 000, spolu ~12 000+), teda viac ako P3. **Nízka cena P1 je dôsledok podhodnotenia, nie lepšieho
  plánu.**
- P3 počíta so správnymi 26 511 riadkami v triedení (~4 000 jednotiek na Sort) aj s 26 511 skupinami
  vo finálnom Incremental Sort (~1 000 jednotiek).
- Pre ten istý dotaz P3 je bitmapový prístup naozaj lacnejší: so `enable_bitmapscan = off` a
  `enable_indexscan = off` plánovač zvolí Seq Scan s cenou **16 221** oproti **11 708** (doplnok S4, meraný
  neskôr s aktuálnymi štatistikami dimenzií, preto 11 708 namiesto 11 807). Seq Scan s filtrom stojí
  8 242,13 + 351 913 × 2 × 0,0025 = 10 001,69.

**Výsledok:** čas klesol zo 76 na 50 ms (**−35 %**) a buffre o 22 %. Výsledok dotazu je rovnaký, lebo
`date_key` je smart key `YYYYMMDD` a interval kľúčov zodpovedá intervalu dátumov.

## 9.5 Prečo Bitmap Heap Scan číta 79 % stránok

Dotaz vracia 7,5 % riadkov (26 516 / 351 913), ale Bitmap Heap Scan číta **3 714 z 4 723 stránok
(78,6 %)**. Fakt je fyzicky uložený v poradí, v akom ETL vkladal riadky, teda podľa **času zberu**
(`scraped_at`), nie podľa dátumu odletu. Každý beh scrapera stiahne ceny pre celý horizont odletov, takže
odlety 5.–9. 12. sú rozptýlené vo všetkých 37 dňoch zberu. Potvrdzuje to `pg_stats.correlation`
(doplnok S1, 1 = fyzické poradie zhodné s poradím hodnôt):

| Stĺpec | `n_distinct` | `correlation` |
|---|---|---|
| `scrape_date_key`, `scraped_at` | 37 / ~100 000 | **1,000** |
| `source_key` | 2 | 0,711 |
| `departure_date_key` | 96 | **0,512** |
| `origin_location_key` | 3 | 0,318 |
| `lead_time_key` | 61 | 0,031 |

Pri priemernej hustote 74,5 riadku na stránku by sa 26 516 riadkov zmestilo do ~356 stránok, teda pri
zoradení faktu podľa `departure_date_key` by sa čítalo ~10× menej stránok. Simulácia BRIN na
`departure_date_key` (doplnok S3, rozsahy po 128 stránok) ukazuje, že by **nepomohol**: každý z 37
rozsahov pokrýva v priemere 61 dní odletu a všetkých 37 sa s intervalom 5.–9. 12. prekrýva.

## 9.6 Závery pre návrh

1. **Smart key dátumu** (`YYYYMMDD`) dovolí filtrovať priamo na fakte bez joinu. BI vrstva má preto
   prekladať filter dátumu na interval kľúčov faktu.
2. **Indexy na FK faktu** pomôžu iba pri selektívnej podmienke **na fakte**. Pri filtri cez dimenziu ich
   Postgres bez ďalšej pomoci nepoužije a navyše zle odhadne kardinalitu.
3. **Fyzické usporiadanie.** Dáta pribúdajú podľa **času zberu**, nie dátumu odletu (korelácia 1,0 vs. 0,51):
   - BRIN index alebo particionovanie podľa mesiaca má zmysel pre `scrape_date_key` (dotazy typu „čo
     sme stiahli v týždni X“, mazanie starých dávok cez `DROP PARTITION`);
   - pre túto analytickú záťaž (filter na dátum odletu) pomôže `CLUSTER fact_flight_snapshot USING
     ix_ffs_departure_date` po každom väčšom načítaní (~356 namiesto 3 714 stránok). CLUSTER je
     jednorazový, nové riadky ho znova rozbijú. Trvalé riešenie pri raste dát je particionovanie podľa
     **mesiaca odletu** (partition pruning funguje bez ohľadu na poradie vkladania);
   - BRIN na `departure_date_key` bez zmeny poradia je zbytočný (S3).
4. **Štatistiky dimenzií.** `dwh/flights/02_etl.sql` plní dimenzie (`dim_date`, `dim_time_of_day`,
   `dim_lead_time`, `dim_location`, `dim_currency`, `dim_source`), ale na konci spúšťa iba
   `ANALYZE fact_flight_snapshot`. Aj `11_query_plan.sql` analyzuje iba fakt. Preto plánovač v P3 odhaduje
   `dim_location` na 140 a `dim_source` na 300 riadkov (predvolený odhad podľa veľkosti stránky) namiesto 5 a
   2 a predvolený `n_distinct` spôsobil odhad 26 511 skupín. Na voľbe plánu to tu nič nezmenilo, ETL by však
   mal na konci spustiť `ANALYZE` nad všetkými tabuľkami schémy `dwh`.
