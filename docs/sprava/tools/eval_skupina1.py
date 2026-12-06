#!/usr/bin/env python3
"""Zhodnotenie kvality dát skupiny 1 (issue #8).

Vstup: JSONL súbory, ktoré vytvorí scripts/prijimac_skupina1.py
(predpona súboru = názov nášho consumera, teda team9):
  datalake/landing/skupina1/team9_flight_sales.jsonl   (Kafka flights.sales)
  datalake/landing/skupina1/team9_theatre_sales.jsonl  (RabbitMQ theatre.sales.team9)

Použitie: python docs/sprava/tools/eval_skupina1.py [adresár]
Výstup: metriky na stdout (Markdown).
"""
import json
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

DIR = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("datalake/landing/skupina1")


def load(path):
    rows, bad = [], 0
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                bad += 1
    return rows, bad


def ts(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def gaps(times, hours=3):
    times = sorted(times)
    return [(a, b) for a, b in zip(times, times[1:]) if (b - a).total_seconds() > hours * 3600]


def schema_report(rows):
    keysets = Counter(tuple(sorted(r)) for r in rows)
    nulls = Counter(k for r in rows for k, v in r.items() if v is None or v == "")
    print(f"- schémy (množiny polí): {len(keysets)}; polia: {', '.join(keysets.most_common(1)[0][0])}")
    print(f"- schema_version: {dict(Counter(r.get('schema_version') for r in rows))}")
    print("- prázdne hodnoty: " + (", ".join(f"`{k}` {c}" for k, c in nulls.items()) or "žiadne"))


def basic(rows, label):
    ids = Counter(r.get("event_id") for r in rows)
    dup = sum(c - 1 for c in ids.values() if c > 1)
    sold = [ts(r["sold_at"]) for r in rows]
    print(f"- riadkov: {len(rows)}, unikátnych event_id: {len(ids)}, duplicít: {dup}")
    print(f"- sold_at: {min(sold):%Y-%m-%d %H:%M} – {max(sold):%Y-%m-%d %H:%M} UTC, "
          f"medzery > 3 h: {len(gaps(sold))}")
    for a, b in gaps(sold):
        print(f"  - {a:%Y-%m-%d %H:%M} → {b:%Y-%m-%d %H:%M} ({(b - a).total_seconds() / 3600:.1f} h)")
    back = sum(1 for a, b in zip(sold, sold[1:]) if b < a)
    print(f"- poradie v súbore: sold_at klesne {back}× (poradie doručenia ≠ poradie predaja)")
    hours = Counter(t.hour for t in sold)
    minutes = Counter(t.minute for t in sold)
    print(f"- hodiny predaja (UTC): {min(hours)}–{max(hours)}; najčastejšie minúty: {minutes.most_common(5)}")
    ticks = Counter(t.replace(microsecond=0, second=0) for t in sold)
    print(f"- predajov na jednu časovú značku (minútu): medián {statistics.median(ticks.values())}, "
          f"max {max(ticks.values())}, počet značiek {len(ticks)}")
    # generátor publikuje v 15-min slotoch: koľko slotov medzi prvým a posledným chýba
    slots = {t.replace(minute=t.minute - t.minute % 15, second=0, microsecond=0) for t in sold}
    expected = int((max(slots) - min(slots)).total_seconds() // 900) + 1
    print(f"- 15-min slotov s predajom: {len(slots)} z {expected} (prázdnych {expected - len(slots)})")
    schema_report(rows)
    return sold


def price_report(prices, label="price"):
    s = sorted(p for p in prices if p is not None)
    q1, q3 = s[len(s) // 4], s[3 * len(s) // 4]
    hi = q3 + 3 * (q3 - q1)
    print(f"- {label}: min {s[0]}, medián {statistics.median(s)}, priemer {statistics.mean(s):.2f}, max {s[-1]}; "
          f"≤ 0: {sum(1 for p in s if p <= 0)}; extrémne (> Q3 + 3·IQR = {hi:.1f}): {sum(1 for p in s if p > hi)}; "
          f"desatinné miesta: {dict(Counter(len(str(p).split('.')[1]) if '.' in str(p) else 0 for p in s))}")


def per_day(times):
    days = Counter(t.date() for t in times)
    print("| deň | predajov |\n|---|---|")
    for d, c in sorted(days.items()):
        print(f"| {d} | {c} |")
    print()


def flights(rows):
    print("## Letenky (Kafka flights.sales)\n")
    sold = basic(rows, "flights")
    print(f"- mena: pole `currency` {'chýba' if not any('currency' in r for r in rows) else 'je'}")
    print(f"- aerolinky: {dict(Counter((r.get('airline'), r.get('airline_name')) for r in rows))}")
    print(f"- odlet z: {dict(Counter(r.get('origin_airport') for r in rows).most_common())}")
    print(f"- prílet do: {dict(Counter(r.get('destination_airport') for r in rows).most_common())}")
    routes = Counter(f"{r.get('origin_airport')}→{r.get('destination_airport')}" for r in rows)
    print(f"- trás: {len(routes)}, top 5: {routes.most_common(5)}")
    flights_ = defaultdict(list)
    for r in rows:
        flights_[r.get("flight_id")].append(r)
    print(f"- letov (flight_id): {len(flights_)}, predajov na let: medián "
          f"{statistics.median(len(v) for v in flights_.values())}, max {max(len(v) for v in flights_.values())}")

    price_report([r["price"] for r in rows])
    for al in sorted({r.get("airline") for r in rows}):
        ps = [r["price"] for r in rows if r.get("airline") == al]
        print(f"  - {al}: n={len(ps)}, min {min(ps)}, medián {statistics.median(ps)}, max {max(ps)}")

    dep = [ts(r["departure_at"]) for r in rows]
    arr = [ts(r["arrival_at"]) for r in rows]
    lead = [(d - s).total_seconds() / 86400 for d, s in zip(dep, sold)]
    dur = [(a - d).total_seconds() / 60 for a, d in zip(arr, dep)]
    print(f"- departure_at: {min(dep):%Y-%m-%d} – {max(dep):%Y-%m-%d}; predstih (dni): min {min(lead):.2f}, "
          f"medián {statistics.median(lead):.1f}, max {max(lead):.1f}; predaj po odlete: {sum(1 for x in lead if x < 0)}")
    print(f"- dĺžka letu (min): min {min(dur):.0f}, medián {statistics.median(dur):.0f}, max {max(dur):.0f}; "
          f"prílet ≤ odlet: {sum(1 for x in dur if x <= 0)}")

    # flight_id = <airline><číslo>-<origin>-<dátum odletu>
    bad_id = 0
    for r in rows:
        parts = str(r.get("flight_id", "")).split("-", 2)
        if (len(parts) != 3 or not parts[0].startswith(r.get("airline", "?"))
                or parts[1] != r.get("origin_airport") or parts[2] != r["departure_at"][:10]):
            bad_id += 1
    print(f"- flight_id nesúhlasí s airline/origin/dátumom: {bad_id}")

    # konzistencia atribútov v rámci letu a variabilita ceny
    incons = sum(1 for v in flights_.values()
                 if len({(r["departure_at"], r["arrival_at"], r["origin_airport"], r["destination_airport"]) for r in v}) > 1)
    multi = [v for v in flights_.values() if len(v) > 1]
    varied = sum(1 for v in multi if len({r["price"] for r in v}) > 1)
    print(f"- lety s nekonzistentnými časmi/letiskami: {incons}; lety s > 1 predajom: {len(multi)}, "
          f"z toho s rôznou cenou: {varied}")
    # rovnaké (flight_id, sold_at) = ten istý predaj?
    same = Counter((r["flight_id"], r["sold_at"]) for r in rows)
    print(f"- duplicity (flight_id, sold_at) s iným event_id: {sum(c - 1 for c in same.values() if c > 1)}")
    content = Counter(json.dumps({k: v for k, v in r.items() if k != "event_id"}, sort_keys=True) for r in rows)
    print(f"- rovnaký obsah s iným event_id: {sum(c - 1 for c in content.values() if c > 1)}\n")
    per_day(sold)


def theatre(rows):
    print("## Divadlo (RabbitMQ theatre.sales.team9)\n")
    sold = basic(rows, "theatre")
    print(f"- mena: pole `currency` {'chýba' if not any('currency' in r for r in rows) else 'je'}")
    perf = Counter(r.get("performance") for r in rows)
    pid = {r.get("performance_id") for r in rows}
    print(f"- inscenácií (performance): {len(perf)}: {perf.most_common()}")
    print(f"- predstavení (performance_id): {len(pid)}, (performance, show_start): "
          f"{len({(r.get('performance'), r.get('show_start')) for r in rows})}")
    by_pid = defaultdict(set)
    for r in rows:
        by_pid[r.get("performance_id")].add((r.get("performance"), r.get("show_start")))
    print(f"- performance_id s viacerými (názov, začiatok): {sum(1 for v in by_pid.values() if len(v) > 1)}")
    price_report([r["price"] for r in rows])
    print(f"- najčastejšie ceny: {Counter(r['price'] for r in rows).most_common(8)}")
    start = [ts(r["show_start"]) for r in rows]
    lead = [(s - t).total_seconds() / 86400 for s, t in zip(start, sold)]
    print(f"- show_start: {min(start):%Y-%m-%d} – {max(start):%Y-%m-%d}; predstih (dni): min {min(lead):.1f}, "
          f"medián {statistics.median(lead):.1f}, max {max(lead):.1f}; predaj po začiatku: {sum(1 for x in lead if x < 0)}")
    print(f"- čas začiatku (UTC): {dict(Counter(s.strftime('%H:%M') for s in start).most_common())}\n")
    per_day(sold)


if __name__ == "__main__":
    f_rows, f_bad = load(DIR / "team9_flight_sales.jsonl")
    t_rows, t_bad = load(DIR / "team9_theatre_sales.jsonl")
    print(f"Nečitateľné riadky JSONL: letenky {f_bad}, divadlo {t_bad}\n")
    flights(f_rows)
    theatre(t_rows)
