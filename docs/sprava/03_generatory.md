# 3. Generátory syntetického predaja

Ani jeden zdroj nezverejňuje skutočný predaj lístkov, preto predaj generujeme. Syntetické stĺpce sú
pomenované `simulated_*` a metódu generovania uvádza `simulation_method`. Čísla v 3.1 sú z dumpu leteniek,
dotazy sú v [`sql/03_generatory_statistiky.sql`](sql/03_generatory_statistiky.sql).

> **Verzie generátorov.** Vady opísané v tejto kapitole sú **opravené v kóde (6. 12. 2026)**; opravená verzia
> zapisuje `simulation_method = 'incremental-per-scrape-deterministic-v2'` (zhrnutie opráv v 3.3). Analyzované
> historické dáta (dump leteniek do 11. 11. 2026, export La Scaly do 3. 11. 2026) však vytvorila **pôvodná verzia**
> (`incremental-per-scrape-deterministic`), preto všetky čísla, overenia a anomálie v 3.1 a 3.2 opisujú pôvodné
> správanie. Algoritmy nižšie sú opísané v pôvodnej podobe, aby sa dali overiť na týchto dátach.

## 3.1 Letenky: `FlightTicketSalesGenerator`

Generátor sa volá pred zápisom každej dávky (Kiwi deň, Ryanair okno). Konfigurácia (oba profily):
`capacity=189`, `seed=42`, `default-interval-seconds=900`.

**Algoritmus pre jednu ponuku:**

```
flightKey  = source | origin | destination | departure_time
             (napr. kiwi|Bratislava, SK|milan-italy|2026-11-19T16:20)
Δh         = (scraped_at − predchádzajúci scraped_at tej istej flightKey) / 3600
             (prvý výskyt od štartu aplikácie: 900 s = 0,25 h; mapa lastScrapedAt je iba v RAM)
h          = celé hodiny do odletu = Duration(scraped_at, departure_time ako UTC).toHours()
demand     = clamp(1 − 0,8 · h / 1440 ; 0,1 ; 1,0)          // 1440 h = 60 dní
r          = 0,25 + 1,25 · demand                             // lístky za hodinu
expected   = Δh · r
U          = SplittableRandom(seed ⊕ hash(flightKey) ⊕ ⌊epoch(scraped_at) / 900⌋).nextDouble()
sold       = ⌊expected + U⌋
```

Po dosadení dostaneme lineárnu intenzitu predaja v závislosti od dní do odletu `t = h / 24`:

```
r(t)         = 0,25 + 1,25 · (1 − 0,8 · t / 60) = 1,5 − t / 60   [lístkov/h],  t ∈ ⟨0; 60⟩ dní
E[sold | Δh] = Δh · r(t)      (pre U ~ R(0,1) platí E[⌊x + U⌋] = x presne pre každé x ≥ 0)
```

Pri hodinovom zbere (Δh = 1) je teda očakávaný predaj **0,5 lístka na snapshot 60 dní pred odletom
a 1,5 tesne pred odletom**. Hodnota nad 1,5 na snapshot môže vzniknúť iba vtedy, keď Δh > 1 h.

**Voľba parametrov a ich obhajoba:**

| Parameter | Hodnota | Dôvod | Dôsledok / slabina |
|---|---|---|---|
| základ 0,25 a amplitúda 1,25 | `r ∈ ⟨0,5; 1,5⟩` lístka/h | dopyt má k odletu rásť (typická krivka rezervácií), pomer 1 : 3 je v agregáciách zreteľný | hodnoty nie sú kalibrované na reálny predaj, iba na tvar krivky |
| koeficient 0,8 | `demand = 0,2` pri 60 dňoch | aj na okraji horizontu je nenulový predaj | — |
| 60 dní (1440 h) | rovnaké ako horizont zberu | `demand` pokrýva presne zbierané obdobie | — |
| clamp 0,1 | spodná hranica `demand` | ochrana pri zmene horizontu | pri 60 dňoch sa neuplatní nikdy (aktivoval by sa až pri t > 67,5 dňa) |
| `seed = 42` | konvencia | determinizmus: rovnaký kľúč, seed a 15-min bucket dajú rovnaký výsledok, beh sa dá zopakovať a overiť | — |
| `capacity = 189` | Airbus A320 / Boeing 737-800 | informatívna kapacita pre výpočet obsadenosti | v pôvodnej verzii **predaj ňou nie je obmedzený** (anomália 2); vo v2 obmedzuje kumulatívny predaj (3.3) |
| `default-interval-seconds = 900` | 15 min | pôvodná kadencia zberu; zároveň veľkosť časového bucketu pre `U` | po reštarte aplikácie dostane prvý snapshot iba 0,25 h predaja |

