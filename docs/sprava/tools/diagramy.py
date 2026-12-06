#!/usr/bin/env python3
"""Diagramy pre Word správu (issue #15): vykreslí mermaid diagramy z kapitol 1, 2, 6 a 7 do PNG,
pretože Word mermaid nevie zobraziť. Výstup: docs/sprava/img/diag_*.png. Potrebuje matplotlib."""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

IMG = Path(__file__).resolve().parent.parent / "img"
IMG.mkdir(exist_ok=True)
INK, INK2, LINE = "#191919", "#555555", "#8a8a8a"
FILL = {"proc": "#e8f1fc", "store": "#fdeee6", "ext": "#f2f2f2", "fact": "#fdeee6", "dim": "#e8f1fc"}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "figure.dpi": 150, "savefig.bbox": "tight"})


def canvas(w, h):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")
    return fig, ax


def box(ax, x, y, w, h, text, kind="proc", size=8.5, align="center"):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                fc=FILL[kind], ec=LINE, lw=0.9))
    tx = x if align == "center" else x - w / 2 + 0.1
    ax.text(tx, y, text, ha=align, va="center", fontsize=size, color=INK, linespacing=1.35)
    return (x, y, w, h)


def edge(p, q):
    """bod na okraji boxu p v smere k boxu q"""
    x, y, w, h = p
    dx, dy = q[0] - x, q[1] - y
    if dx == dy == 0:
        return x, y
    sx = (w / 2) / abs(dx) if dx else float("inf")
    sy = (h / 2) / abs(dy) if dy else float("inf")
    s = min(sx, sy)
    return x + dx * s, y + dy * s


def arrow(ax, a, b, label=None, dashed=False, off=(0, 0.5)):
    pa, pb = edge(a, b), edge(b, a)
    ax.add_patch(FancyArrowPatch(pa, pb, arrowstyle="-|>", mutation_scale=10, color=INK2, lw=0.9,
                                 linestyle="--" if dashed else "-", shrinkA=2, shrinkB=2))
    if label:
        ax.text((pa[0] + pb[0]) / 2 + off[0], (pa[1] + pb[1]) / 2 + off[1], label, ha="center", va="bottom",
                fontsize=7, color=INK2, linespacing=1.2)


def save(fig, name):
    fig.savefig(IMG / name)
    plt.close(fig)


# 1 – zber leteniek
fig, ax = canvas(12.4, 3.6)
cron = box(ax, 1.3, 2.4, 2.2, 0.9, "Spring @Scheduled\nKiwiScrapeScheduler\nRyanairScrapeScheduler")
py = box(ax, 4.4, 2.4, 2.0, 0.8, "Python + Playwright\nkiwi.py / ryanair.py")
web = box(ax, 4.4, 0.7, 2.0, 0.7, "kiwi.com\nryanair.com", "ext")
mp = box(ax, 7.4, 2.4, 2.0, 0.8, "Java: mapovanie\nna entitu FlightPrice")
gen = box(ax, 7.4, 0.7, 2.2, 0.7, "FlightTicketSalesGenerator\n(syntetický predaj)")
jpa = box(ax, 10.4, 0.7, 1.8, 0.7, "FlightPriceServiceJPA\npersist()")
pg = box(ax, 9.6, 2.4, 1.6, 0.7, "PostgreSQL\nflight_prices", "store")
mq = box(ax, 11.5, 2.4, 1.6, 0.7, "MQTT\ndi/team9/flights", "ext", 8)
arrow(ax, cron, py, "ProcessBuilder")
arrow(ax, py, web, None)
ax.text(4.55, 1.55, "GraphQL (Kiwi)\navailability API v4 (Ryanair)", fontsize=7, color=INK2, va="center")
arrow(ax, py, mp, "JSON na stdout")
arrow(ax, mp, gen)
arrow(ax, gen, jpa)
arrow(ax, jpa, pg)
arrow(ax, jpa, mq)
save(fig, "diag_zber_leteniek.png")

