#!/usr/bin/env python3
"""Grafy k analytickým dotazom (issue #13). Vstup: docs/sprava/data/*.csv (export_analyza.sh),
výstup: docs/sprava/img/*.png. Použitie: python docs/sprava/tools/grafy.py   (potrebuje matplotlib)

Farby: validovaná kategoriálna paleta (modrá, oranžová) – 5. 12. je vždy modrá, 7. 12. vždy oranžová.
Kontrast oranžovej voči bielej je < 3:1, preto majú všetky grafy priame popisky hodnôt / sérií.
"""
import csv
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

BASE = Path(__file__).resolve().parent.parent
DATA, IMG = BASE / "data", BASE / "img"
IMG.mkdir(exist_ok=True)

BLUE, ORANGE = "#257de0", "#f47230"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
SEQ = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]  # sekvenčná modrá

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": GRID, "axes.labelcolor": INK2,
    "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "figure.dpi": 150, "savefig.bbox": "tight", "axes.titlesize": 12, "axes.titleweight": "bold",
})


def rows(name):
    with (DATA / f"{name}.csv").open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def finish(ax, title, subtitle, fname):
    ax.set_title(title, loc="left", color=INK, pad=22)
    ax.text(0, 1.02, subtitle, transform=ax.transAxes, color=INK2, fontsize=9)
    ax.grid(axis="x", visible=False)
    plt.savefig(IMG / fname)
    plt.close()


def bar_labels(ax, bars, fmt="{:.0f}"):
    for b in bars:
        ax.annotate(fmt.format(b.get_height()), (b.get_x() + b.get_width() / 2, b.get_height()),
                    xytext=(0, 3), textcoords="offset points", ha="center", fontsize=8, color=INK)


# A – roll-up: mesiac odletu
r = [x for x in rows("v_qa_mesiac") if x["month"]]
fig, ax = plt.subplots(figsize=(6.4, 3.4))
SK_MONTHS = ["jan", "feb", "mar", "apr", "máj", "jún", "júl", "aug", "sep", "okt", "nov", "dec"]
bars = ax.bar([f"{SK_MONTHS[int(x['month']) - 1]} {x['year']}" for x in r], [float(x["avg_price_eur"]) for x in r],
              color=BLUE, width=0.55)
bar_labels(ax, bars)
ax.set_ylabel("priemerná cena (EUR)")
finish(ax, "A · Roll-up: cena podľa mesiaca odletu", "všetky trasy do Milána, priemer denných priemerov", "a_mesiac.png")

# B – drill-down: december po dňoch
r = rows("v_qb_december_den")
fig, ax = plt.subplots(figsize=(8, 3.6))
SK_DAYS = ["Po", "Ut", "St", "Št", "Pi", "So", "Ne"]
labels = [f"{int(x['full_date'][8:])}.\n{SK_DAYS[date.fromisoformat(x['full_date']).weekday()]}" for x in r]
vals = [float(x["avg_price_eur"]) for x in r]
bars = ax.bar(labels, vals, color=BLUE, width=0.6)
bars[6].set_color(ORANGE)          # 7. 12. – Prima della Scala
bar_labels(ax, bars)
ax.annotate("7. 12. Prima della Scala", (6, vals[6]), xytext=(-95, 45), textcoords="offset points",
            fontsize=8, color=INK, arrowprops=dict(arrowstyle="-", color=INK2, lw=0.8))
ax.annotate("8. 12. Immacolata (sviatok IT)", (7, vals[7]), xytext=(12, -6), textcoords="offset points",
            fontsize=8, color=INK)
ax.set_ylabel("priemerná cena (EUR)")
finish(ax, "B · Drill-down: december → deň odletu", "1.–14. 12. 2026, všetky trasy a zdroje", "b_december.png")

# C – drill-down: deň → mesto → zdroj
r = [x for x in rows("v_qc_den_mesto_zdroj") if x["airport_code"] and x["source_name"]]
groups = sorted({(x["airport_code"], x["source_name"]) for x in r})
fig, ax = plt.subplots(figsize=(7.2, 3.6))
w = 0.36
for i, (day, color) in enumerate((("2026-12-05", BLUE), ("2026-12-07", ORANGE))):
    vals = [next((float(x["avg_price_eur"]) for x in r if x["full_date"] == day
                  and (x["airport_code"], x["source_name"]) == g), 0) for g in groups]
    bars = ax.bar([j + (i - 0.5) * (w + 0.02) for j in range(len(groups))], vals, width=w, color=color,
                  label=f"odlet {int(day[8:])}. 12.")
    bar_labels(ax, bars)
ax.set_xticks(range(len(groups)), [f"{a}\n{s}" for a, s in groups])
ax.set_ylabel("priemerná cena (EUR)")
ax.legend(frameon=False, loc="upper left")
finish(ax, "C · Drill-down: deň → mesto odletu → zdroj", "5. 12. (sobota) vs 7. 12. (Prima della Scala)",
       "c_den_mesto_zdroj.png")

