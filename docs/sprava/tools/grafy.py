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
TEAL, SLATE = "#1b9e77", "#5a6778"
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


# A – roll-up: mesiac odletu (všetky EUR tímy: T9 Miláno, Sk. 6 Londýn, Sk. 2 Mníchov)
r = [x for x in rows("v_all_qa_mesiac") if x["month"] and x["mena"] == "EUR"]
months = sorted({(int(x["year"]), int(x["month"])) for x in r})
SK_MONTHS = ["jan", "feb", "mar", "apr", "máj", "jún", "júl", "aug", "sep", "okt", "nov", "dec"]
teams_a = [("team9", "Tím 9 · Miláno", BLUE), ("skupina6", "Sk. 6 · Londýn", TEAL), ("skupina2", "Sk. 2 · Mníchov", SLATE)]
fig, ax = plt.subplots(figsize=(7.2, 3.6))
w = 0.26
for idx, (tc, lbl, col) in enumerate(teams_a):
    vals = [next((float(x["avg_price_eur"]) for x in r if x["team_code"] == tc
                  and (int(x["year"]), int(x["month"])) == m), 0) for m in months]
    xs = [j + (idx - 1) * (w + 0.02) for j in range(len(months))]
    bars = ax.bar(xs, vals, width=w, color=col, label=lbl)
    for b, v in zip(bars, vals):
        if v > 0:
            ax.annotate(f"{v:.0f}", (b.get_x() + b.get_width() / 2, v),
                        xytext=(0, 3), textcoords="offset points", ha="center", fontsize=7.5, color=INK)
ax.set_xticks(range(len(months)), [f"{SK_MONTHS[m - 1]} {y}" for y, m in months])
ax.set_ylabel("priemerná cena (EUR)")
ax.legend(frameon=False, loc="upper right", fontsize=8)
finish(ax, "A · Roll-up: cena podľa mesiaca odletu (EUR tímy)",
       "Tím 9 (ponuky Miláno) vs. Skupina 6 (predaje Londýn) a Skupina 2 (Mníchov); Sk. 1 bez meny v tabuľke",
       "a_mesiac.png")

# B – drill-down: december po dňoch (T9 Miláno stĺpce + Sk. 6 Londýn a Sk. 2 Mníchov čiary)
r = rows("v_all_qb_december_den")
fig, ax = plt.subplots(figsize=(8.4, 3.8))
SK_DAYS = ["Po", "Ut", "St", "Št", "Pi", "So", "Ne"]
labels = [f"{int(x['full_date'][8:])}.\n{SK_DAYS[date.fromisoformat(x['full_date']).weekday()]}" for x in r]
vals_t9 = [float(x["t9_milano_eur"]) for x in r]
vals_g6 = [float(x["g6_londyn_eur"]) for x in r]
vals_g2 = [float(x["g2_mnichov_eur"]) for x in r]
bars = ax.bar(labels, vals_t9, color=BLUE, width=0.58, label="Tím 9 · Miláno (ponuka)")
bars[6].set_color(ORANGE)          # 7. 12. – Prima della Scala
bar_labels(ax, bars)
xs = list(range(len(r)))
ax.plot(xs, vals_g6, color=TEAL, lw=2, marker="o", ms=4, label="Sk. 6 · Londýn (predaj)")
ax.plot(xs, vals_g2, color=SLATE, lw=1.8, ls="--", marker="s", ms=3.5, label="Sk. 2 · Mníchov (predaj)")
ax.annotate("7. 12. Prima", (6, vals_t9[6]), xytext=(-52, 28), textcoords="offset points",
            fontsize=8, color=INK, arrowprops=dict(arrowstyle="-", color=INK2, lw=0.8))
ax.annotate("8. 12. Immacolata", (7, vals_t9[7]), xytext=(10, -4), textcoords="offset points",
            fontsize=8, color=INK)
ax.set_ylim(0, 385)
ax.set_ylabel("priemerná cena (EUR)")
ax.legend(frameon=False, loc="upper right", ncol=3, fontsize=8)
finish(ax, "B · Drill-down: december 1.–14. 12. naprieč tímami",
       "špička 8. 12. je čisto talianska (Miláno 261 €), Londýn vtedy klesá na 90 €", "b_december.png")