# 2 – zber La Scala
fig, ax = canvas(11, 3.4)
cron = box(ax, 1.2, 2.4, 2.0, 0.7, "Spring @Scheduled\nLaScalaScrapeScheduler")
py = box(ax, 4.0, 2.4, 1.8, 0.7, "la_scala.py\n(Playwright)")
web = box(ax, 4.0, 0.7, 2.4, 0.7, "teatroallascala.org\n/en/tickets.html", "ext")
val = box(ax, 6.8, 2.4, 1.8, 0.7, "Java: validácia\ndávky")
sim = box(ax, 6.8, 0.7, 1.9, 0.7, "LaScalaSalesSimulator")
st = box(ax, 9.4, 0.7, 2.2, 0.7, "LaScalaStorage\n@Transactional persist")
pg = box(ax, 9.4, 2.0, 1.8, 0.6, "PostgreSQL lascala", "store")
k = box(ax, 8.4, 3.0, 1.8, 0.5, "Kafka lascala.snapshots", "ext", 7.5)
r = box(ax, 10.3, 3.0, 1.4, 0.5, "RabbitMQ\ndi.team9.theatre", "ext", 7)
arrow(ax, cron, py, "ProcessBuilder")
arrow(ax, py, web)
ax.text(4.15, 1.55, "eventCalendarSalesPrices.aspx", fontsize=7, color=INK2, va="center")
arrow(ax, py, val, "JSON events[]")
arrow(ax, val, sim)
arrow(ax, sim, st)
arrow(ax, st, pg)
arrow(ax, pg, k, off=(0, 0.02))
arrow(ax, pg, r, off=(0, 0.02))
ax.text(9.5, 2.55, "po commite", fontsize=7, color=INK2, ha="center")
save(fig, "diag_zber_lascala.png")

# 6 – data lake
fig, ax = canvas(14.8, 6.6)
for x, title in ((1.3, "Zdroje"), (4.4, "LANDING (append-only)"), (7.6, "RAW (nemenné)"),
                 (10.6, "STAGING (Postgres)"), (13.4, "DWH (STAR)")):
    ax.text(x, 6.3, title, ha="center", fontsize=9.5, fontweight="bold", color=INK)
src_web = box(ax, 1.3, 5.2, 2.2, 0.9, "Kiwi.com, Ryanair,\nLa Scala → Postgres\npublic (export)", "ext", 8)
src_t = box(ax, 1.3, 3.5, 2.2, 1.1, "Skupina 6 REST + SSE\nSkupina 1 Kafka + AMQP\nSkupina 2 MQTT + AMQP", "ext", 7.5)
src_e = box(ax, 1.3, 0.6, 2.2, 0.6, "ECB eurofxref-hist", "ext")
l_exp = box(ax, 4.4, 5.2, 2.6, 0.9, "landing/lascala/lascala.csv\nlanding/flights/\nflight_prices.sql", "store", 7.5)
l_jl = box(ax, 4.4, 3.5, 2.6, 1.1, "landing/skupina1, skupina2,\nskupina6/*.jsonl + kurzory\n(prijímače, 2 behy sk. 6)", "store", 7.5)
l_ecb = box(ax, 4.4, 0.6, 2.6, 0.6, "dwh/flights/00_ecb_rates.sql", "store", 7.5)
raw = box(ax, 7.6, 4.1, 2.8, 2.5, "raw/<zdroj>/<dataset>/\ndt=YYYY-MM-DD/\npart-<run_id>.jsonl | .csv\n+ part-…manifest.json\n"
          + "─" * 22 + "\nread-only, sha256,\nlineage na riadok landing\n9 datasetov, 248 part-súborov", "store", 7.5)
