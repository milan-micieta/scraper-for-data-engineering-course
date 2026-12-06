#!/usr/bin/env python3
"""Medzery v divadelnom streame skupiny 6 mimo výpadku (kapitola 5.3).

Použitie (z koreňa repozitára): PYTHONIOENCODING=utf-8 python docs/sprava/tools/eval_divadlo_medzery.py
"""
import json
from datetime import datetime
ts=lambda v: datetime.fromisoformat(v.replace("Z","+00:00"))
th=[json.loads(l) for l in open("datalake/landing/skupina6/team6_theatre_sales.jsonl",encoding="utf-8")]
t=sorted(ts(r["occurred_at"]) for r in th if r["event_type"]=="theatre_ticket.sold")
g=sorted(((b-a).total_seconds()/3600,a,b) for a,b in zip(t,t[1:]))[-4:]
for x in g: print(round(x[0],1),x[1],x[2])
print(t[0])
empty=set(range(int(t[0].timestamp()//3600),int(t[-1].timestamp()//3600)+1))-{int(x.timestamp()//3600) for x in t}
import collections
print(collections.Counter(datetime.utcfromtimestamp(h*3600).hour for h in empty if not (datetime(2026,11,5,7)<=datetime.utcfromtimestamp(h*3600)<=datetime(2026,11,8,10))))