Kapacita a intenzita spolu nesedia: pri hodinovom zbere je očakávaný kumulatívny predaj jednej ponuky
za 60 dní `24 · ∫₀⁶⁰ (1,5 − t/60) dt = 24 · 60 = 1 440` lístkov, teda **7,6× viac ako 189**. Parametre boli
zvolené na tvar krivky, nie na súlad s kapacitou; v DWH preto kapacitu nepoužívame na obsadenosť
(platí pre historické dáta; oprava vo v2 je v 3.3).

**Časová zóna.** `demandAt` konvertuje `departure_time` cez `toInstant(ZoneOffset.UTC)`, hoci ide o miestny
čas letiska (CEST = UTC+2 do 25. 10. 2026, potom CET = UTC+1). Počet hodín do odletu je preto nadhodnotený
o 1 – 2 h, čo zníži `r` najviac o `2 / 1440 ≈ 0,0014` lístka/h. Chyba je zanedbateľná; v historických dátach
je, vo v2 je opravená (3.3).

**Príklad vygenerovaného záznamu** (snapshot `id = 195049`, `flightKey = kiwi|Bratislava, SK|milan-italy|2026-11-19T16:20`,
prepočítaný nezávislou reimplementáciou):

| Krok | Hodnota |
|---|---|
| `scraped_at`, predchádzajúci | `2026-10-19T10:06:24Z`, `09:06:23Z` → Δh = 3 601 s |
| `h`, `demand`, `r` | 750 h, 0,5833, 0,979 lístka/h |
| `expected`, `U` | 0,9794, 0,3194 |
| `sold = ⌊0,9794 + 0,3194⌋` | **1** (v DB `simulated_sold_tickets = 1`) |

Uložený riadok: `price = 19.00`, `currency = EUR`, `simulated_sold_tickets = 1`, `simulation_capacity = 189`,
`simulation_seed = '42'`, `simulation_method = 'incremental-per-scrape-deterministic'`. Ten istý snapshot
zachytila kontrola MQTT (kapitola 4.3).

**Overenie na dátach** (293 048 riadkov s vyplnenou simuláciou):

1. *Reprodukcia.* Algoritmus sme nezávisle prepísali do Pythonu ([`tools/overenie_generatora.py`](tools/overenie_generatora.py)) (vrátane Java `String.hashCode` a
   `SplittableRandom`) a Δh počítali ako rozdiel `scraped_at` voči predchádzajúcemu riadku tej istej `flightKey`
   v dumpe. **Zhoda v 291 435 z 293 048 riadkov (99,45 %).** Zvyšných 1 613 riadkov sa líši pravdepodobne
   kvôli reštartom aplikácie: mapa `lastScrapedAt` sa vymaže a generátor použije 0,25 h namiesto skutočnej
   medzery, ktorú vidíme v dumpe.
2. *Teória vs. pozorovanie* (iba hodinový režim od 14. 10. 12:00 UTC, koše podľa dní do odletu):

| Dni do odletu | 0–9 | 10–19 | 20–29 | 30–39 | 40–49 | 50–59 | 60+ |
|---|---|---|---|---|---|---|---|
| snapshotov | 28 870 | 32 031 | 31 922 | 31 942 | 31 809 | 31 853 | 3 324 |
| priemerný predaj na snapshot | **2,39** | 1,97 | 1,52 | 1,25 | 1,06 | 0,74 | 0,49 |
| priemerný Δh [h] | 2,26 | 2,06 | 1,82 | 1,60 | 1,55 | 1,29 | 0,99 |
| teoretická intenzita `r̄` [lístkov/h] | 1,415 | 1,258 | 1,092 | 0,926 | 0,759 | 0,593 | 0,501 |
| pozorovaný predaj pri Δh ≈ 1 h (0,92 – 1,08 h) | **1,410** | 1,256 | 1,089 | 0,924 | 0,758 | 0,595 | 0,502 |
| podiel snapshotov s Δh ≈ 1 h | 95 % | 95 % | 96 % | 96 % | 96 % | 95 % | 92 % |