quar = box(ax, 6.8, 2.05, 1.5, 0.7, "quarantine/\n+ dôvod", "store", 7.5)
cat = box(ax, 8.5, 2.05, 1.6, 0.7, "_catalog/\ncatalog, ingest_log", "proc", 7.5)
s_fl = box(ax, 10.6, 5.3, 2.5, 0.7, "staging.flight_prices\n(kópia DB; raw = archív)", "proc", 7.5)
s_t = box(ax, 10.6, 4.1, 2.5, 1.0, "staging.team6_raw, team1_raw,\nteam2_raw (COPY, jsonb)\n→ typované + load_log", "proc", 7.5)
s_ls = box(ax, 10.6, 2.9, 2.5, 0.7, "staging.lascala\n+ lascala_zone", "proc", 7.5)
s_e = box(ax, 10.6, 0.6, 2.5, 0.6, "staging.ecb_rate", "proc", 7.5)
d1 = box(ax, 13.4, 5.3, 2.3, 0.8, "dwh.fact_flight_\nsnapshot", "fact", 7.5)
d3 = box(ax, 13.4, 4.1, 2.3, 0.9, "dwh.fact_external_\nflight_sale /\ntheatre_sale", "fact", 7.5)
d2 = box(ax, 13.4, 2.9, 2.3, 0.7, "dwh.fact_lascala_\nsnapshot", "fact", 7.5)
arrow(ax, src_web, l_exp, "export", off=(0, 0.05))
arrow(ax, src_t, l_jl, "prijímače", off=(0, 0.05))
arrow(ax, src_e, l_ecb, off=(0, 0.05))
arrow(ax, l_exp, raw)
arrow(ax, l_jl, raw)
ax.text(7.6, 5.55, "← datalake.py ingest: validácia, deduplikácia", ha="center", va="center", fontsize=7, color=INK2)
arrow(ax, l_ecb, raw)
arrow(ax, raw, quar)
arrow(ax, raw, cat, dashed=True)
arrow(ax, raw, s_fl, dashed=True)
arrow(ax, raw, s_t)
arrow(ax, raw, s_ls)
arrow(ax, l_ecb, s_e, "INSERT (00_ecb_rates.sql)", off=(0, 0.05))
arrow(ax, s_fl, d1)
arrow(ax, s_t, d3)
arrow(ax, s_ls, d2)
arrow(ax, s_e, d3, dashed=True)
save(fig, "diag_datalake.png")

# 7 – STAR schéma
fig, ax = canvas(11, 7.2)
fact = box(ax, 5.5, 3.6, 3.2, 3.3,
           "fact_flight_snapshot\n" + "─" * 24 + "\n"
           "PK flight_fact_id\nFK departure_date_key, scrape_date_key\nFK departure_time_key, scrape_time_key\n"
           "FK origin_ / destination_location_key\nFK source_key, currency_key\nFK lead_time_key\n"
           "source_row_id (degenerovaná)\n" + "─" * 24 + "\n"
           "price, eur_rate, price_eur\nsimulated_sold_tickets\nsimulated_revenue_eur\nsimulation_capacity",
           "fact", 7.5)
dims = [
    (1.5, 6.1, "dim_date  (odlet / zber)\nPK date_key YYYYMMDD\nfull_date, year, quarter, month\niso_week, day_of_week\nis_weekend, holiday_flag"),
    (5.5, 6.55, "dim_time_of_day  (odlet / zber)\nPK time_key HHMM\nhour, minute, day_part"),
    (9.5, 6.1, "dim_location  (odkiaľ / kam)\nPK location_key\nairport_code, city, country"),
    (1.5, 1.1, "dim_lead_time\nPK lead_time_key\nlead_days, lead_weeks\nlead_bucket"),
    (5.5, 0.55, "dim_currency\nPK currency_key, currency_code"),
    (9.5, 1.1, "dim_source  (SCD 1)\nPK source_key\nsource_code, source_type"),
]
for x, y, t in dims:
    b = box(ax, x, y, 2.9, 1.2 if t.count("\n") > 3 else 0.9, t, "dim", 7.5)
    arrow(ax, fact, b)
save(fig, "diag_star.png")
print("diagramy:", sorted(p.name for p in IMG.glob("diag_*.png")))
