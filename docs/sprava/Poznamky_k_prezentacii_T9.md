# Poznámky k technickej prezentácii – Tím 9

**Prezentácia:** `docs/sprava/Prezentacia_T9.pptx` (12 slajdov)  
**Cieľový čas:** ~10 minút (tempo ≈ 130 slov/min)  
**Tím 9:** Milan Mičieta · Lucia Michaleková · Kristián Mikolaj  
**Dátum obhajoby:** 7. 12. 2026

> **Tip k prednesu:** Časové značky pri každom slajde slúžia ako orientačné tempo. Ak sa niekto zdrží na zbere (slajdy 3–5), dá sa mierne skrátiť slajd 9 alebo 10. Kľúčové čísla sú zvýraznené **tučne**, aby sa dali rýchlo zachytiť pohľadom.

---

## Prehľad časovania

| Slajd | Téma | Čas | Trvanie |
|---:|---|---|---:|
| 1 | Titulná strana | 0:00 – 0:25 | 25 s |
| 2 | Doména a zdroje dát | 0:25 – 1:15 | 50 s |
| 3 | Zber leteniek | 1:15 – 2:00 | 45 s |
| 4 | Zber Teatro alla Scala | 2:00 – 2:50 | 50 s |
| 5 | Generátory predaja a poskytovanie dát | 2:50 – 3:45 | 55 s |
| 6 | Dáta od ostatných tímov (skupiny 1, 2, 6) | 3:45 – 4:45 | 60 s |
| 7 | Data lake | 4:45 – 5:40 | 55 s |
| 8 | STAR schéma a ETL v SQL | 5:40 – 6:40 | 60 s |
| 9 | Analýza: 7. 12. vs. 5. 12. naprieč tímami | 6:40 – 7:25 | 45 s |
| 10 | Analýza: cena pred odletom vs. termíny predstavení | 7:25 – 8:15 | 50 s |
| 11 | Plán vykonania dotazu (EXPLAIN ANALYZE) | 8:15 – 9:15 | 60 s |
| 12 | Závery a otvorené body | 9:15 – 10:00 | 45 s |

---

## Slajd 1 – Titulná strana *(0:00 – 0:25 · 25 s)*

Dobrý deň, sme Tím 9 a v našom zadaní sme postavili kompletný dátový pipeline pre doménu **cien jednosmerných leteniek do Milána** a **vstupeniek do Teatro alla Scala**. Celú prácu spája jedna konkrétna biznis otázka: *kedy, odkiaľ a u koho je najvýhodnejšie letieť na slávnostné otvorenie sezóny La Scaly – Primu della Scala 7. decembra?* Prejdeme si celú cestu dát od zberu a generátorov cez výmenu s inými tímami a data lake až po dátový sklad, analytické dotazy a optimalizáciu plánu dotazu.

---

## Slajd 2 – Doména a zdroje dát *(0:25 – 1:15 · 50 s)*

Všetky výsledky v správe aj prezentácii stoja na reálne nazbieraných dátach. Za päť týždňov, od **6. októbra do 11. novembra**, sme nazbierali **351 913** cenových snapshotov priamych leteniek na piatich trasách z Viedne, Budapešti a Bratislavy do Milána – z agregátora **Kiwi.com** (229 tisíc riadkov) a priamo od dopravcu **Ryanair** (122 tisíc riadkov).

K tomu máme **134 882** snapshotov ponuky **Teatro alla Scala** za 92 predstavení, referenčné kurzy **ECB** na prepočet maďarských forintov z Ryanairu na eurá a dáta od **všetkých troch cudzích skupín** – skupiny 6, skupiny 1 aj skupiny 2, od ktorej sme 6. decembra získali prístup k 30-dňovej histórii s **8 410** balíkmi letenka + vstupenka.

---

## Slajd 3 – Zber leteniek *(1:15 – 2:00 · 45 s)*

Zber leteniek riadi Java Spring Boot pomocou plánovačov, ktoré spúšťajú Python skripty s Playwrightom. Pri Kiwi zachytávame priamo GraphQL odpovede prehliadača, pri Ryanairi voláme ich availability API v4. Vždy ukladáme iba najlacnejšiu priamu ponuku pre danú trasu, deň odletu a beh scrapera do append-only tabuľky v Postgrese – staré ceny nikdy neprepisujeme.

