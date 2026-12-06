#!/usr/bin/env python3
"""Zhodnotenie kvality dát skupiny 2 (kapitola 5.6, kritériá K1 – K10 z 5.2.1).

Vstup: JSONL súbory, ktoré vytvorí scripts/prijimac_skupina2.py (história zo streamu
di.SKUPINA2.history + živé správy, deduplikované podľa event_id):
  datalake/landing/skupina2/skupina2_letenky.jsonl    (MQTT di/SKUPINA2/flights)
  datalake/landing/skupina2/skupina2_vstupenky.jsonl  (RabbitMQ reader.<skupina>)

Použitie: python docs/sprava/tools/eval_skupina2.py [adresár]
Výstup: metriky na stdout (Markdown).
"""
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

DIR = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("datalake/landing/skupina2")
IATA = re.compile(r"^[A-Z]{3}$")
# kódy, ktoré nie sú letiská v Európe ani v okolí (overené ručne): BSZ = Bartletts (Aljaška)
SUSPICIOUS_IATA = {"BSZ"}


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
    return datetime.fromisoformat(value)


def pct(a, b):
    return f"{100 * a / b:.1f} %" if b else "–"


def schema(rows, label):
    keysets = Counter(tuple(sorted(r)) for r in rows)
    nulls = Counter(k for r in rows for k, v in r.items() if v is None or v == "")
    ids = Counter(r["event_id"] for r in rows)
    print(f"### {label}")
    print(f"- riadkov: {len(rows)}, unikátnych event_id: {len(ids)}, duplicít: {sum(c - 1 for c in ids.values() if c > 1)}")
    print(f"- schémy (množiny polí): {len(keysets)}; schema_version: {dict(Counter(r['schema_version'] for r in rows))}")
    print("- prázdne hodnoty: " + (", ".join(f"`{k}` {c}" for k, c in nulls.items()) or "žiadne"))
    print(f"- mena: {dict(Counter(r.get('currency') for r in rows))}")


def continuity(rows):
    """Predaje majú prísť každých 15 min od 6:00 do 18:00 (návod), t. j. 49 slotov denne."""
    slots = Counter(ts(r["sold_at"]).replace(second=0) for r in rows)
    first, last = min(slots).date(), max(slots).date()
    days = (last - first).days + 1
    expected = []
    for d in range(days):
        day = datetime.combine(first + timedelta(d), datetime.min.time(), tzinfo=min(slots).tzinfo)
        expected += [day + timedelta(hours=6, minutes=15 * i) for i in range(49)]
    local = {s.replace(tzinfo=None) for s in slots}
    missing = [e for e in expected if e.replace(tzinfo=None) not in local]
    off = [s for s in local if not (6 <= s.hour < 18 or (s.hour == 18 and s.minute == 0)) or s.minute % 15]
    sizes = Counter(slots.values())
    times = sorted(local)
    gaps = [(b - a) for a, b in zip(times, times[1:]) if a.date() == b.date()]
    print(f"- obdobie: {first} – {last} ({days} dní, = 30-dňová história streamu + živé správy)")
    print(f"- sloty 6:00 – 18:00 / 15 min: obsadených {len(expected) - len(missing)} z {len(expected)} "
          f"({pct(len(expected) - len(missing), len(expected))}); mimo plánu: {len(off)}")
    print(f"- predajov v slote: {dict(sorted(sizes.items()))} (návod: 1 – 5 párov)")
    print(f"- najdlhšia medzera počas dňa: {max(gaps)}; dní bez predaja: "
          f"{days - len({s.date() for s in local})}")
    if missing:
        print(f"- chýbajúce sloty (prvých 10): {', '.join(m.strftime('%d. %m. %H:%M') for m in missing[:10])}")


