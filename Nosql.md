# NoSQL databázy – poznámky a vysvetlenie k prezentácii

Poznámky sú rozdelené po slajdoch (14 slajdov). Pri každom slajde je: **čo je na slajde**, **čo povedať**, **vysvetlenie pojmov** a **možné otázky**. Na konci je slovníček a ukážkové dotazy.

---

## Slajd 1 – Titulný slajd

**Čo je na slajde:** názov „NoSQL databázy" a štyri farebné dlaždice: Key-value, Document, Wide-column, Graph.

**Čo povedať:** „Dnes predstavím NoSQL databázy ako prvú z alternatívnych databázových technológií. Najprv si povieme, v čom sa líšia od relačných databáz a prečo vznikli, potom prejdeme štyri hlavné typy. Pri každom si povieme účel, spôsob ukladania, indexáciu, dotazovací jazyk a produkty."

---

## Slajd 2 – Relačná DB vs. NoSQL

**Čo je na slajde:** tabuľka s porovnaním v riadkoch: schéma, vzťahy, čítanie dát, škálovanie, distribúcia, konzistencia, kedy použiť. Pod tabuľkou je veta „V praxi sa kombinujú obe (polyglot persistence)."

**Čo povedať (po riadkoch):**

- **Schéma.** Relačná DB potrebuje schému vopred: najprv vytvoríš tabuľky a stĺpce, potom vkladáš dáta. NoSQL schému nepotrebuje alebo je flexibilná, každý záznam môže mať inú štruktúru.
- **Vzťahy.** Relačná DB prepája tabuľky cez JOIN a cudzie kľúče. NoSQL JOIN zvyčajne nemá, súvisiace dáta sa ukladajú pokope (napr. adresa vnorená v dokumente).
- **Čítanie dát.** V relačnej DB môžeš filtrovať podľa ľubovoľného stĺpca. V NoSQL sa dáta čítajú najmä podľa kľúča. Výnimka: document databázy vedia dopytovať aj podľa polí a graph databázy podľa vzťahov.
- **Škálovanie.** Relačné DB sa škálujú skôr vertikálne (silnejší server), NoSQL horizontálne (viac uzlov).
- **Distribúcia.** NoSQL rozdeľuje dáta medzi uzly (sharding) a kopíruje ich (replikácia). Podľa CAP teorému si pri výpadku siete vyberá medzi konzistenciou (CP) a dostupnosťou (AP).
- **Konzistencia.** Relačné DB sú ACID, mnohé NoSQL sú BASE.
- **Kedy použiť.** Relačná DB pre transakcie, JOIN dopyty a stabilnú schému. NoSQL pre veľký objem dát a flexibilnú schému.

**Vysvetlenie vety pod tabuľkou (polyglot persistence):** v jednej aplikácii sa nepoužíva len jedna databáza. Každá časť systému dostane databázu, ktorá sa na ňu hodí najlepšie. Príklad e-shopu: PostgreSQL pre objednávky a platby (potrebuje ACID), Redis pre cache a sessions, MongoDB pre katalóg produktov, Neo4j pre odporúčania. Veta tam je preto, aby bolo jasné, že NoSQL nie je náhrada relačnej DB, ale doplnok. Ak ti nesedí, dá sa zmazať a povedať to len ústne.

**Vysvetlenie pojmov:**

- **Vertikálne škálovanie (scale up):** posilníš jeden server (CPU, RAM, disky). Je to jednoduché, ale drahé a má strop.
- **Horizontálne škálovanie (scale out):** pridáš ďalšie lacné servery a dáta aj záťaž sa rozdelia medzi ne.
- **Sharding:** rozdelenie dát medzi uzly podľa kľúča (hash alebo rozsah). Rozdeľuje záťaž a objem.
- **Replikácia:** kópie tých istých dát na viacerých uzloch. Zvyšuje dostupnosť a odolnosť voči výpadku.
- **CAP teorém:** distribuovaný systém môže naraz zaručiť najviac dve z troch vlastností: Consistency (všetci vidia rovnaké dáta), Availability (systém odpovedá), Partition tolerance (funguje aj pri rozdelení siete). Keďže sieť sa rozpadnúť môže, v praxi voľba je CP alebo AP.
  - **CP:** HBase, MongoDB (v predvolenom nastavení).
  - **AP:** Cassandra, DynamoDB.
