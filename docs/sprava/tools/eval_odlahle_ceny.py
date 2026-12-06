#!/usr/bin/env python3
"""Odľahlé ceny leteniek skupiny 6 (nad Q3 + 3·IQR) podľa zdroja a trasy (kapitola 5.2.1, K6).

Použitie (z koreňa repozitára): PYTHONIOENCODING=utf-8 python docs/sprava/tools/eval_odlahle_ceny.py
"""
import json,collections
f=[json.loads(l)["payload"] for l in open("datalake/landing/skupina6/team6_flight_sales.jsonl",encoding="utf-8")]
ex=[p for p in f if p["fare_per_pax"]>375.03]
print(collections.Counter((p["flight_source"],p["origin"],p["destination"],p["fare_type"]) for p in ex).most_common(8))
print(collections.Counter(p["fare_type"] for p in ex), collections.Counter(p["flight_source"] for p in ex))
print(sorted(p["observed_price"] for p in ex)[-5:], min(p["observed_price"] for p in ex))
print("obs>375", sum(p["observed_price"]>375.03 for p in f))
