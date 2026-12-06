#!/usr/bin/env python3
"""Reprodukcia FlightTicketSalesGenerator v Pythone a porovnanie teórie s pozorovaním po košoch (kapitola 3.1).

Použitie: python docs/sprava/tools/overenie_generatora.py sql_optimalizacia/01_data.sql   (~3 min)
"""
import re, sys, math
from datetime import datetime, timezone, timedelta
from collections import defaultdict
M=(1<<64)-1
def mix64(z):
    z=((z^(z>>30))*0xbf58476d1ce4e5b9)&M
    z=((z^(z>>27))*0x94d049bb133111eb)&M
    return z^(z>>31)
def nd(seed):
    s=(seed+0x9e3779b97f4a7c15)&M
    return (mix64(s)>>11)*2.0**-53
def jhash(s):
    h=0
    for ch in s.encode('utf-16-le').decode('utf-16-le'):
        for u in ch.encode('utf-16-be')[::2]: pass
    h=0
    b=s.encode('utf-16-be')
    for i in range(0,len(b),2):
        h=(31*h+((b[i]<<8)|b[i+1]))&0xffffffff
    return h-(1<<32) if h>=1<<31 else h
def ldt(dt):
    s=dt.strftime('%Y-%m-%dT%H:%M')
    if dt.second or dt.microsecond: s+=dt.strftime(':%S')
    return s
rx=re.compile(r"\((\d+), '(\w+)', '([^']+)', '([^']+)', '([^']*)', ([\d.]+), '([^']+)', '(\w+)', (null|\d+), (null|\d+)")
rows=[]
for line in open(sys.argv[1],encoding='utf-8'):
    m=rx.search(line)
    if not m: continue
    id_,cur,dep,dest,orig,price,sc,src,sold,cap=m.groups()
    dep=datetime.strptime(dep,'%Y-%m-%d %H:%M:%S.%f')
    sc=datetime.strptime(sc[:26],'%Y-%m-%d %H:%M:%S.%f').replace(tzinfo=timezone.utc)
    rows.append((src,orig,dest,dep,sc,None if sold=='null' else int(sold),int(id_)))
rows.sort(key=lambda r:(r[0],r[1],r[2],r[3],r[4]))
prev={}
seed=42
match=tot=0
bins=defaultdict(lambda:[0,0,0.0,0.0,0,0,0.0])  # n, sold, sumdh, sumtheory_rate, n1h, sold1h, theory1h
TB=datetime(2026,10,14,12,tzinfo=timezone.utc)
for src,orig,dest,dep,sc,sold,id_ in rows:
    key=f"{src}|{orig}|{dest}|{ldt(dep)}"
    p=prev.get(key); prev[key]=sc
    if sold is None: continue
    es=int(sc.timestamp()//1)
    iv=900 if p is None else max(0,es-int(p.timestamp()//1))
    depu=dep.replace(tzinfo=timezone.utc)
    hrs=int((depu-sc).total_seconds()/3600) if True else 0
    # Duration.toHours truncates toward zero
    secs=(depu-sc).total_seconds(); hrs=int(secs//3600) if secs>=0 else -int((-secs)//3600)
    demand=1.0 if hrs<=0 else max(0.1,min(1.0,1.0-(hrs/1440.0)*0.8))
    exp=iv/3600.0*(0.25+demand*1.25)
    r=nd((seed^jhash(key)^(es//900))&M)
    s2=0 if iv==0 else max(0,math.floor(exp+r))
    tot+=1; match+= (s2==sold)
    if sc>=TB:
        d=(dep.date()-sc.date()).days//10*10
        b=bins[d]; rate=0.25+1.25*demand
        b[0]+=1;b[1]+=sold;b[2]+=iv/3600;b[3]+=rate
        if 3300<=iv<=3900: b[4]+=1;b[5]+=sold;b[6]+=rate
print('reproduced',match,tot,match/tot)
print('bin n avg_sold avg_dh sold_per_h theory_rate | n1h avg_sold1h theory1h')
for d in sorted(bins):
    n,s,dh,th,n1,s1,t1=bins[d]
    print(d,n,round(s/n,3),round(dh/n,3),round(s/dh,3),round(th/n,3),'|',n1,round(s1/n1,3) if n1 else '-',round(t1/n1,3) if n1 else '-')