- **ACID:** Atomicity (transakcia prebehne celá alebo vôbec), Consistency (dáta spĺňajú pravidlá), Isolation (súbežné transakcie sa neovplyvňujú), Durability (potvrdené dáta prežijú výpadok). Príklad: prevod peňazí musí odpočítať aj pripočítať, inak sa celý zruší.
- **BASE:** Basically Available (systém je skoro vždy dostupný), Soft state (stav sa môže meniť aj bez nového zápisu, kým sa repliky zosynchronizujú), Eventual consistency (konzistencia nastane až nakoniec). Príklad: páčik na sociálnej sieti sa niekomu zobrazí o sekundu neskôr.
- **Schema-on-write vs. schema-on-read:** pri schema-on-write sa dáta kontrolujú voči schéme pri zápise (relačné DB), pri schema-on-read sa štruktúra interpretuje až pri čítaní.

**Možné otázky:**

- *Je NoSQL vždy rýchlejšie?* Nie. Je rýchle pre prístupový vzor, pre ktorý bolo navrhnuté. Pre ad-hoc dopyty a JOIN-y je relačná DB často lepšia.
- *Majú NoSQL databázy ACID?* Niektoré áno, napr. MongoDB podporuje ACID transakcie. Hranica nie je ostrá.
- *Dá sa relačná DB škálovať horizontálne?* Áno, cez read replicas a sharding, ale je to zložitejšie a často treba zásah do aplikácie.

---

## Slajd 3 – Prečo NoSQL?

**Čo je na slajde:** päť číslovaných bodov: objem a rýchlosť dát, polo- a neštruktúrované dáta, rýchle zmeny schémy, vysoká dostupnosť, „Not Only SQL".

**Čo povedať:** „Relačné databázy a SQL fungujú výborne pre štruktúrované dáta a silné transakcie. S nástupom webu, mobilov a IoT sa objavili tri problémy. Po prvé objem a rýchlosť: relačné DB sa škálujú hlavne vertikálne, čo je drahé a má to strop, NoSQL sa škáluje horizontálne. Po druhé rôznorodosť dát: JSON, grafy, logy a dáta zo senzorov sa zle ukladajú do pevných tabuliek. Po tretie rýchle zmeny: v agilnom vývoji sa štruktúra dát mení často. Preto NoSQL znamená ‚Not Only SQL', teda nie náhrada, ale doplnok."

**Vysvetlenie:**

- **Big Data:** veľký objem, vysoká rýchlosť a rôznorodosť dát (3V: volume, velocity, variety).
- **Polo-štruktúrované dáta:** dáta s nejakou štruktúrou, ale bez pevnej schémy, napr. JSON.
- **„Not Only SQL":** niekedy sa vykladá aj ako „non-SQL". Zmysel je ten, že ide o doplnok k relačným databázam.

**Možná otázka:** *Prečo teda stále SQL?* Pre ACID transakcie, referenčnú integritu, zložité JOIN dopyty a zrelý ekosystém. Banky, účtovníctvo a ERP zostávajú relačné.

---

## Slajd 4 – Kategorizácia podľa typov dát

**Čo je na slajde:** tabuľka štyroch typov s dátovým modelom, typickým použitím a produktmi.

| Typ | Dátový model | Typické použitie | Produkty |
|---|---|---|---|
| Key-value | kľúč → nepriehľadná hodnota | cache, sessions, košík | Redis, DynamoDB, Riak |
| Document | JSON/BSON dokumenty v kolekciách | katalógy, CMS, profily | MongoDB, CouchDB, Couchbase |
| Wide-column | riadok → rodiny stĺpcov | IoT, logy, veľké objemy zápisov | Cassandra, HBase, Bigtable |
| Graph | uzly + hrany + vlastnosti | sociálne siete, odporúčania, podvody | Neo4j, JanusGraph, Neptune |

**Čo povedať:** „Toto je hlavná kategorizácia podľa typu dát, ktorú osnova vyžaduje. Pozor, názov nie vždy prezradí typ dát. Prvé tri typy sa nazývajú agregátovo orientované, lebo pracujú s celými záznamami. Graph je výnimka, lebo sa sústredí na vzťahy."

**Vysvetlenie:** „nepriehľadná hodnota" znamená, že key-value databáza nevie, čo je vnútri hodnoty (je to pre ňu blob).

---

## Slajd 5 – Porovnanie štyroch typov (obrázok z MongoDB)

**Čo je na slajde:** obrázok so štyrmi stĺpcami porovnávajúcimi vlastnosti typov a tri poznámky vpravo. Text v obrázku je drobný.

