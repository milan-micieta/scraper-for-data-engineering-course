#!/usr/bin/env python3
"""Zhodnotenie kvality dát skupiny 6 (issue #8).

Vstup: JSONL súbory, ktoré vytvorí scripts/prijimac_skupina6.py
  datalake/landing/skupina6/team6_flight_sales.jsonl   (REST /api/v1/events, ticket.sold)
  datalake/landing/skupina6/team6_theatre_sales.jsonl  (SSE /api/v1/theatre/stream)

Použitie: python docs/sprava/tools/eval_skupina6.py [adresár ...]
  Pri viacerých adresároch (napr. dva behy prijímača) sa riadky zjednotia
  a deduplikujú podľa event_id.
Výstup: metriky na stdout (Markdown).
"""
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

DIRS = [Path(a) for a in sys.argv[1:]] or [Path("datalake/landing/skupina6")]


def load(path):
    rows, bad = [], 0
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                bad += 1
    return rows, bad


def load_union(name):
    """Zjednotí súbor `name` zo všetkých DIRS, deduplikuje podľa event_id."""
    by_id, bad = {}, 0
    for d in DIRS:
        rows, b = load(d / name)
        bad += b
        print(f"- {d / name}: {len(rows)} riadkov")
        for r in rows:
            by_id.setdefault(r["event_id"], r)
    return list(by_id.values()), bad