Priemer 2,39 lístka na snapshot v koši 0–9 dní teda vzorcu (max. 1,5 lístka/h) neodporuje: snapshot nie je
vždy hodinový. Po normalizácii na skutočný interval sa pozorovanie zhoduje s teóriou na dve desatinné miesta.
Rozdiel spôsobuje ~5 % snapshotov s dlhým Δh (v koši 0–9 dní v priemere ≈ 25 h). Ich vplyv rastie smerom
k odletu, lebo blízko odletu sa častejšie mení, ktorý spoj je najlacnejší. Kľúč `flightKey` obsahuje
`departure_time`, takže spoj, ktorý prestane byť najlacnejší a neskôr sa vráti, dostane naraz predaj za celú medzeru.

| `simulated_sold_tickets` | 0 | 1 | 2 | 3 | 4–10 | 11–50 | > 50 |
|---|---|---|---|---|---|---|---|
| počet snapshotov | 99 000 | 166 244 | 23 844 | 1 003 | 1 475 | 1 041 | 441 |

**Zistené anomálie:**

1. **Extrémne hodnoty (max 661 na jeden snapshot).** Snapshoty s predajom > 10 majú medián odstupu od
   predchádzajúceho snapshotu tej istej `flightKey` **25 h** (bežne 1 h). Príčina je opísaná vyššie: ukladá
   sa iba najlacnejšia ponuka dňa (kapitola 1), takže interval zahŕňa celé obdobie, keď ponuka nebola najlacnejšia.
   Rovnaký efekt majú výpadky zberu (časť 1.6).
2. **Prekročenie kapacity.** Kumulatívny predaj na ponuku prekročil 189 pri 364 z 750 ponúk Kiwi a 194 z 316
   ponúk Ryanair. Vyplýva to priamo z parametrov (očakávaných 1 440 lístkov za 60 dní); prekročení je menej
   len preto, že väčšina `flightKey` nie je najlacnejšou ponukou celých 60 dní. Obsadenosť (`occupancy_pct`)
   z týchto dát preto nemá zmysel; v DWH je kapacita iba informatívna. *Opravené v kóde (6. 12. 2026), pozri 3.3.*
3. **NULL pred 10. 10. 2026 02:00 UTC** (58 865 riadkov Kiwi): generátor ešte nebol nasadený.
4. **Ostatné tímy simulovaný predaj nedostanú.** MQTT správa (kapitola 4.3) neobsahuje `simulated_sold_tickets`;
   1 správa = 1 snapshot, aj keď generátor pre snapshot vypočítal 0 lístkov (34 % snapshotov).
   *Opravené v kóde (6. 12. 2026): MQTT `schema_version 2` posiela `sold_tickets` a iba snapshoty s predajom > 0 (4.3).*

## 3.2 La Scala: `LaScalaSalesSimulator`

Konfigurácia: `capacity=2000`, `seed=42`. Metóda: `incremental-per-scrape-deterministic`.

```
prev  = available_seats z posledného predchádzajúceho snapshotu toho istého event_id (SQL dotaz do lascala)
sold  = max(0, prev − available_seats)       // prvý snapshot alebo neznáma dostupnosť: 0
price = min_price + U(0,1) · (max_price − min_price)  ak sold > 0, inak NULL
        U = SplittableRandom(seed ⊕ hash(event_id) ⊕ epoch(scraped_at))
```

- Počet predaných lístkov **vychádza z reálnej zmeny online dostupnosti**. Syntetická je iba cena, za ktorú sa
  lístok „predal“ (náhodne v rozsahu zverejnených taríf).
- Ak dostupnosť stúpne (vrátené lístky alebo uvoľnená zóna), predaj je 0, záporné hodnoty sa nepočítajú.
- Kapacita 2000 je iba metadáta a výpočet neovplyvňuje.

**Overenie na dátach** (export `lascala`, 134 882 riadkov, 13. 10. – 3. 11. 2026, kapitola 2;
[`tools/eval_lascala.py`](tools/eval_lascala.py), pohľad `dwh.v_ls_qd_simulacia`):