**Čo povedať:** „Tento obrázok zhrnie kategorizáciu na jednom mieste. Key-value má jednoduché dvojice a vyhľadáva len podľa kľúča. Document má JSON/BSON dokumenty, bohaté dopytovanie a indexy nad poľami. Wide-column má rodiny stĺpcov a sekundárne indexy. Graph má uzly, hrany a špecializovaný grafový dopyt. Všetky štyri sa škálujú horizontálne s eventuálnou konzistenciou a majú flexibilnú schému."

**Tri poznámky vpravo:** dátový model (kľúč–hodnota, JSON dokument, rodiny stĺpcov, uzly a hrany), dotazovanie (od vyhľadávania podľa kľúča po grafový jazyk) a indexy (jednoduché, nad poľami, sekundárne, nad uzlami a hranami).

**Tip:** text v obrázku je malý, takže ho radšej prejdi slovne.

---

## Slajdy 6 – 13 – Štyri typy a ich príklady

Pri každom type sú dva slajdy: najprv rozbor v piatich riadkoch (účel, ukladanie, indexácia, dotazovanie, produkty), potom príklad z MongoDB.

### Slajd 6 – Key-value databázy

| Riadok | Obsah |
|---|---|
| Účel / dáta | jednoduché dáta prístupné podľa kľúča: cache, sessions, košíky, konfigurácie |
| Ukladanie | dvojice kľúč → hodnota (string, blob, JSON); v pamäti alebo na disku; distribuované hashom kľúča |
| Indexácia | hash tabuľka nad kľúčom; sekundárne indexy obmedzené (DynamoDB GSI/LSI) |
| Dotazovanie | GET / PUT / DELETE podľa kľúča; bez JOIN a ad-hoc dopytov (Redis príkazy, DynamoDB API, PartiQL) |
| Produkty | Redis, Amazon DynamoDB, Riak KV, Memcached, etcd |

**Čo povedať:** „Key-value je najjednoduchší model, ako obrovská distribuovaná hash mapa. Databáza hodnotu nezaujíma, berie ju ako celok. Preto je extrémne rýchla, ale dopytovať sa dá takmer len podľa kľúča. Redis je in-memory a ponúka aj dátové štruktúry ako zoznamy či množiny. DynamoDB používa partition key a voliteľný sort key."

**Vysvetlenie pojmov:**

- **Hash tabuľka:** z kľúča sa vypočíta „adresa" (hash), takže nájdenie hodnoty je veľmi rýchle bez prehľadávania.
- **In-memory:** dáta sú v RAM, preto sú odozvy v mikrosekundách.
- **TTL (time to live):** čas platnosti záznamu, po ktorom sa automaticky zmaže (typické pre sessions).
- **GSI/LSI (DynamoDB):** global/local secondary index, spôsob, ako dopytovať aj podľa iného atribútu než kľúča.
- **PartiQL:** SQL-podobný jazyk pre DynamoDB.

### Slajd 7 – Príklad key-value

**Čo je na slajde:** obrázok z MongoDB s kľúčom `user:12345` a hodnotou JSON (`name`, `email`, `designation`) a tri poznámky: kľúč je jedinečný identifikátor, hodnota môže byť JSON/text/číslo a databáza ju berie ako celok, hľadá sa len podľa kľúča.

**Čo povedať:** „Pod kľúčom user:12345 je uložený celý JSON, ale databáza ho nerozoberá. Ak sa chcem opýtať, ktorí používatelia sú softvéroví vývojári, key-value databáza mi nepomôže, lebo hľadať môžem len podľa kľúča."

### Slajd 8 – Document databázy

| Riadok | Obsah |
|---|---|
| Účel / dáta | polo-štruktúrované dáta s premenlivou schémou: katalógy, profily, CMS, obsah aplikácií |
| Ukladanie | JSON/BSON dokumenty v kolekciách, vnorené objekty a polia, často denormalizované |
| Indexácia | B-strom indexy nad poľami: jednoduché, zložené, multikey (polia), textové, geopriestorové, TTL |
| Dotazovanie | MongoDB MQL a aggregation pipeline; CouchDB cez HTTP/REST a MapReduce pohľady; Couchbase SQL++ |
| Produkty | MongoDB, CouchDB, Couchbase, Firestore, Amazon DocumentDB |

**Čo povedať:** „Dáta sú samoopisné dokumenty vo formáte JSON alebo BSON, zoskupené v kolekciách. Dokumenty v jednej kolekcii môžu mať rôznu štruktúru. Na rozdiel od key-value vidí databáza do obsahu, takže vie indexovať a filtrovať podľa polí."

**Vysvetlenie pojmov:**