def ts(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def gaps(times, hours=3):
    times = sorted(times)
    return [(a, b) for a, b in zip(times, times[1:]) if (b - a).total_seconds() > hours * 3600]


def seq_gaps(seqs):
    seqs = sorted(seqs)
    return sum(b - a - 1 for a, b in zip(seqs, seqs[1:]) if b - a > 1)


def null_report(payloads):
    keys, nulls = Counter(), Counter()
    for p in payloads:
        for k, v in p.items():
            keys[k] += 1
            if v is None or v == "":
                nulls[k] += 1
    return keys, nulls


def flights(rows):
    print("## Letenky (REST, event_type=ticket.sold)\n")
    p = [r["payload"] for r in rows]
    occurred = [ts(r["occurred_at"]) for r in rows]
    print(f"- riadkov: {len(rows)}, unikátnych event_id: {len({r['event_id'] for r in rows})}, "
          f"unikátnych booking_id: {len({x.get('booking_id') for x in p})}")
    print(f"- schema_version: {dict(Counter(r.get('schema_version') for r in rows))}, "
          f"event_type: {dict(Counter(r.get('event_type') for r in rows))}")
    print(f"- occurred_at: {min(occurred):%Y-%m-%d %H:%M} – {max(occurred):%Y-%m-%d %H:%M} UTC, "
          f"medzery > 3 h: {len(gaps(occurred))}")
    for a, b in gaps(occurred):
        print(f"  - {a:%Y-%m-%d %H:%M} → {b:%Y-%m-%d %H:%M} ({(b - a).total_seconds() / 3600:.1f} h)")
    print(f"- pub_seq: {min(r['pub_seq'] for r in rows)}–{max(r['pub_seq'] for r in rows)}, "
          f"chýbajúce čísla (iné event_type alebo strata): {seq_gaps([r['pub_seq'] for r in rows])}")
    print(f"- flight_source: {dict(Counter(x.get('flight_source') for x in p))}")
    print(f"- mena: {dict(Counter(x.get('currency') for x in p))}, fare_type: {dict(Counter(x.get('fare_type') for x in p))}")
    print(f"- trigger: {dict(Counter(x.get('trigger') for x in p))}")
    routes = Counter(f"{x.get('origin')}→{x.get('destination')}" for x in p)
    print(f"- trás: {len(routes)}, top 5: {routes.most_common(5)}")
    print(f"- letov (flight_key): {len({x.get('flight_key') for x in p})}, pax: {dict(sorted(Counter(x.get('pax') for x in p).items()))}")

    keys, nulls = null_report(p)
    print("- prázdne hodnoty v payload: " + ", ".join(f"`{k}` {nulls[k]}/{keys[k]}" for k in keys if nulls[k]))

    bad_total = sum(1 for x in p if x.get("total") is not None and x.get("fare_per_pax") is not None
                    and abs(x["total"] - x["fare_per_pax"] * x["pax"]) > 0.011)
    neg = sum(1 for x in p if (x.get("total") or 0) < 0 or (x.get("fare_per_pax") or 0) < 0)
    over = sum(1 for x in p if x.get("seats_sold_after") is not None and x.get("seats_total") is not None
               and x["seats_sold_after"] > x["seats_total"])
    lf_bad = sum(1 for x in p if x.get("load_factor_after") is not None and x.get("seats_total")
                 and abs(x["load_factor_after"] - x["seats_sold_after"] / x["seats_total"]) > 0.001)
    price_diff = sum(1 for x in p if x.get("observed_price") is not None and x.get("fare_per_pax") is not None
                     and abs(x["observed_price"] - x["fare_per_pax"]) > 0.011)
    past = sum(1 for r, x in zip(rows, p) if x.get("days_to_departure") is not None and x["days_to_departure"] < 0)
    print(f"- total ≠ fare_per_pax × pax: {bad_total}; záporné ceny: {neg}; seats_sold_after > seats_total: {over}; "
          f"load_factor nesedí: {lf_bad}; fare_per_pax ≠ observed_price: {price_diff}; predaj po odlete: {past}")

    # monotónnosť predaných miest v rámci letu (podľa pub_seq)
    per_flight = defaultdict(list)
    for r in rows:
        per_flight[r["payload"].get("flight_key")].append((r["pub_seq"], r["payload"].get("seats_sold_after"),
                                                           r["payload"].get("pax")))
    non_mono = jumps = 0
    for events in per_flight.values():
        events.sort()
        for (_, a, _), (_, b, pax) in zip(events, events[1:]):
            if a is None or b is None:
                continue
            if b < a:
                non_mono += 1
            elif b - a != pax:
                jumps += 1
    print(f"- seats_sold_after klesá v rámci letu: {non_mono}×; prírastok ≠ pax: {jumps}×\n")

    days = Counter(t.date() for t in occurred)
    print("| deň | predajov |\n|---|---|")
    for d, c in sorted(days.items()):
        print(f"| {d} | {c} |")
    print()


def theatre(rows):
    print("## Divadlo (SSE)\n")
    occurred = [ts(r["occurred_at"]) for r in rows]
    print(f"- riadkov: {len(rows)}, unikátnych event_id: {len({r['event_id'] for r in rows})}, "
          f"stream_seq {min(r['stream_seq'] for r in rows)}–{max(r['stream_seq'] for r in rows)}, "
          f"chýbajúce: {seq_gaps([r['stream_seq'] for r in rows])}")
    print(f"- occurred_at: {min(occurred):%Y-%m-%d %H:%M} – {max(occurred):%Y-%m-%d %H:%M} UTC, "
          f"medzery > 6 h: {len(gaps(occurred, 6))}")
    for a, b in gaps(occurred, 6):
        print(f"  - {a:%Y-%m-%d %H:%M} → {b:%Y-%m-%d %H:%M} ({(b - a).total_seconds() / 3600:.1f} h)")
    print(f"- event_type: {dict(Counter(r.get('event_type') for r in rows))}")
    print(f"- source: {dict(Counter(r.get('source') for r in rows))}, data_origin: {dict(Counter(r.get('data_origin') for r in rows))}")
    print(f"- venue: {dict(Counter(r['payload'].get('venue') for r in rows))}")
    print(f"- entity_key (predstavení): {len({r.get('entity_key') for r in rows})}")
    by_type = defaultdict(list)
    for r in rows:
        by_type[r.get("event_type")].append(r["payload"])
    for et, payloads in by_type.items():
        keys, nulls = null_report(payloads)
        print(f"- `{et}` polia: {', '.join(sorted(keys))}"
              + (f"; prázdne: {', '.join(f'{k} {nulls[k]}' for k in keys if nulls[k])}" if nulls else ""))
    s = by_type.get("theatre_ticket.sold", [])
    if s:
        prices = [x["price_per_ticket"] for x in s]
        print(f"- predaje: mena {dict(Counter(x.get('currency') for x in s))}, sekcie {dict(Counter(x.get('section') for x in s))}, "
              f"trigger {dict(Counter(x.get('trigger') for x in s))}")
        print(f"- price_per_ticket: min {min(prices)}, priemer {sum(prices) / len(prices):.2f}, max {max(prices)}; "
              f"total ≠ price × tickets: {sum(1 for x in s if abs(x['total'] - x['price_per_ticket'] * x['tickets']) > 0.011)}; "
              f"seats_sold_after > seats_total: {sum(1 for x in s if x['seats_sold_after'] > x['seats_total'])}; "
              f"predaj po predstavení: {sum(1 for x in s if x['days_to_performance'] < 0)}")
    days = Counter(t.date() for t in occurred)
    print("\n| deň | udalostí |\n|---|---|")
    for d, c in sorted(days.items()):
        print(f"| {d} | {c} |")
    print()


if __name__ == "__main__":
    f_rows, f_bad = load_union("team6_flight_sales.jsonl")
    t_rows, t_bad = load_union("team6_theatre_sales.jsonl")
    print(f"\nNečitateľné riadky JSONL: letenky {f_bad}, divadlo {t_bad}\n")
    flights(f_rows)
    theatre(t_rows)