Pri overení reálnych dát sme narazili na dve dôležité veci. Po prvé, kadencia nebola rovnomerná: do 13. októbra bežal lokálny profil zhruba štyrikrát za hodinu, potom produkčný raz za hodinu, pričom 14. októbra nastal 7-hodinový výpadok servera. Preto v analýzach vážime po dňoch. Po druhé, samotný zdroj má anomálie – Ryanair pre Budapešť vracia ceny v HUF a názov mesta s medzerou na konci (`"Budapest "`), čo čistíme až v ETL.

---

## Slajd 4 – Teatro alla Scala *(2:00 – 2:50 · 50 s)*

Pri La Scale bežal scraper každých 15 minút – z **2 044 behov** má **98,5 %** interval 15 ± 1 minútu a jediný výpadok 14. októbra sa zhoduje s letenkami, takže stál celý server.

Detailná kontrola nad surovým JSON feedom odhalila dve chyby zberu. Pole `available_seats` zo zdroja nadhodnocuje voľné miesta o **33 %**, pretože rovnaké sedadlo započítava zvlášť za každú cenovú tarifu. V stagingu preto rozparsujeme JSON po zónach a počítame každú zónu raz. Druhým zistením bolo, že simulátor vygeneroval 56 156 predaných lístkov, ale len **47 %** z nich zodpovedá reálnemu poklesu voľných miest – zvyšok vznikol pri stiahnutí celej zóny z predaja.

Z hľadiska príbehu je kľúčový graf vľavo dole: 7 z 11 sledovaných predstavení je vypredaných už týždeň vopred, december je cenovo viac ako dvojnásobný oproti októbru a samotná premiéra *Otella* 7. decembra bola vypredaná v **81 %** všetkých snapshotov.

---

## Slajd 5 – Generátory predaja a poskytovanie dát *(2:50 – 3:45 · 55 s)*

Keďže ani letecké spoločnosti, ani La Scala nezverejňujú reálny počet predaných lístkov, dopĺňame dáta deterministickým generátorom. Rýchlosť predaja rastie lineárne s blížiacim sa odletom od 0,5 po 1,5 lístka za hodinu a náhodná zložka je odvodená z pevného seedu a hashu letu. Pri nezávislej reprodukcii v Pythone sme dosiahli zhodu v **99,45 %** riadkov a tabuľka vľavo ukazuje, že pozorované priemery presne sedia na teóriu.

Audit pôvodnej verzie **v1**, ktorou vznikli historické dáta, však ukázal štyri chyby: kapacita 189 miest sa v generátore reálne nevynucovala, MQTT posielalo 1 správu za každý snapshot aj pri 0 predaných kusoch, ceny z Budapešti išli do MQTT v HUF označené ako `price_eur` a RabbitMQ nemalo unikátne `event_id`. Všetky štyri chyby sme 6. decembra opravili v kóde do verzie **v2** a pokryli 16 unit testami. Pre historické dáta v DWH chyby koriguje ETL vrstva.

---

## Slajd 6 – Dáta od ostatných tímov *(3:45 – 4:45 · 60 s)*

Pre dáta ostatných tímov sme napísali at-least-once prijímače s deduplikáciou podľa `event_id`, ktoré zapisujú kurzor až po uložení správy na disk. Pri behu na Windows sme pritom odhalili a opravili chybu v `os.replace`, ktorá bez retry zabila SSE vlákno.

Kvalitu všetkých troch tímov hodnotíme jednotnou maticou **10 kritérií (K1–K10)** so stupnicou 0, 1, 2 a váhami, pričom za tím vždy rozhoduje jeho horší stream:
- **Skupina 2** získala najviac – **85 bodov**. Má najčistejšie a perfektne previazané dáta: všetkých **8 410** leteniek do Mníchova má spárovanú vstupenku do Bayerische Staatsoper cez `bundle_id`, všetko v eurách a bez výpadkov. Jej slabinou je len 30-dňová história a umelý rozvrh 6:00–18:00.
- **Skupina 6** získala **80 bodov** – má najbohatšiu schému aj kompletnú replayovateľnú históriu (**112 662** udalostí), body stratila najmä za 73-hodinový výpadok začiatkom novembra.
- **Skupina 1** skončila tretia s **52,5 bodu** (**32 492** záznamov) – dáta sú síce súvislé, ale chýba mena, počet kusov aj dokumentácia a heslá boli natvrdo v kóde.

Pri rovnakých váhach majú skupiny 2 a 6 zhodne 80 bodov, skupina 1 má 45. Na sezónnu analýzu je teda najlepšia skupina 6, kým skupina 2 umožňuje unikátnu drill-across analýzu balíkov.