def main():
    flights, bad_f = load(DIR / "skupina2_letenky.jsonl")
    tickets, bad_t = load(DIR / "skupina2_vstupenky.jsonl")
    print(f"## Skupina 2 ({DIR})\n")
    print(f"- nečitateľných riadkov: letenky {bad_f}, vstupenky {bad_t}\n")

    schema(flights, "Letenky (MQTT)")
    print(f"- trasy: {len({(r['from'], r['to']) for r in flights})}, cieľ: {dict(Counter(r['to'] for r in flights))}")
    print(f"- odkiaľ (top 8): {Counter(r['from'] for r in flights).most_common(8)}")
    bad_iata = Counter(r["from"] for r in flights if not IATA.match(r["from"]) or r["from"] in SUSPICIOUS_IATA)
    print(f"- neplatné / podozrivé kódy letísk: {dict(bad_iata) or 'žiadne'}")
    print(f"- zdroj: {dict(Counter(r['source'] for r in flights))}")
    no_fn = Counter(r["source"] for r in flights if not r.get("flight_number"))
    print(f"- bez flight_number: {sum(no_fn.values())} ({pct(sum(no_fn.values()), len(flights))}), podľa zdroja {dict(no_fn)}")
    codeshare = sum("," in r["airline"] for r in flights)
    print(f"- dopravcov (názvov): {len({r['airline'] for r in flights})}, codeshare (zoznam v `airline`): {codeshare}")
    print(f"- prestupy: {dict(Counter(r['stops'] for r in flights))}")
    ticket_ids = Counter(r["ticket_id"] for r in flights)
    print(f"- ticket_id: {len(ticket_ids)} unikátnych z {len(flights)} (opakuje sa {sum(c - 1 for c in ticket_ids.values() if c > 1)}×) "
          "→ nie je to id predaja")
    prices = [r["price_eur"] for r in flights]
    print(f"- cena EUR: {min(prices)} – {max(prices)}, medián {statistics.median(prices):.2f}, priemer {statistics.mean(prices):.2f}")
    by_src = defaultdict(list)
    for r in flights:
        by_src[r["source"]].append(r["price_eur"])
    print("- medián ceny podľa zdroja: " + ", ".join(f"{k} {statistics.median(v):.2f}" for k, v in by_src.items()))
    lead = [(datetime.fromisoformat(r["departure_local"]).date() - ts(r["sold_at"]).date()).days for r in flights]
    print(f"- predstih (deň odletu − deň predaja): {min(lead)} – {max(lead)} dní, medián {statistics.median(lead)}")
    print(f"- odlet pred predajom: {sum(x < 0 for x in lead)}")
    dur = [(ts(r["arrival"]) - ts(r["departure_local"] + r["arrival"][-6:])).total_seconds() / 3600 for r in flights]
    print(f"- dĺžka letu (prílet − odlet, odlet v zóne príletu): {min(dur):.2f} – {max(dur):.2f} h; "
          f"≤ 0 h: {sum(d <= 0 for d in dur)}")
    print()

    schema(tickets, "Vstupenky (RabbitMQ)")
    print(f"- miesta konania: {len({r['venue'] for r in tickets})}, typy: {dict(Counter(r['type'] for r in tickets))}")
    perf = defaultdict(set)
    for r in tickets:
        perf[r["perf_id"]].add((r["title"], r["venue"], r["starts_at"]))
    changed = {k: v for k, v in perf.items() if len(v) > 1}
    print(f"- predstavení: {len(perf)}; perf_id s viacerými popismi: {len(changed)}")
    for k, v in list(changed.items())[:3]:
        print(f"  - {k}: " + " | ".join(sorted(f'{t} @ {s}' for t, _, s in v)))
    seats = Counter((r["perf_id"], r["category"], r["seat_no"]) for r in tickets)
    print(f"- to isté miesto predané viackrát (perf_id, category, seat_no): {sum(c - 1 for c in seats.values() if c > 1)}")
    print(f"- kategórie: {dict(sorted(Counter(r['category'] for r in tickets).items()))}")
    prices = [r["price_eur"] for r in tickets]
    print(f"- cena EUR: {min(prices)} – {max(prices)}, medián {statistics.median(prices):.2f}")
    by_cat = defaultdict(list)
    for r in tickets:
        by_cat[r["category"]].append(r["price_eur"])
    inversions = sum(1 for c in by_cat if c + 1 in by_cat and statistics.median(by_cat[c + 1]) > statistics.median(by_cat[c]))
    print("- medián ceny podľa kategórie: " + ", ".join(f"{c}: {statistics.median(v):.0f}" for c, v in sorted(by_cat.items()))
          + f" (kategória s vyšším číslom drahšia ako predchádzajúca: {inversions}×)")
    after = sum(ts(r["starts_at"]) < ts(r["sold_at"]) for r in tickets)
    print(f"- predaj po začiatku predstavenia: {after}")
    print()

    print("### Väzba letenka – vstupenka (bundle_id)")
    tb = {r["bundle_id"]: r for r in tickets}
    fb = Counter(r["bundle_id"] for r in flights)
    paired = [r for r in flights if r["bundle_id"] in tb]
    print(f"- letenky so vstupenkou: {len(paired)} z {len(flights)}; vstupenky bez letenky: {len(set(tb) - set(fb))}; "
          f"bundle_id s viac ako 1 letenkou: {sum(c > 1 for c in fb.values())}")
    print(f"- rovnaký sold_at v páre: {sum(tb[r['bundle_id']]['sold_at'] == r['sold_at'] for r in paired)} z {len(paired)}")
    hours = [(ts(tb[r["bundle_id"]]["starts_at"]) - ts(r["arrival"])).total_seconds() / 3600 for r in paired]
    print(f"- prílet → začiatok predstavenia: {min(hours):.1f} – {max(hours):.1f} h "
          f"(návod 3 – 48 h, mimo: {sum(not 3 <= h <= 48 for h in hours)})")
    print()

    print("### Kontinuita (letenky)")
    continuity(flights)


if __name__ == "__main__":
    main()
