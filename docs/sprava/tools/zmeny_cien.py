#!/usr/bin/env python3
"""Ako často sa zmení najlacnejšia cena dňa medzi dvoma snapshotmi podľa kadencie zberu (úvod, návrhové rozhodnutia).

Použitie: python docs/sprava/tools/zmeny_cien.py sql_optimalizacia/01_data.sql   (~3 min)
"""
import re,sys
from collections import defaultdict
rx=re.compile(r"\((\d+), '(\w+)', '([^']+)', '([^']+)', '([^']*)', ([\d.]+), '([^']+)', '(\w+)'")
rows=[]
for line in open(sys.argv[1],encoding='utf-8'):
    m=rx.search(line)
    if not m: continue
    _,cur,dep,dest,orig,price,sc,src=m.groups()
    rows.append((src,orig,dep[:10],sc[:19],float(price)))
rows.sort()
st=defaultdict(lambda:[0,0])
prev=None
for r in rows:
    k=(r[0],r[1],r[2])
    if prev and prev[0]==k:
        per='local' if r[3]<'2026-10-13 15' else ('hour' if r[3]>='2026-10-14 12' else 'x')
        s=st[(r[0],per)]; s[0]+=1; s[1]+= (r[4]!=prev[1])
    prev=(k,r[4])
for k,v in sorted(st.items()): print(k,v[0],v[1],round(v[1]/v[0]*100,2))