---

## Slajd 7 – Data lake *(4:45 – 5:40 · 55 s)*

Všetky vlastné aj cudzie zdroje najprv tečú do nášho súborového data lake-u, ktorý spravuje skript `scripts/datalake.py` len nad štandardnou knižnicou Pythonu. Oddelili sme meniteľnú **landing** zónu, kam zapisujú prijímače a ukladajú svoje kurzory, od **nemennej raw zóny**, ktorá je particionovaná v štýle Hive podľa UTC dňa udalosti (`dt=YYYY-MM-DD`).

Každý part-súbor v raw je bajtovo zhodný so vstupom, je read-only a má vedľa seba JSON manifest so SHA-256, profilom schémy a lineage späť na konkrétne čísla riadkov v landing súbore. Dnes držíme **648 816 záznamov** v **9 datasetoch**, **248 part-súboroch** s objemom **923 MB**.

Ingest je inkrementálny cez bajtové offsety a idempotentný: opakovaný beh nepridá nič a skončí za 0,6 sekundy. Počas prvého behu sme bez konfliktu odfiltrovali **88 199** duplicít z druhého behu skupiny 6 a presne **1** useknutý riadok z exportu La Scaly skončil v karanténe. Príkaz `verify` potvrdil **0 chýb** na všetkých 248 súboroch a skript `replay_from_lake.sh` overil, že celý staging aj DWH vieme z raw zóny kedykoľvek nanovo postaviť s identickými číslami.

---

## Slajd 8 – STAR schéma a ETL v SQL *(5:40 – 6:40 · 60 s)*

Dátový sklad sme navrhli od biznisového informačného balíčka (príloha A v správe) ako tri STAR marty v Postgrese – letenky, La Scala a predaje iných tímov – ktoré zdieľajú konformné dimenzie `dim_date`, `dim_time_of_day`, `dim_location`, `dim_lead_time` a `dim_currency`. To nám umožňuje robiť drill-across dotazy naprieč martami.

Na diagrame vľavo vidíte hlavný mart leteniek – periodický snapshot, kde kľúčovou transformáciou je prepočet maďarských forintov na eurá pomocou `CROSS JOIN LATERAL` na posledný známy kurz ECB k dňu zberu. Bez tohto kroku by priemer Ryanairu z Budapešti bol vyše 10 tisíc namiesto reálnych 57 eur.

Každý full reload beží v jednej transakcii (od 37 sekúnd po 1 minútu 31 sekúnd) a priamo pred `COMMIT` spúšťa kontroly kvality v bloku `DO`. Overili sme to negatívnym testom: po vložení neznámeho mesta `'Wien'` ETL vyhodil výnimku, urobil `ROLLBACK` a faktová tabuľka ostala neporušená. Pre externý mart máme implementované a otestované aj inkrementálne načítanie, ktoré zachováva surogátne kľúče.

---

## Slajd 9 – Analýza: 7. 12. vs. 5. 12. naprieč tímami *(6:40 – 7:25 · 45 s)*

Prejdime k odpovedi na našu biznis otázku. Najprv metodický detail: pretože do 13. októbra bežal náš scraper štyrikrát za hodinu a potom len raz za hodinu, naše ceny vážime cez pohľad `v_daily`, aby mal každý deň zberu váhu 1. V spoločnom pohľade `v_all_flights_daily` potom porovnávame naše ceny leteniek do Milána s cenami leteniek ostatných tímov – Skupina 6 (Londýn, EUR), Skupina 2 (Mníchov, EUR) a oddelene Skupina 1 (bez meny `XXX`, ktorú nikdy nemiešame s eurami).

Výsledok na grafe pre prvé dva týždne decembra je veľmi zreteľný: v Miláne stojí sobota **5. decembra** len **22 eur**, pondelok **7. decembra** (Prima della Scala) vyskočí na **82 eur** (**3,7-násobok**) a vrchol je utorok **8. decembra** (**261 eur**, taliansky sviatok *Immacolata*). Čiary ostatných tímov pritom hneď dokazujú, že ide o **lokálny taliansky efekt** – Londýn (Skupina 6) v ten istý deň 8. decembra dokonca klesá na **90 eur**.

---

## Slajd 10 – Analýza: cena letenky pred odletom vs. termíny predstavení *(7:25 – 8:15 · 50 s)*

