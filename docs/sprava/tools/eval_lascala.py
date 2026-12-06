#!/usr/bin/env python3
"""Profil dát La Scala z CSV exportu produkčnej tabuľky lascala (issue #4, #11).

Vstup: datalake/landing/lascala/lascala.csv (export tabuľky lascala, NULL = literál NULL, ~685 MB, mimo Gitu).
Súbor sa číta prúdovo (csv modul), z raw_source sa rozbalí iba XML evpTicketPrices
(zóny × tarify v centoch) a niekoľko polí feedu. Neúplný posledný riadok sa preskočí.

Použitie: python docs/sprava/tools/eval_lascala.py [cesta_k_csv]
Výstup:   metriky na stdout (Markdown), podklad pre kapitolu 2.3 – 2.6.
"""
import csv
import json
import statistics as st
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

csv.field_size_limit(10 ** 9)
args = sys.argv[1:]
SRC = Path(args[0]) if args else Path("datalake/landing/lascala/lascala.csv")
UTC = timezone.utc


def ts(value):
    value = value.strip()
    if len(value) > 3 and value[-3] in "+-" and value[-2:].isdigit():  # '+02' -> '+02:00'
        value += ":00"
    return datetime.fromisoformat(value)


def num(value):
    return None if value in ("NULL", "") else float(value)


def price_range(zones, open_only):
    """(min, max) v EUR cez tarify všetkých zón alebo iba zón s voľným miestom."""
    p = [int(t.get("price")) / 100 for z in zones if not open_only or int(z.get("avail") or 0) > 0
         for t in z.findall("price")]
    return (min(p), max(p)) if p else (None, None)


def load():
    rows, broken = [], 0
    with SRC.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            try:
                raw = json.loads(r["raw_source"])
                zones = ET.fromstring("<p>" + (raw.get("evpTicketPrices") or "") + "</p>").findall("zone")
            except (json.JSONDecodeError, ET.ParseError, TypeError):
                broken += 1
                continue
            rows.append({
                "event_id": r["event_id"], "title": r["title"], "category": r["category"],
                "sa": ts(r["scraped_at"]), "st": ts(r["starts_at"]), "source_url": r["source_url"],
                "min": num(r["min_price"]), "max": num(r["max_price"]), "seats": int(r["available_seats"]),
                "seats_zone": sum(int(z.get("avail") or 0) for z in zones),
                "seats_x_tariffs": sum(int(z.get("avail") or 0) * len(z.findall("price")) for z in zones),
                "xml_all": price_range(zones, False), "xml_open": price_range(zones, True),
                "sim_sold": int(r["simulated_sold_tickets"]), "sim_price": num(r["simulated_sold_price"]),
                "status": r["sold_tickets_status"], "sold": r["sold_tickets"], "method": r["simulation_method"],
                "capacity": r["simulation_capacity"], "currency": r["currency"],
            })
    return rows, broken


def fmt(x, d=0):
    s = f"{x:,.{d}f}".replace(",", " ").replace(".", ",")
    return s


rows, broken = load()
runs = Counter(r["sa"] for r in rows)
rs = sorted(runs)
print(f"## Rozsah\n\nriadkov: {fmt(len(rows))} (+{broken} neúplný), behov: {fmt(len(rs))}, "
      f"zber {rs[0].astimezone(UTC):%d. %m. %H:%M} – {rs[-1].astimezone(UTC):%d. %m. %Y %H:%M} UTC")
print(f"predstavení na beh: min {min(runs.values())}, medián {st.median(runs.values())}, max {max(runs.values())}")

# --- interval zberu
gaps = [(rs[i] - rs[i - 1]).total_seconds() / 60 for i in range(1, len(rs))]
print(f"\n## Interval\n\nmedián medzery {st.median(gaps):.2f} min, podiel 15 min ± 1: "
      f"{sum(1 for g in gaps if 14 <= g <= 16) / len(gaps):.1%}")
for i, g in enumerate(gaps):
    if g > 60:
        print(f"- výpadok {rs[i].astimezone(UTC):%d. %m. %H:%M} – {rs[i + 1].astimezone(UTC):%d. %m. %H:%M} UTC ({g / 60:.1f} h)")