| Kontrola | Výsledok |
|---|---|
| `simulated_sold_tickets = max(0, prev − available_seats)` | platí vo všetkých riadkoch (0 odchýlok) |
| `simulation_method`, `capacity`, `seed` | vždy `incremental-per-scrape-deterministic`, 2000, 42 |
| simulovaný predaj | 56 156 ks v 6 380 riadkoch, Ø cena 116,49 EUR, tržba 4,21 mil. EUR |
| predaj bez ceny | 3 804 ks: prvých 61 behov nemalo `min/max_price`, preto `simulated_sold_price = NULL` |
| cena v rozsahu `min_price … max_price` | áno, vo všetkých 6 254 riadkoch s cenou |

Overenie odhalilo dve vady, ktoré kód neukazuje:

1. `available_seats` počíta voľné miesto raz za každú tarifu zóny (kapitola 2.5), takže aj „predané“ kusy sú
   nadhodnotené. Pokles skutočných voľných miest podľa zón je spolu 40 773, simulátor napočítal 56 156 (+38 %).
2. Stiahnutie zóny z online predaja (pokles o stovky miest za 15 min) simulátor považuje za predaj. Najväčší
   „predaj“ je 2 614 ks za jeden beh (detský koncert, 26. 10. 13:15 UTC).

Simulované predaje La Scaly preto v analýze nepoužívame ako mieru dopytu (kapitola 8.8).

Stav opráv (6. 12. 2026): vada 1 je **opravená** – `la_scala.py` počíta `available_seats` ako súčet `avail`
cez zóny, každú zónu raz, a simulátor (v2) porovnáva iba snapshoty s rovnakou `simulation_method`, takže
prvý beh po nasadení nezapočíta rozdiel starého (nadhodnoteného) a nového počtu ako „predaj“. Vada 2
(stiahnutie zóny z predaja) **opravená nie je**: dáta zdroja nerozlišujú stiahnutie zóny od predaja.

Pozn.: funkcia `simulate_sales` v `la_scala.py` (rovnomerné rozdelenie 0…capacity, `SYNTHETIC_UNIFORM_V1`)
je pozostatok staršej verzie; Java ju nevolá a interný návod ju opisuje neaktuálne.

## 3.3 Opravy v kóde (6. 12. 2026, `simulation_method = …-v2`)

| Vada (pôvodná verzia) | Oprava | Kde |
|---|---|---|
| Intenzita nesedí s kapacitou (očakávaných 1 440 lístkov na 60 dní) | `r` sa násobí `capacity / 1440`, takže očakávaný predaj ponuky sledovanej celých 60 dní je presne `capacity`: `r(t) = (189/1440) · (1,5 − t/60) ∈ ⟨0,066; 0,197⟩` lístka/h; tvar krivky (pomer 1 : 3) ostáva | `FlightTicketSalesGenerator` |
| Kumulatívny predaj prekračuje kapacitu (anomália 2) | `sold = min(vypočítané, capacity − doteraz predané)`; „doteraz predané“ sa pri prvom výskyte `flightKey` po štarte načíta z DB (súčet `simulated_sold_tickets` riadkov v2), takže limit platí aj po reštarte | `FlightTicketSalesGenerator`, `FlightPriceServiceJPA.sumSimulatedSoldTickets` |
| `departure_time` brané ako UTC | prepočet cez `Europe/Bratislava` (všetky letiská odletu VIE, BUD, BTS, KSC sú v CET/CEST) | `FlightTicketSalesGenerator.demandAt` |
| Stotožnenie predaja so snapshotom v MQTT (anomália 4) | MQTT `schema_version 2`: pole `sold_tickets`, snapshoty s 0 predajom sa neposielajú (4.3) | `MqttFlightPublisher` |
| La Scala: nadhodnotené `available_seats`, skok pri zmene metódy | počítanie raz za zónu (`la_scala.py`); predchádzajúci snapshot sa hľadá iba medzi riadkami s rovnakou metódou v2 | `LaScalaSalesSimulator`, `LaScalaStorage` |

Ostáva (vlastnosť modelu, nie chyba kódu): stav `lastScrapedAt` je iba v RAM, po reštarte dostane prvý snapshot
0,25 h predaja; dlhé Δh (ponuka dočasne nie je najlacnejšia) dávajú naraz predaj za celú medzeru, vo v2 však
nanajvýš do kapacity. Riadky v1 a v2 sa v DWH dajú oddeliť podľa `simulation_method`; limit kapacity platí v rámci v2.
Správanie overujú testy `FlightTicketSalesGeneratorTest` a `LaScalaSalesSimulatorTest` (`mvn test`).