Keďže počty predajov cudzích tímov sú generované, neporovnávame objemy predajov, ale **súvislosť medzi reálnou cenou letenky pred odletom a termínmi divadelných predstavení** naprieč všetkými štyrmi tímami.

Vľavo (spoločné letiská **BTS, BUD, VIE**): na 7. decembra do Milána vychádza najlepšie **Bratislava cez Kiwi.com** (**54 eur**, min. 29 eur), kým na tých istých letiskách stoja lety Skupiny 6 do Londýna **70–134 eur** a Skupiny 2 do Mníchova **276–343 eur** (tradiční dopravcovia).

Vpravo (pohľad `v_all_qg_cena_predstavenia_predstih`) je kľúčová odpoveď na vzťah cien a divadla: **bežné predstavenie samo o sebe ceny leteniek nezvyšuje** – v Miláne je rozdiel len +0,60 eur (52,25 vs. 51,65 €), v Londýne (97,7 vs. 118,4 €) aj Mníchove (287 vs. 308 €) sú dni bez predstavenia dokonca drahšie, lebo pripadajú na sviatočné termíny mimo repertoáru. Naprieč všetkými 4 tímami cenu naozaj ťahá **predstih pred odletom** (posledný týždeň `<7 d` je o **+62 % až +112 %** drahší) a v Miláne až konkrétna kombinácia **Opery (58 €), Primy 7. 12. (82 €) a sviatku 8. 12. (261 €)**.

---

## Slajd 11 – Plán dotazu (EXPLAIN ANALYZE) *(8:15 – 9:15 · 60 s)*

Na záver technickej časti sme analyzovali plán vykonania komplexného dotazu nad piatimi tabuľkami – faktom a štyrmi dimenziami – s filtrom na december 2026.

V prvom variante **P1** bez FK indexov urobil Postgres `Seq Scan` všetkých 351 913 riadkov za **80,7 ms**. Zaujímavé bolo, že ani po pridaní FK indexov v **P2** sa plán nezmenil (76,1 ms): Postgres totiž nemá optimalizáciu *star join* a nedokáže preniesť podmienku `year = 2026 AND month = 12` z `dim_date` na faktovú tabuľku. Navyše odhadol len 2 410 riadkov namiesto skutočných 26 516 – teda 11-násobné podcenenie.

V treťom variante **P3** sme preto využili náš smart key `departure_date_key BETWEEN 20261201 AND 20261231` priamo na fakte. Odhad sa okamžite spresnil na **26 511 vs. 26 516 riadkov**, plánovač prepol na **Bitmap Index Scan**, počet načítaných stránok klesol o **22 %** a čas vykonania klesol o **35 %** na **49,7 ms**. To, že pre 7,5 % riadkov musel prečítať 79 % heap stránok, pekne vysvetľuje korelácia: tabuľka je fyzicky zoradená podľa času zberu (korelácia 1,00), nie podľa dátumu odletu (0,51).

---

## Slajd 12 – Závery *(9:15 – 10:00 · 45 s)*

Ak to zhrniem v štyroch bodoch:
1. Celý pipeline funguje end-to-end od reálneho zberu a troch cudzích tímov cez nemenný data lake až po tri STAR marty a analytiku, s overeným replayom z raw zóny.
2. Problémy s kvalitou sme riešili systematicky – pre historické dáta v ETL a pre budúci zber priamo opravou v kóde (v2 a unit testy).
3. Naša praktická odpoveď pre diváka: bežné divadelné predstavenie ceny leteniek nedvíha – rozhoduje predstih nákupu a sviatky. Na Primu 7. decembra vychádza najlepšie Bratislava cez Kiwi (~54 €), ešte výhodnejšie je priletieť už v sobotu 5. decembra Ryanairom z Budapešti (~18 €) – hoci samotný *Otello* je takmer neustále vypredaný.
4. Otvorené ostávajú štyri známe obmedzenia: chýbajúci kurz GBP v našej tabuľke ECB, len 30-dňová história skupiny 2, nerozlíšiteľnosť stiahnutia celej zóny La Scaly od predaja a absencia automatického plánovača pre ingest data lake-u.

Ďakujeme za pozornosť a radi zodpovieme vaše otázky.

---

## Očakávané otázky komisie a pripravené odpovede