minutes = Counter(r.minute for r in rs)
print("minúty behov:", dict(minutes.most_common(8)))
default_cron = [r for r in rs if r.minute in (5, 20, 35, 50)]
quarter = [r for r in rs if r.minute in (0, 15, 30, 45)]
print(f"cron 5,20,35,50 (default v kóde): {len(default_cron)} behov, "
      f"{default_cron[0].astimezone(UTC):%d. %m. %H:%M} – {default_cron[-1].astimezone(UTC):%d. %m. %H:%M} UTC")
print(f"cron */15 (prod): {len(quarter)} behov od {quarter[0].astimezone(UTC):%d. %m. %H:%M} UTC")
print(f"ostatné (štart aplikácie, ručné): {len(rs) - len(default_cron) - len(quarter)}")
for url in sorted({r["source_url"] for r in rows}):
    t = [r["sa"] for r in rows if r["source_url"] == url]
    print(f"- {url[-40:]}: {fmt(len(t))} riadkov, {min(t).astimezone(UTC):%d. %m. %H:%M} – {max(t).astimezone(UTC):%d. %m. %H:%M}")

# --- predstavenia
ev = defaultdict(list)
for r in rows:
    ev[r["event_id"]].append(r)
for lst in ev.values():
    lst.sort(key=lambda r: r["sa"])
last_complete = rs[-2] if runs[rs[-1]] < runs[rs[-2]] else rs[-1]
print(f"\n## Predstavenia\n\nevent_id: {len(ev)}, titulov: {len({r['title'] for r in rows})}, "
      f"začiatky {min(r['st'] for r in rows):%d. %m. %Y} – {max(r['st'] for r in rows):%d. %m. %Y}")
print(f"v prvom behu: {sum(1 for x in ev.values() if x[0]['sa'] == rs[0])}, pribudli neskôr: "
      f"{sum(1 for x in ev.values() if x[0]['sa'] > rs[0])}, skončili začiatkom predstavenia: "
      f"{sum(1 for x in ev.values() if x[-1]['sa'] < last_complete)}")
gone = [e for e, x in ev.items() if x[-1]["sa"] < last_complete and x[-1]["sa"] < x[-1]["st"] - timedelta(hours=2)]
print(f"zmizli pred začiatkom: {len(gone)}; posledný úplný beh {last_complete.astimezone(UTC):%d. %m. %H:%M} UTC "
      f"(posledný beh v exporte má {runs[rs[-1]]} riadkov)")
snaps = [len(x) for x in ev.values()]
print(f"snapshotov na predstavenie: min {min(snaps)}, medián {st.median(snaps)}, max {max(snaps)}")
print("\n| Kategória | Predstavení | Riadkov |\n|---|---|---|")
cat_ev = Counter(x[-1]["category"] for x in ev.values())
cat_rows = Counter(r["category"] for r in rows)
for c, n in cat_ev.most_common():
    print(f"| {c} | {n} | {fmt(cat_rows[c])} |")
print("\nzačiatky podľa mesiaca:", sorted(Counter(x[-1]["st"].strftime("%Y-%m") for x in ev.values()).items()))

# --- ceny (posledný snapshot s cenou)
last_priced = {e: [r for r in x if r["min"] is not None][-1] for e, x in ev.items() if any(r["min"] is not None for r in x)}
print("\n## Ceny (posledný snapshot s cenou)\n\n| Kategória | Predstavení | Ø min | Ø max | najvyššia max |\n|---|---|---|---|---|")
by_cat = defaultdict(list)
for r in last_priced.values():
    by_cat[r["category"]].append(r)
for c, lst in sorted(by_cat.items(), key=lambda kv: -len(kv[1])):
    print(f"| {c} | {len(lst)} | {fmt(st.mean(r['min'] for r in lst), 2)} | {fmt(st.mean(r['max'] for r in lst), 2)} "
          f"| {fmt(max(r['max'] for r in lst), 2)} |")
null_price = [r for r in rows if r["min"] is None]
print(f"\nmin/max NULL: {fmt(len(null_price))} riadkov, behy {min(r['sa'] for r in null_price).astimezone(UTC):%d. %m. %H:%M} – "
      f"{max(r['sa'] for r in null_price).astimezone(UTC):%d. %m. %H:%M} UTC ({len({r['sa'] for r in null_price})} behov)")
priced_rows = [r for r in rows if r["min"] is not None]
print(f"min/max = rozpätie všetkých taríf v XML: {sum(1 for r in priced_rows if (r['min'], r['max']) == r['xml_all']) / len(priced_rows):.1%}; "
      f"= rozpätie iba zón s voľným miestom: {sum(1 for r in priced_rows if (r['min'], r['max']) == r['xml_open']) / len(priced_rows):.1%}")
