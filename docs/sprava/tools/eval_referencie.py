#!/usr/bin/env python3
"""Referenčná integrita skupiny 6: linked_performances → predstavenia, predaje po performance.closed (kapitola 5.2.1, K4).

Použitie (z koreňa repozitára): PYTHONIOENCODING=utf-8 python docs/sprava/tools/eval_referencie.py
"""
import json,statistics as st
L=lambda p:[json.loads(l) for l in open(p,encoding="utf-8")]
f=L("datalake/landing/skupina6/team6_flight_sales.jsonl"); th=L("datalake/landing/skupina6/team6_theatre_sales.jsonl")
added={r["entity_key"] for r in th if r["event_type"]=="performance.added"}
allk={r["entity_key"] for r in th}
links=[x for r in f for x in r["payload"].get("linked_performances") or []]
print("links",len(links),"distinct",len(set(links)),"missing in added",sum(x not in added for x in links),"distinct missing",len(set(links)-added))
sold=[r for r in th if r["event_type"]=="theatre_ticket.sold"]
print("sold w/o added",sum(r["entity_key"] not in added for r in sold))
# sold after closed?
closed={r["entity_key"]:r["occurred_at"] for r in th if r["event_type"]=="performance.closed"}
print("sold after closed",sum(1 for r in sold if r["entity_key"] in closed and r["occurred_at"]>closed[r["entity_key"]]))
fp=[r["payload"]["fare_per_pax"] for r in f]
print("fare min",min(fp),"med",st.median(fp),"max",max(fp))
q=st.quantiles(fp,n=4); print("Q3+3IQR",q[2]+3*(q[2]-q[0]),"extreme",sum(x>q[2]+3*(q[2]-q[0]) for x in fp))
import collections
d=collections.Counter(len(str(x).split(".")[1]) if "." in str(x) else 0 for x in fp); print("decimals",d)