- **BSON:** binárna verzia JSON-u, ktorú používa MongoDB (rýchlejšia a s viac dátovými typmi).
- **Kolekcia:** zhruba ako tabuľka, ale bez pevnej schémy. Dokument zhruba zodpovedá riadku.
- **Denormalizované:** súvisiace dáta sú uložené v jednom dokumente namiesto rozdelenia do tabuliek.
- **B-strom index:** vyvážený strom, ktorý umožní rýchlo nájsť záznam podľa hodnoty poľa.
- **Multikey index:** index nad poľom, kde sa indexuje každý prvok poľa zvlášť.
- **Aggregation pipeline:** reťaz krokov (filtruj, zoskup, zoraď...), ktorými sa dáta spracujú v MongoDB.

### Slajd 9 – Príklad document

**Čo je na slajde:** obrázok JSON dokumentu (`_id`, `name`, `email`, vnorený `address`, pole `hobbies`) a tri poznámky: address je vnorený objekt (žiadny JOIN), hobbies je pole hodnôt priamo v dokumente, `_id` je jedinečný identifikátor.

**Čo povedať:** „Všetko o používateľovi je v jednom dokumente. Adresa je vnorený objekt a záľuby sú pole, takže netreba JOIN na ďalšie tabuľky. Iný dokument v tej istej kolekcii môže mať iné polia."

### Slajd 10 – Wide-column databázy

| Riadok | Obsah |
|---|---|
| Účel / dáta | obrovské objemy dát s vysokou záťažou zápisu: IoT, logy, udalosti, časové rady |
| Ukladanie | riadky s dynamickými stĺpcami v rodinách; LSM strom (commit log → memtable → SSTable); partition key + clustering key |
| Indexácia | primárny kľúč určuje distribúciu a poradie; sekundárne indexy (SAI) a materializované pohľady s obmedzeniami |
| Dotazovanie | CQL (SQL-podobný) v Cassandre; HBase cez API / Scan podľa row key |
| Produkty | Apache Cassandra, Apache HBase, ScyllaDB, Google Bigtable |

**Čo povedať:** „Wide-column je inšpirovaný Google Bigtable. Dáta sú riadky identifikované kľúčom, stĺpce sa zoskupujú do rodín a každý riadok môže mať iné stĺpce. Pozor, nejde o stĺpcové analytické databázy! Cassandra zapisuje cez commit log a memtable do SSTable súborov, preto je zápis veľmi rýchly."

**Vysvetlenie pojmov:**

- **LSM strom (Log-Structured Merge tree):** zápisy idú najprv do pamäte (memtable) a do logu (commit log), potom sa v dávkach zapíšu na disk ako nemenné súbory (SSTable), ktoré sa neskôr zlučujú. Preto sú zápisy veľmi rýchle.
- **Commit log:** súbor, kam sa zápis okamžite zaznamená kvôli odolnosti voči výpadku.
- **Memtable:** zapisovacia štruktúra v pamäti. **SSTable:** nemenný zoradený súbor na disku.
- **Partition key:** určuje, na ktorom uzle dáta ležia. **Clustering key:** usporiada riadky v rámci partície.
- **Rodina stĺpcov (column family):** skupina súvisiacich stĺpcov, ktoré sa ukladajú spolu.
- **Riedke dáta:** dáta, kde veľa buniek chýba. Chýbajúce hodnoty sa neukladajú, takže nezaberajú miesto.
- **Materializovaný pohľad:** predpočítaná kópia dát v inom usporiadaní kvôli iným dopytom.
- **Rozdiel oproti analytickým stĺpcovým DB:** tie ukladajú dáta po stĺpcoch pre rýchle agregácie, wide-column je skôr distribuované úložisko riadkov s flexibilnými stĺpcami.

### Slajd 11 – Príklad wide-column

**Čo je na slajde:** obrázok tabuľky (`name`, `id`, `email`, `dob`, `city`), v ktorej prvý riadok nemá `dob` a druhý nemá `city`, a karta: riadky majú rôzne vyplnené stĺpce, chýbajúce hodnoty sa neukladajú.

**Čo povedať:** „Na prvý pohľad je to tabuľka, ale rozdiel oproti relačnej databáze je v tom, že každý riadok môže mať vyplnené iné stĺpce. Prázdne hodnoty sa neukladajú, preto je to dobré pre riedke dáta."

**Poznámka:** obrázok len ilustruje, ako sa dáta javia používateľovi. Fyzicky ich Cassandra ukladá v SSTable súboroch rozdelených podľa partition key.

