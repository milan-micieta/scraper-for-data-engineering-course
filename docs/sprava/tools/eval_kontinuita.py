#!/usr/bin/env python3
"""Kontinuita tokov skupín 1 a 6: medzery medzi udalosťami (p50/p95/p99/max), pokrytie hodín a 15-min slotov (kapitola 5.2.1, K5).

Použitie (z koreňa repozitára): PYTHONIOENCODING=utf-8 python docs/sprava/tools/eval_kontinuita.py
"""
import json,sys,statistics as st
from datetime import datetime,timedelta
def ts(v): return datetime.fromisoformat(v.replace("Z","+00:00"))
def load(p):
    return [json.loads(l) for l in open(p,encoding="utf-8")]
def q(xs,p):
    xs=sorted(xs); return xs[min(len(xs)-1,int(p*len(xs)))]
def gapstats(name,times):
    t=sorted(times); g=[(b-a).total_seconds()/60 for a,b in zip(t,t[1:])]
    print(name,"n",len(t),"gap min p50",q(g,.5),"p95",round(q(g,.95),1),"p99",round(q(g,.99),1),"max h",round(max(g)/60,1),
      ">1h",sum(x>60 for x in g),">3h",sum(x>180 for x in g))
    # 15-min slot coverage
    s=lambda d: int(d.timestamp()//900)
    slots={s(x) for x in t}; tot=s(t[-1])-s(t[0])+1
    print("  slots",len(slots),"/",tot, round(100*len(slots)/tot,1),"%")
    # hourly coverage
    h={int(x.timestamp()//3600) for x in t}; th=int(t[-1].timestamp()//3600)-int(t[0].timestamp()//3600)+1
    print("  hours",len(h),"/",th, round(100*len(h)/th,1),"%")
f=load("datalake/landing/skupina6/team6_flight_sales.jsonl")
occ=[ts(r["occurred_at"]) for r in f]; bk=[ts(r["payload"]["booked_at"]) for r in f]
gapstats("g6 flights occurred",occ)
lag=[(a-b).total_seconds()/60 for a,b in zip(occ,bk)]
print("  occ-booked min: zero",sum(x==0 for x in lag),"neg",sum(x<0 for x in lag),">0",sum(x>0 for x in lag),"max h",round(max(lag)/60,1),
  ">60min",sum(x>60 for x in lag))
big=[(o,b) for o,b in zip(occ,bk) if (o-b).total_seconds()>3600]
if big: print("  late occurred range",min(o for o,b in big),max(o for o,b in big),"booked range",min(b for o,b in big),max(b for o,b in big))
gapstats("g6 flights booked",bk)
th=load("datalake/landing/skupina6/team6_theatre_sales.jsonl")
sold=[r for r in th if r["event_type"]=="theatre_ticket.sold"]
o=[ts(r["occurred_at"]) for r in sold]; s_=[ts(r["payload"]["sold_at"]) for r in sold]
gapstats("g6 theatre all occurred",[ts(r["occurred_at"]) for r in th])
gapstats("g6 theatre sold occurred",o)
lag=[(a-b).total_seconds()/60 for a,b in zip(o,s_)]
print("  occ-sold zero",sum(x==0 for x in lag),"neg",sum(x<0 for x in lag),">0",sum(x>0 for x in lag),"max h",round(max(lag)/60,1),">60",sum(x>60 for x in lag))
# order: occurred_at monotone in pub_seq?
fs=sorted(f,key=lambda r:r["pub_seq"]); print("g6 flights occurred decreases along pub_seq",sum(ts(b["occurred_at"])<ts(a["occurred_at"]) for a,b in zip(fs,fs[1:])))
k=load("datalake/landing/skupina1/team9_flight_sales.jsonl")
gapstats("g1 flights",[ts(r["sold_at"]) for r in k])
r=load("datalake/landing/skupina1/team9_theatre_sales.jsonl")
gapstats("g1 theatre",[ts(x["sold_at"]) for x in r])