# D – kedy kúpiť: týždne do odletu
r = rows("v_qd_kedy_kupit")
fig, ax = plt.subplots(figsize=(6.4, 3.6))
for day, color in (("2026-12-05", BLUE), ("2026-12-07", ORANGE)):
    pts = sorted(((int(x["lead_weeks"]), float(x["avg_price_eur"])) for x in r if x["full_date"] == day),
                 reverse=True)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    ax.plot(xs, ys, color=color, lw=2, marker="o", ms=5)
    ax.annotate(f"odlet {int(day[8:])}. 12.", (xs[-1], ys[-1]), xytext=(8, 0), textcoords="offset points",
                va="center", fontsize=9, color=INK)
ax.invert_xaxis()
ax.set_xlim(8.4, 2.2)
ax.set_ylim(0, None)
ax.set_xlabel("týždne do odletu (nákup)")
ax.set_ylabel("priemerná cena (EUR)")
finish(ax, "D · Kedy kúpiť: cena podľa predstihu", "zber 6. 10. – 11. 11. 2026, preto najviac 3 týždne pred odletom",
       "d_kedy_kupit.png")

# E – heatmapa predstih × deň v týždni
r = [x for x in rows("v_qe_predstih_den_tyzdna") if x["bucket_order"] and x["day_of_week"]]
buckets = sorted({(int(x["bucket_order"]), x["lead_bucket"]) for x in r})
days = ["Po", "Ut", "St", "Št", "Pi", "So", "Ne"]
m = [[next(float(x["avg_price_eur"]) for x in r if int(x["bucket_order"]) == b and int(x["day_of_week"]) == d)
      for d in range(1, 8)] for b, _ in buckets]
flat = sorted(v for row in m for v in row)
fig, ax = plt.subplots(figsize=(6.8, 3.2))
from matplotlib.colors import ListedColormap  # noqa: E402
im = ax.imshow(m, cmap=ListedColormap(SEQ), aspect="auto")
for i, row in enumerate(m):
    for j, v in enumerate(row):
        ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=8,
                color="#ffffff" if v > flat[0] + (flat[-1] - flat[0]) * 0.55 else INK)
ax.set_xticks(range(7), days)
ax.set_yticks(range(len(buckets)), [b for _, b in buckets])
ax.set_xlabel("deň v týždni odletu")
ax.set_ylabel("predstih nákupu")
ax.grid(False)
for s in ax.spines.values():
    s.set_visible(False)
cb = fig.colorbar(im, ax=ax, fraction=0.04, pad=0.02)
cb.set_label("priemer EUR", color=INK2)
cb.outline.set_visible(False)
ax.set_title("E · Roll-up: predstih × deň v týždni (CUBE)", loc="left", color=INK, pad=22)
ax.text(0, 1.04, "všetky odlety 10/2026 – 1/2027", transform=ax.transAxes, color=INK2, fontsize=9)
plt.savefig(IMG / "e_predstih_den.png")
plt.close()

# F – La Scala: voľné miesta a vypredané predstavenia podľa dní do začiatku
#     (dwh/lascala/10_analyza.sql, v_ls_qb_dni_do_zaciatku; prázdna kategória = ROLLUP za všetky)
r = rows("v_ls_qb_dni_do_zaciatku")
tot = sorted(((int(x["lead_days"]), float(x["avg_volnych_miest"]), int(x["vypredanych"]), int(x["predstaveni"]))
              for x in r if not x["category"]), reverse=True)
opera = sorted(((int(x["lead_days"]), float(x["avg_volnych_miest"])) for x in r if x["category"] == "Opera"),
               reverse=True)
n_op = next(x["predstaveni"] for x in r if x["category"] == "Opera")
fig, ax = plt.subplots(figsize=(6.4, 3.4))
bars = ax.bar([p[0] for p in tot], [p[2] for p in tot], color=SEQ[1], width=0.6)
for b, p in zip(bars, tot):
    if p[2]:
        ax.annotate(f"{p[2]} vyp.", (b.get_x() + b.get_width() / 2, b.get_height()), xytext=(0, 3),
                    textcoords="offset points", ha="center", fontsize=7, color=INK2)
ax.plot([p[0] for p in tot], [p[1] for p in tot], color=BLUE, lw=2, marker="o", ms=4)
ax.plot([p[0] for p in opera], [p[1] for p in opera], color=ORANGE, lw=2, marker="o", ms=4)
ax.annotate(f"Ø voľných miest, všetky ({tot[0][3]})", (0, tot[-1][1]), xytext=(8, -4), textcoords="offset points",
            fontsize=8, color=INK)
ax.annotate(f"Ø voľných miest, Opera ({n_op})", (0, opera[-1][1]), xytext=(8, 0), textcoords="offset points",
            fontsize=8, color=INK)
ax.invert_xaxis()
ax.set_xlim(7.5, -2.6)
ax.set_xticks(range(7, -1, -1))
ax.set_xlabel("dni do začiatku predstavenia")
ax.set_ylabel("miesta / počet predstavení")
finish(ax, "F · La Scala: posledný týždeň pred predstavením",
       "11 predstavení 20. 10. – 3. 11. 2026; stĺpce = počet celý deň vypredaných", "f_lascala_dostupnost.png")

print("grafy:", sorted(p.name for p in IMG.glob("*.png")))