# C – drill-down: deň → spoločné letisko (BTS, BUD, VIE) → tím / zdroj
r = rows("v_all_qc_den_mesto_zdroj")
order_c = [("BTS", "Kiwi.com"), ("BTS", "skupina6"),
           ("BUD", "Ryanair"), ("BUD", "Kiwi.com"), ("BUD", "skupina6"), ("BUD", "skupina2"),
           ("VIE", "Ryanair"), ("VIE", "Kiwi.com"), ("VIE", "skupina6"), ("VIE", "skupina2")]
lbl_map = {"Kiwi.com": "T9\nKiwi", "Ryanair": "T9\nRYR", "skupina6": "Sk. 6\nLON", "skupina2": "Sk. 2\nMUC"}
fig, ax = plt.subplots(figsize=(8.6, 3.8))
w = 0.36
for i, (day, color) in enumerate((("2026-12-05", BLUE), ("2026-12-07", ORANGE))):
    vals = [next((float(x["avg_price_eur"]) for x in r if x["full_date"] == day
                  and (x["airport_code"], x["zdroj_alebo_tim"]) == g), 0) for g in order_c]
    bars = ax.bar([j + (i - 0.5) * (w + 0.02) for j in range(len(order_c))], vals, width=w, color=color,
                  label=f"odlet {int(day[8:])}. 12.")
    bar_labels(ax, bars)
ax.set_xticks(range(len(order_c)), [f"{a}\n{lbl_map[s]}" for a, s in order_c], fontsize=8)
ax.set_ylabel("priemerná cena (EUR)")
ax.legend(frameon=False, loc="upper left", fontsize=8.5)
finish(ax, "C · Drill-down: 5. 12. vs. 7. 12. na spoločných letiskách",
       "BTS, BUD, VIE: Tím 9 (Miláno) vs. Skupina 6 (Londýn) a Skupina 2 (Mníchov), všetko v EUR",
       "c_den_mesto_zdroj.png")

# D – cena letenky pred odletom v dňoch s predstavením vs. bez predstavenia (všetky EUR tímy)
r = [x for x in rows("v_all_qg_cena_predstavenia_predstih") if x["bucket_order"] and x["mena"] == "EUR"]
order_d = [(5, ">60 d"), (4, "30-60 d"), (3, "14-30 d"), (2, "7-14 d"), (1, "<7 d")]
fig, ax = plt.subplots(figsize=(6.8, 3.6))
teams_d = [
    ("team9", ORANGE, "T9 Miláno"),
    ("skupina6", TEAL, "Sk. 6 Londýn"),
    ("skupina2", SLATE, "Sk. 2 Mníchov"),
]
for tc, color, lbl in teams_d:
    xs_s, ys_s, xs_b, ys_b = [], [], [], []
    for idx, (bo, _) in enumerate(order_d):
        row = next((x for x in r if x["team_code"] == tc and int(x["bucket_order"]) == bo), None)
        if row and row["cena_s_predstavenim"]:
            xs_s.append(idx)
            ys_s.append(float(row["cena_s_predstavenim"]))
        if row and row["cena_bez_predstavenia"]:
            xs_b.append(idx)
            ys_b.append(float(row["cena_bez_predstavenia"]))
    if xs_s:
        ax.plot(xs_s, ys_s, color=color, lw=2.2, ls="-", marker="o", ms=4.5, label=f"{lbl} (s predst.)")
    if xs_b:
        ax.plot(xs_b, ys_b, color=color, lw=1.5, ls="--", marker="x", ms=4.5, alpha=0.75, label=f"{lbl} (bez)")
ax.set_xticks(range(len(order_d)), [lbl for _, lbl in order_d])
ax.set_ylim(0, None)
ax.set_xlabel("predstih nákupu pred odletom")
ax.set_ylabel("priemerná cena letenky (EUR)")
ax.legend(frameon=False, loc="upper left", ncol=2, fontsize=7.5)
finish(ax, "D · Cena letenky pred odletom: dni s predstavením vs. bez",
       "plná = deň s divadelným predstavením, čiarkovaná = bez; rozhoduje predstih (<7 d), nie bežné predstavenie",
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