### Slajd 12 – Graph databázy

| Riadok | Obsah |
|---|---|
| Účel / dáta | silne prepojené dáta, kde sú dôležité vzťahy: sociálne siete, odporúčania, podvody, znalostné grafy |
| Ukladanie | property graph: uzly, hrany so smerom a typom, vlastnosti; index-free adjacency; alternatívne RDF trojice |
| Indexácia | indexy nad vlastnosťami uzlov a hrán (B-strom, textové) na nájdenie štartovacieho uzla; prechod hranami je priamy |
| Dotazovanie | Cypher (Neo4j), Gremlin (TinkerPop), SPARQL (RDF), GQL štandard |
| Produkty | Neo4j, JanusGraph, Amazon Neptune, ArangoDB (multi-model) |

**Čo povedať:** „Dáta sú uzly, hrany a ich vlastnosti. Hlavná výhoda je prechádzanie vzťahov bez JOIN-ov. Neo4j používa index-free adjacency: uzol má priamy odkaz na susedov, takže rýchlosť dopytu závisí od veľkosti prehľadávaného podgrafu, nie od celej databázy."

**Vysvetlenie pojmov:**

- **Property graph:** graf, v ktorom uzly aj hrany môžu mať vlastnosti (napr. uzol Person s `name`, hrana FOLLOWS s dátumom).
- **Index-free adjacency:** uzly si ukladajú priame odkazy na susedné uzly, takže prechod po hrane nepotrebuje hľadať v indexe.
- **RDF trojice:** model subjekt–predikát–objekt, dopytuje sa jazykom SPARQL.
- **Cypher:** deklaratívny dopytovací jazyk Neo4j, ktorý vzor v grafe opisuje „ASCII-artom" ako `(a)-[:VZŤAH]->(b)`.
- **Gremlin:** jazyk na prechádzanie grafu (Apache TinkerPop).
- **Multi-model:** databáza, ktorá podporuje viac dátových modelov naraz (ArangoDB, Azure Cosmos DB).

### Slajd 13 – Príklad graph

**Čo je na slajde:** obrázok sociálnej siete s uzlami User a Post, hranami follows a likes a vlastnosťami uzlov. Tri poznámky: uzly majú vlastnosti, hrany majú smer a typ, dopyt prechádza hrany.

**Čo povedať:** „Uzly sú používatelia a príspevky a majú vlastnosti, napríklad user_name, email a content. Hrany sú vzťahy follows a likes, majú smer a typ. Dopyt by sa pýtal napríklad na príspevky, ktoré lajkujú ľudia, ktorých daný používateľ sleduje. V relačnej databáze by to boli dva JOIN-y, tu je to prechod po hranách."

---

## Slajd 14 – Zdroje

AWS „What is NoSQL?", IBM „What is a NoSQL database?" a MongoDB „What is NoSQL? NoSQL Databases Explained". Všetko sú zdroje od dodávateľov, takže pri produktoch zdôrazňujú vlastné služby. Obrázky v príkladoch sú z MongoDB. Pre skúšku je vhodné doplniť ich učebnicou z osnovy.

---

## Ukážkové dotazy (nie sú na slajdoch, hodia sa na skúšku)

Dotazy zodpovedajú dátam z obrázkov v príkladoch.

**Redis (key-value)**

```
SET user:12345 '{"name":"foo bar","email":"foo@bar.com"}'
GET user:12345
```

**MongoDB MQL (document)**

```
db.users.find({ "address.city": "some city" })
db.users.createIndex({ email: 1 })      // B-strom index
```

**Cassandra CQL (wide-column)**

```
CREATE TABLE users (
  id int PRIMARY KEY,
  name text, email text,
  dob text, city text
);

SELECT name, email FROM users WHERE id = 12345;
```

**Neo4j Cypher (graph)**

```
MATCH (:User {user_name: "jana"})-[:FOLLOWS]->(:User)-[:LIKES]->(p:Post)
RETURN p.content
```

---

## Rýchle zhrnutie na zopakovanie

- **Čo je NoSQL:** rodina databáz s flexibilnou schémou, horizontálnym škálovaním a rôznymi dátovými modelmi. Nie je to náhrada SQL, ale doplnok.
- **Štyri hlavné typy:** key-value, document, wide-column, graph.
- **Cena za škálovateľnosť:** slabšia konzistencia (BASE, CAP) a menej JOIN-ov.
- **Výber:** podľa dát a dopytov, nie podľa trendu. V praxi sa kombinujú (polyglot persistence).