### 1. Prečo ste postavili data lake len na lokálnych súboroch bez MinIO / Sparku / Parquetu?
Objem všetkých našich dát je **923 MB** (648 816 záznamov). Pre takýto objem by bol Spark alebo distribuované úložisko zbytočná réžia. Súborový lake v čistom Pythone (`scripts/datalake.py`) nám umožnil implementovať všetky kľúčové princípy produkčného data lake-u bez čiernych skriniek: oddelenie landing/raw/quarantine, nemennosť (read-only + SHA-256), Hive particionovanie `dt=YYYY-MM-DD`, katalóg s odvodenou schémou a lineage na úroveň riadku. Prechod na gzip/Parquet alebo S3/MinIO je priamočiary bez zmeny architektúry.

### 2. Prečo má skupina 2 skóre 85, ale v správe hovoríte, že na sezónnu analýzu je lepšia skupina 6 (80)?
Skóre 85 zohľadňuje váhy kritérií, kde mala kontinuita (K5) váhu 15 a skupina 6 tam dostala 0 za 73-hodinový výpadok. Pri rovnakých váhach majú obe skupiny zhodne **80 bodov**. Skupina 2 má najčistejšie a najlepšie previazané dáta (balíky `bundle_id`), ale len 31 dní histórie (od 6. 11.) a umelý rozvrh 6:00–18:00, takže nepokrýva celú sezónu od októbra. Skupina 6 má celú históriu od 10. 10. aj reálnejšie ceny.

### 3. Prečo sa `staging.flight_prices` ešte neplní z `raw/flights/flight_prices`, ale z kópie DB?
Priznávame to otvorene v kapitole 6.13. Obsah je bajtovo totožný (351 913 riadkov), raw partície máme vytvorené aj overené cez SHA-256 ako archív, ale pri samotnom stagingu sme ostali pri pôvodnej kópii tabuľky `tut.flight_prices`, aby sme zbytočne nemigrovali už hotový loader. Doplnenie `COPY FROM PROGRAM` z JSONL je rovnaký krok ako pri cudzích tímoch.

### 4. Prečo ste opravovali generátor a streamy až 6. decembra (v2), keď dáta v DWH sú z v1?
Historické dáta zo zberu 6. 10. – 11. 11. už vznikli verziou v1 a nedajú sa znova zoscrapovať. Ich chyby (HUF, medzera v názve mesta, nadhodnotené miesta v La Scale) sme preto vyčistili v ETL. Opravy v2 v Java kóde (vynútenie kapacity 189, prepočet HUF kurzom ECB pred publikovaním do MQTT, unikátne `event_id` v RabbitMQ, počítanie zón La Scaly raz) zabezpečujú, že budúci zber už bude produkovať korektné dáta, a sú pokryté 16 unit testami.

### 5. Prečo ceny skupiny 1 neprepočítavate na EUR a používate kód `XXX`?
Skupina 1 neposiela pole meny a nemá dokumentáciu. Hoci z mediánov (napr. FR 23, DE 140) možno tušiť EUR alebo GBP, v dátovom sklade by hádanie meny bez potvrdenia mohlo skresliť agregácie. Preto im priraďujeme štandardný ISO 4217 kód `XXX` (neznáma mena) a v analytických pohľadoch ich nikdy nemiešame do jedného priemeru s EUR.

### 6. Aké typy SCD (Slowly Changing Dimensions) ste použili a prečo?
- **SCD 0** pre statické dimenzie (`dim_date`, `dim_time_of_day`, `dim_lead_time`, `dim_currency`) – ich atribúty sa nemenia.
- **SCD 1** pre `dim_source`, `dim_team`, `dim_airline`, `dim_location` a `dim_ext_performance` – pri oprave názvu (napr. 3 predstavenia skupiny 2, kde sa zmenil dirigent) chceme aktuálny názov.
- **SCD 2** pre `dim_performance` v marte La Scala (ukladá `valid_from`, `valid_to`, `is_current`), aby sme zachovali históriu prípadných zmien atribútov predstavenia.

### 7. Prečo mal v P3 dotaz vyšší odhadovaný *cost* (11 807) než P1 (9 597), ale bežal o 35 % rýchlejšie?
Pretože v P1 plánovač drasticky podcenil selektivitu (odhadol 2 410 riadkov namiesto 26 516), takže podcenil aj cenu následného `Hash Joinu` a `Sortu`. V P3 bol odhad takmer presný (26 511 vs. 26 516), takže vyšší *cost* v P3 bol v skutočnosti len realistickejší, nie horší – a reálny čas klesol z 80,7 ms na 49,7 ms.