changes = [(e, x[-1]["title"]) for e, x in ev.items()
           if len({(r["min"], r["max"]) for r in x if r["min"] is not None}) > 1]
print(f"predstavení so zmenou cenového rozpätia: {len(changes)}:", [t for _, t in changes])
print(f"zmena starts_at: {[e for e, x in ev.items() if len({r['st'] for r in x}) > 1]}")

# --- dostupnosť
print("\n## Dostupnosť")
eq_zone = sum(1 for r in rows if r["seats"] == r["seats_zone"])
eq_tar = sum(1 for r in rows if r["seats"] == r["seats_x_tariffs"])
print(f"available_seats = Σ zóna.avail: {eq_zone / len(rows):.1%}; = Σ zóna.avail × počet taríf: {eq_tar / len(rows):.2%}")
ratio = sum(r["seats"] for r in rows) / max(1, sum(r["seats_zone"] for r in rows))
print(f"Σ available_seats / Σ miest podľa zón: {ratio:.2f}")
print(f"riadkov vypredaných (0 miest): {fmt(sum(1 for r in rows if r['seats_zone'] == 0))}; predstavení vypredaných "
      f"pri poslednom pozorovaní: {sum(1 for x in ev.values() if x[-1]['seats_zone'] == 0)}; "
      f"vypredaných počas celého zberu: {sum(1 for x in ev.values() if all(r['seats_zone'] == 0 for r in x))}")
inc = sum(1 for x in ev.values() for i in range(1, len(x)) if x[i]["seats"] > x[i - 1]["seats"])
dec = sum(1 for x in ev.values() for i in range(1, len(x)) if x[i]["seats"] < x[i - 1]["seats"])
big = sum(1 for x in ev.values() for i in range(1, len(x)) if x[i - 1]["seats_zone"] - x[i]["seats_zone"] > 300)
print(f"zmien dostupnosti: pokles {fmt(dec)}, nárast (vrátenie / uvoľnenie zóny) {fmt(inc)}, poklesov > 300 miest za 15 min: {big}")

# --- simulácia a kvalita
print("\n## Simulovaný predaj a kvalita")
print("status:", Counter(r["status"] for r in rows), "sold_tickets NULL:", sum(1 for r in rows if r["sold"] == "NULL"))
print("metóda:", Counter(r["method"] for r in rows), "kapacita:", Counter(r["capacity"] for r in rows))
sold = sum(r["sim_sold"] for r in rows)
priced = [r for r in rows if r["sim_price"] is not None]
print(f"Σ simulated_sold_tickets {fmt(sold)} v {fmt(sum(1 for r in rows if r['sim_sold'] > 0))} riadkoch; "
      f"bez ceny (NULL) {fmt(sum(r['sim_sold'] for r in rows if r['sim_sold'] and r['sim_price'] is None))} ks; "
      f"Ø cena {fmt(st.mean(r['sim_price'] for r in priced), 2)}; tržba {fmt(sum(r['sim_sold'] * r['sim_price'] for r in priced), 0)} EUR")
mism = sum(1 for x in ev.values() for i, r in enumerate(x)
           if r["sim_sold"] != (0 if i == 0 else max(0, x[i - 1]["seats"] - r["seats"])))
real = sum(max(0, x[i - 1]["seats_zone"] - x[i]["seats_zone"]) for x in ev.values() for i in range(1, len(x)))
print(f"simulátor = max(0, prev − cur): odchýlok {mism}; Σ poklesov podľa zón {fmt(real)} (simulátor {fmt(sold)})")
print(f"duplicity (event_id, scraped_at): {len(rows) - len({(r['event_id'], r['sa']) for r in rows})}; "
      f"max < min: {sum(1 for r in rows if r['min'] is not None and r['max'] < r['min'])}; "
      f"snapshoty po začiatku: {sum(1 for r in rows if r['sa'] > r['st'])} "
      f"({len({r['event_id'] for r in rows if r['sa'] > r['st']})} predstavení, max "
      f"{max((r['sa'] - r['st'] for r in rows if r['sa'] > r['st']), default=timedelta()).seconds // 60} min)")
print("meny:", Counter(r["currency"] for r in rows))
