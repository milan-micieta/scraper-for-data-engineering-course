#!/usr/bin/env python3
"""Technická prezentácia (~10 min) zadania (issue #16).
Použitie: python docs/sprava/tools/grafy.py && python docs/sprava/tools/diagramy.py
          python docs/sprava/tools/prezentacia.py         (potrebuje python-pptx)
Výstup:   docs/sprava/Prezentacia_T9.pptx
"""
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

SPRAVA = Path(__file__).resolve().parent.parent
IMG = SPRAVA / "img"
OUT = SPRAVA / "Prezentacia_T9.pptx"

NAVY, INK, MUTED = RGBColor(0x14, 0x23, 0x3B), RGBColor(0x1E, 0x1E, 0x1E), RGBColor(0x5F, 0x66, 0x70)
BLUE, ORANGE, TINT = RGBColor(0x25, 0x7D, 0xE0), RGBColor(0xF4, 0x72, 0x30), RGBColor(0xEE, 0xF3, 0xFA)
WHITE, ICE = RGBColor(0xFF, 0xFF, 0xFF), RGBColor(0xC9, 0xD8, 0xEE)
HEAD, BODY = "Cambria", "Calibri"

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]
TOTAL = 12


def text(slide, x, y, w, h, runs, size=16, color=INK, font=BODY, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, bullets=False, space=6, italic=False):
    """runs: str | list[str | (str, dict)] – každý prvok zoznamu je odsek"""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    paras = runs if isinstance(runs, list) else [runs]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(space)
        segs = para if isinstance(para, list) else [para]
        for k, seg in enumerate(segs):
            t, o = (seg, {}) if isinstance(seg, str) else seg
            r = p.add_run()
            r.text = ("•  " if bullets and k == 0 else "") + t
            f = r.font
            f.name, f.size = o.get("font", font), Pt(o.get("size", size))
            f.bold, f.italic = o.get("bold", bold), o.get("italic", italic)
            f.color.rgb = o.get("color", color)
    return tb


def rect(slide, x, y, w, h, fill, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    s.line.fill.background()
    s.shadow.inherit = False
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = 0.06
    return s


def image(slide, name, x, y, w=None, h=None):
    return slide.shapes.add_picture(str(IMG / name), Inches(x), Inches(y),
                                    Inches(w) if w else None, Inches(h) if h else None)


def content(title, n, notes, dark=False):
    s = prs.slides.add_slide(BLANK)
    if dark:
        rect(s, 0, 0, 13.333, 7.5, NAVY, MSO_SHAPE.RECTANGLE)
    if title:
        text(s, 0.6, 0.45, 12.1, 0.8, title, 32, WHITE if dark else NAVY, HEAD, True)
    text(s, 12.0, 7.0, 0.75, 0.3, f"{n} / {TOTAL}", 10, ICE if dark else MUTED, align=PP_ALIGN.RIGHT)
    s.notes_slide.notes_text_frame.text = notes
    return s


def stat(slide, x, y, w, value, label, color=NAVY):
    rect(slide, x, y, w, 1.55, TINT)
    text(slide, x + 0.25, y + 0.15, w - 0.5, 0.8, value, 34, color, HEAD, True)
    text(slide, x + 0.25, y + 0.95, w - 0.5, 0.55, label, 13, MUTED)


def code(slide, x, y, w, h, lines, size=11):
    """blok kódu / výpisu: svetlé pozadie, Consolas"""
    rect(slide, x, y, w, h, TINT, MSO_SHAPE.RECTANGLE)
    text(slide, x + 0.15, y + 0.1, w - 0.3, h - 0.2, lines, size, INK, "Consolas", space=0)


# 1 – titul
s = content(None, 1, "Predstavenie tímu a témy: zber cien leteniek do Milána a vstupeniek do La Scaly, "
                     "cez data lake až po dátový sklad a analýzu.", dark=True)
text(s, 0.9, 1.6, 11.5, 0.5, "Dátové inžinierstvo · technická prezentácia zadania", 16, ICE)
text(s, 0.9, 2.2, 11.5, 0.9, "Letenky do Milána a Teatro alla Scala", 40, WHITE, HEAD, True)
text(s, 0.9, 3.25, 11.5, 0.8, "Kedy, odkiaľ a u koho letieť na Primu della Scala 7. 12.?", 24, ICE, HEAD, italic=True)
text(s, 0.9, 5.1, 11.5, 1.2, ["Tím 9:  Milan Mičieta (XX %) · Lucia Michaleková (XX %) · Kristián Mikolaj (XX %)",
                               "7. 12. 2026"], 16, ICE, space=8)

# 2 – doména a zdroje
s = content("Doména a zdroje dát", 2,
            "Reálne dáta: export flight_prices zo zberu 6. 10. – 11. 11. 2026 a export lascala "
            "zo zberu 13. 10. – 3. 11. 2026. Od iných tímov máme dáta všetkých troch skupín: 1, 2 a 6.")
for i, (v, l) in enumerate((("351 913", "cenových snapshotov leteniek"), ("5 týždňov", "zberu, 6. 10. – 11. 11. 2026"),
                            ("5 trás", "VIE, BUD (Kiwi, Ryanair), BTS (Kiwi) → MIL"), ("134 882", "snapshotov La Scala, 92 predstavení"))):
    stat(s, 0.6 + i * 3.08, 1.55, 2.85, v, l, ORANGE if i == 3 else NAVY)
rows = [("Kiwi.com", "agregátor", "Playwright, zachytenie GraphQL", "229 233 riadkov"),
        ("Ryanair", "dopravca", "Playwright + availability API v4", "122 680 riadkov, BUD v HUF"),
        ("Teatro alla Scala", "vstupenky", "Playwright, interný JSON feed", "134 882 riadkov, 2 044 behov"),
        ("ECB", "kurzy mien", "eurofxref-hist.zip", "47 kurzov HUF/EUR"),
        ("Skupiny 1, 2, 6", "iné tímy", "Kafka · MQTT · RabbitMQ · REST · SSE", "všetky 3: sk. 6, 1 aj 2 (8 410 balíkov)")]
tbl = s.shapes.add_table(len(rows) + 1, 4, Inches(0.6), Inches(3.5), Inches(12.1), Inches(3.2)).table
for j, (hd, wd) in enumerate((("Zdroj", 2.6), ("Typ", 1.9), ("Spôsob zberu", 4.3), ("V správe", 3.3))):
    tbl.columns[j].width = Inches(wd)
for i, row in enumerate([("Zdroj", "Typ", "Spôsob zberu", "Stav dát")] + rows):
    for j, v in enumerate(row):
        c = tbl.cell(i, j)
        c.text = v
        c.fill.solid()
        c.fill.fore_color.rgb = NAVY if i == 0 else (WHITE if i % 2 else TINT)
        for p in c.text_frame.paragraphs:
            for r in p.runs:
                r.font.size, r.font.name = Pt(14), BODY
                r.font.bold = i == 0
                r.font.color.rgb = WHITE if i == 0 else INK

# 3 – zber
s = content("Zber leteniek: scheduler → Playwright → append-only DB", 3,
            "Java Spring plánuje, Python Playwright scrapuje. Ukladá sa najlacnejšia priama ponuka. "
            "Do 13. 10. bežal profil local (~4 behy/h), potom prod 1×/h, čo riešime vážením po dňoch.")
image(s, "diag_zber_leteniek.png", 0.6, 1.45, w=12.1)
pts = [("Nemenné snapshoty", "iba INSERT; 1 riadok = najlacnejšia priama ponuka zdroja × miesto × deň"),
       ("Nerovnomerná kadencia", "do 13. 10. ~4 behy/h, potom 1×/h; výpadok 14. 10. 04–11 UTC"),
       ("Chyby zdroja", "Ryanair BUD vracia ceny v HUF a mesto s medzerou „Budapest “")]
for i, (h, d) in enumerate(pts):
    x = 0.6 + i * 4.1
    rect(s, x, 5.05, 3.85, 1.75, TINT)
    text(s, x + 0.25, 5.2, 3.4, 1.5, [([(h, {"bold": True, "color": NAVY, "size": 16})]), d], 14)

# 4 – La Scala
s = content("La Scala: 2 044 behov po 15 min, Prima vypredaná", 4,
            "Export tabuľky lascala potvrdil prod cron každých 15 minút (medián 15,01 min). Jediný výpadok "
            "14. 10. je rovnaký ako pri letenkách, teda stál server. Pri overení na dátach sme našli chybu počítania "
            "miest a nadhodnotený simulovaný predaj.")
for i, (v, l, c) in enumerate((("134 882", "snapshotov, 92 predstavení, 13. 10. – 3. 11.", NAVY),
                               ("15,01 min", "medián intervalu, 98,5 % v 15 ± 1 min", NAVY),
                               ("+33 %", "available_seats počíta miesto za každú tarifu", ORANGE),
                               ("81 %", "snapshotov Otella 7. 12. s 0 voľnými miestami", ORANGE))):
    stat(s, 0.6 + i * 3.08, 1.55, 2.85, v, l, c)
image(s, "f_lascala_dostupnost.png", 0.6, 3.35, h=3.45)
text(s, 7.3, 3.45, 5.4, 3.4, ["December je najdrahší: Ø max 431 € oproti 208 €, Prima 150 – 3 500 €",
                             "7 z 11 predstavení je vypredaných 7 dní vopred, v posledných 2 dňoch už žiadne",
                             "simulovaný predaj 56 156 lístkov, reálne opodstatnených iba 47 %",
                             "mart dim_performance + fact_lascala_snapshot zdieľa dim_date s letenkami"],
     15, bullets=True)

# 5 – generátory a poskytovanie
s = content("Generátory predaja a poskytovanie dát iným tímom", 5,
            "Generátor je deterministický (seed + hash kľúča). Overenie na dátach ukázalo, že kapacita sa "
            "nevynucuje. Analyzované dáta vznikli verziou v1; chyby nájdené pri overení sme 6. 12. opravili v kóde "
            "(metóda v2, schema_version 2) a pokryli 16 unit testami. Historické dáta opravuje ETL.")
rect(s, 0.6, 1.5, 5.9, 5.3, TINT)
text(s, 0.9, 1.7, 5.3, 0.5, "FlightTicketSalesGenerator", 20, NAVY, HEAD, True)
text(s, 0.9, 2.25, 5.4, 1.2, ["r(t) = 0,25 + 1,25·(1 − 0,8·t/60)  [lístkov/h]",
                             "sold = ⌊Δh · r(t) + U⌋, U = rnd(42 ⊕ hash(let) ⊕ slot)",
                             "E[sold] = Δh · r(t): 0,5 (60 dní) … 1,5 /h (odlet)"], 12, INK, "Consolas", space=3)
rows5 = [("Dni do odletu", "0–9", "30–39", "60+"), ("teória r̄ /h", "1,415", "0,926", "0,501"),
         ("pozorované, Δh ≈ 1 h", "1,410", "0,924", "0,502")]
t5 = s.shapes.add_table(3, 4, Inches(0.9), Inches(3.5), Inches(5.3), Inches(1.1)).table
for i, row in enumerate(rows5):
    for j, v in enumerate(row):
        c = t5.cell(i, j)
        c.text = v
        c.fill.solid()
        c.fill.fore_color.rgb = NAVY if i == 0 else WHITE
        for pp in c.text_frame.paragraphs:
            for r in pp.runs:
                r.font.size, r.font.name, r.font.bold = Pt(12), BODY, i == 0
                r.font.color.rgb = WHITE if i == 0 else INK
text(s, 0.9, 4.8, 5.4, 2.0, ["reprodukcia v Pythone: zhoda v 99,45 % riadkov",
                             "2,39 / snapshot = dlhé medzery Δh (výpadky), nie chyba vzorca",
                             "v1: kapacita 189 sa nevynucovala, E[60 dní] = 1 440 lístkov"], 14, bullets=True)
text(s, 6.9, 1.6, 5.8, 0.5, "Nájdené v1 → opravené v2 (6. 12.)", 20, NAVY, HEAD, True)
issues = [("Kapacita 189 sa nevynucovala", "rýchlosť škálovaná na 189 za 60 dní + strop; čas odletu v CET"),
          ("MQTT: 1 správa = 1 snapshot", "v1 bez počtu predaných, 34 % pri 0; v2 iba predaje so sold_tickets"),
          ("MQTT price_eur v HUF (~370×)", "v2 prepočet kurzom ECB; stabilné clientId, perzistencia na disk"),
          ("RabbitMQ event_id neunikátne", "v2 theatre-<evtId>-<id snapshotu>; La Scala miesta raz za zónu")]
for i, (h, d) in enumerate(issues):
    y = 2.35 + i * 1.12
    rect(s, 6.9, y, 0.5, 0.5, BLUE, MSO_SHAPE.OVAL)
    text(s, 6.9, y, 0.5, 0.5, "✓", 18, WHITE, bold=True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    text(s, 7.6, y - 0.05, 5.1, 1.0, [([(h, {"bold": True, "size": 15})]), d], 13, space=2)

# 6 – iné tímy
s = content("Dáta od ostatných tímov: 10 kritérií, skóre 85 · 80 · 52,5", 6,
            "Prijímače sú at-least-once s deduplikáciou podľa event_id a kurzor sa zapisuje až po zápise. "
            "Na Windows sme našli chybu: os.replace pri zápise kurzora zabil SSE vlákno; oprava (retry) je v prijímači. "
            "Hodnotíme 10 kritérií kvality (K1–K10) so stupnicou 0/1/2 a váhami, rozhoduje horší stream tímu. "
            "Skupina 2 získala 85 (najčistejšie balíky bez výpadku, ale 30-dňová história), skupina 6 získala 80 "
            "(celá história, výpadok 73 h), skupina 1 získala 52,5 (chýba mena aj dokumentácia). Pri rovnakých váhach "
            "vychádza skupina 2 a 6 zhodne 80, skupina 1 45.")
for i, (v, l, c) in enumerate((("112 662", "skupina 6: 95 499 letov + 17 163 divadlo", NAVY),
                               ("32 492", "skupina 1: 31 948 letov + 544 divadlo", NAVY),
                               ("8 410", "skupina 2: párov letenka + opera (EUR)", NAVY),
                               ("73 h", "výpadok sk. 6 (5.–8. 11.), nedoplnený", ORANGE))):
    stat(s, 0.6 + i * 3.08, 1.55, 2.85, v, l, c)
rows6 = [("Kritérium (váha)", "Skupina 6", "Skupina 1", "Skupina 2"),
         ("úplnosť · jedinečnosť · validita (35)", "2/2/2: 0 NULL, 0 dup., 0 kar.", "0/2/2: chýba mena aj počet", "2/2/2: 0 dup., 0 kar., EUR"),
         ("konzistencia (15)", "2: 1 porušenie z 95 499", "1: aritmetika sa overiť nedá", "2: 8 410/8 410 párov sedí"),
         ("kontinuita (15)", "0: výpadok 73,3 h bez dopln.", "2: max. medzera 1,2 h", "2: 98,9 % slotov, max. 30 min"),
         ("vierohodnosť · schéma (15)", "2/1: reálne; 2 nezdok. typy", "1/0: umelý tok, bez dok.", "1/1: 6–18 h; 2 rozpory s dok."),
         ("doručenie · dok. · bezp. (20)", "2/2/1: replay celej histórie", "1/0/0: Kafka ≈ 8 d, heslá", "1/2/1: stream 30 d, TLS + env"),
         ("Skóre (0–100)", "80", "52,5", "85")]
t6 = s.shapes.add_table(len(rows6), 4, Inches(0.6), Inches(3.3), Inches(12.1), Inches(3.5)).table
for j, wd in enumerate((3.1, 3.0, 3.0, 3.0)):
    t6.columns[j].width = Inches(wd)
for i, row in enumerate(rows6):
    for j, v in enumerate(row):
        c = t6.cell(i, j)
        c.text = v
        c.fill.solid()
        c.fill.fore_color.rgb = NAVY if i == 0 else (TINT if i == len(rows6) - 1 else WHITE)
        for pp in c.text_frame.paragraphs:
            for r in pp.runs:
                r.font.size, r.font.name = Pt(12), BODY
                r.font.bold = i in (0, len(rows6) - 1)
                r.font.color.rgb = WHITE if i == 0 else INK

# 7 – data lake
s = content("Data lake: landing → raw (nemenné) → staging → DWH", 7,
            "Prijímače zapisujú hneď pri prijatí do landing zóny. scripts/datalake.py ingest presúva nové riadky do "
            "nemennej raw zóny, particionovanej podľa dňa udalosti, chybné do karantény, a vedie katalóg so schémou, "
            "počtami a sha256 aj log pôvodu (lineage). Staging a DWH sa dajú kedykoľvek znova postaviť z raw "
            "(dwh/replay_from_lake.sh); overili sme, že čísla sú rovnaké.")
image(s, "diag_datalake.png", 0.4, 1.45, w=7.2)
code(s, 7.75, 1.45, 5.0, 1.85, ["datalake/",
                               " landing/skupina1,2,6/*.jsonl ← prijímače",
                               " raw/skupina6/flight_sales/",
                               "   dt=2026-11-09/part-<run>.jsonl",
                               "   dt=2026-11-09/part-<run>.manifest.json",
                               " quarantine/<dataset>/run-<id>.jsonl",
                                " _catalog/catalog.json  ingest_log.jsonl"], 11.5)
text(s, 7.75, 3.5, 5.0, 2.8, ["ingest: offset v bajtoch → validácia → dedup (kľúč + hash) → part/deň",
                               "648 816 záznamov, 9 datasetov, 248 súborov, 923 MB",
                               "idempotencia +0 (0,6 s); 88 199 duplicít, 1 v karanténe",
                               "verify sha256: 0 chýb; replay raw → DWH 8:38, rovnaké čísla"], 13, bullets=True)
text(s, 0.6, 6.55, 7.0, 0.4, "raw = bajtovo zhodné so záznamom v landing, metadáta v manifeste; súbory read-only",
     12, MUTED)

# 8 – STAR a ETL
s = content("STAR schéma a ETL v SQL", 8,
            "Z informačného balíčka (príloha A): zrno = 1 pozorovanie pri 1 behu scrapera, bus matica zdieľa dátum. "
            "Periodický snapshot, konformná dim_date zdieľaná s martom La Scala (drill-across). Hlavná transformácia je "
            "prepočet HUF na EUR podľa posledného kurzu ECB k dňu zberu. Bez neho by priemer Ryanairu bol 10 480. "
            "Kontroly kvality bežia pred COMMIT v bloku DO: pri testovacom riadku 'Wien' ETL zlyhal a fakt ostal "
            "nezmenený. Z 79 s vkladu faktu ide 61 s na 9 kontrol cudzích kľúčov.")
image(s, "diag_star.png", 0.5, 1.5, w=7.1)
text(s, 8.0, 1.5, 4.7, 0.5, "ETL (staging → dwh)", 20, NAVY, HEAD, True)
text(s, 8.0, 2.0, 4.7, 2.3, ["inf. balíček → 3 marty, bus matica, SCD 0 / 1 / 2",
                             "full reload v transakcii: 1:31 / 0:37 / 0:42 min",
                             "QA pred COMMIT: chyba → RAISE → ROLLBACK (overené)",
                             "inkrementálne: NOT EXISTS + ON CONFLICT, kľúče stabilné"],
     14, bullets=True)
code(s, 8.0, 4.3, 4.7, 1.8, ["-- HUF → EUR: posledný kurz ECB ≤ deň zberu",
                              "CROSS JOIN LATERAL (",
                              " SELECT e.units_per_eur",
                              " FROM staging.ecb_rate e",
                              " WHERE e.rate_date <= s.scraped_at::date",
                              " ORDER BY e.rate_date DESC LIMIT 1) r",
                              "-- 20 963 HUF → 57,46 EUR (Ryanair BUD)"], 11)

# 9 – analýza: deň
s = content("Odlet 7. 12. stojí 3,7× viac ako 5. 12.", 9,
            "Roll-up podľa mesiaca, potom drill-down na dni v decembri. Premiéra 7. 12. je drahá, ale "
            "najdrahší je 8. 12., teda talianske predĺžené voľno (Immacolata).")
image(s, "b_december.png", 0.5, 1.4, w=7.2)
code(s, 7.95, 1.45, 4.8, 2.05, ["-- váženie: každý deň zberu váha 1",
                               "CREATE VIEW v_daily AS",
                               "SELECT scrape_date_key,",
                               "  departure_date_key,",
                               "  origin_location_key, source_key,",
                               "  avg(price_eur) AS price_eur",
                               "FROM fact_flight_snapshot",
                               "GROUP BY 1, 2, 3, 4;"], 12)
text(s, 7.95, 3.75, 4.8, 2.5, [([("Roll-up ", {"bold": True}), "deň → mesiac → rok (ROLLUP)"]),
                               ([("Slice + drill-down ", {"bold": True}), "december → deň"]),
                               ([("22 € · 82 € · 261 €", {"bold": True, "color": ORANGE}), "  5. · 7. · 8. 12."])],
     14, space=6)
text(s, 0.5, 6.45, 7.2, 0.4, "do 13. 10. 4 behy/h, potom 1/h → bez v_daily by 7 dní zberu malo 40 % váhy", 12, MUTED)

# 10 – analýza: mesto, predajca, predstih
s = content("Na premiéru letieť z Bratislavy cez Kiwi.com", 10,
            "Drill-down deň → letisko → predajca: Ryanair z Budapešti je 5. 12. najlacnejší, 7. 12. najdrahší. "
            "Skorší nákup pri 7. 12. nepomohol, ale dáta končia 26 dní pred odletom.")
image(s, "c_den_mesto_zdroj.png", 0.5, 1.4, w=6.3)
image(s, "d_kedy_kupit.png", 6.95, 1.4, w=5.85)
text(s, 0.6, 5.55, 6.1, 1.3, ["7. 12.: BTS Kiwi 54 € (min 29 €)", "Ryanair BUD: 18 € → 121 €"], 16, bullets=True)
text(s, 7.0, 5.55, 5.7, 1.3, ["8 → 3 týždne vopred: 75–85 €, bez poklesu",
                             "všeobecne (CUBE): 14–30 dní 43 €, sobota 39 €"], 16, bullets=True)

# 11 – query plan
s = content("Plán dotazu: selekcia na fakte, nie na dimenzii", 11,
            "Dotaz nad 5 tabuľkami (fakt + 4 dimenzie). Filter cez dim_date nevyužije FK index, lebo Postgres "
            "neprenesie podmienku z dimenzie na fakt (nemá star join). Seq Scan cost = 4 723 stránok × 1 + 351 913 × 0,01 "
            "= 8 242, presne podľa plánu. Odhad skupín 26 511 vs 56: chýbali štatistiky dimenzií. Navyše odhad 2 410 namiesto 26 516 riadkov viedol k Nested Loop. Filter na smart "
            "key faktu dal bitmap index scan a presný odhad.")
rows = [("Variant", "Prístup k faktu", "Odhad / skutočnosť", "Čas"),
        ("P1 bez FK indexov", "Seq Scan 351 913", "2 410 / 26 516", "80,7 ms"),
        ("P2 s indexmi, filter dim_date", "Seq Scan 351 913", "2 410 / 26 516", "76,1 ms"),
        ("P3 filter date_key na fakte", "Bitmap Index Scan", "26 511 / 26 516", "49,7 ms")]
tbl = s.shapes.add_table(4, 4, Inches(0.6), Inches(1.45), Inches(12.1), Inches(1.6)).table
for j, wd in enumerate((4.2, 3.2, 2.9, 1.8)):
    tbl.columns[j].width = Inches(wd)
for i, row in enumerate(rows):
    for j, v in enumerate(row):
        c = tbl.cell(i, j)
        c.text = v
        c.fill.solid()
        c.fill.fore_color.rgb = NAVY if i == 0 else (TINT if i == 3 else WHITE)
        for p in c.text_frame.paragraphs:
            for r in p.runs:
                r.font.size, r.font.name = Pt(14), BODY
                r.font.bold = i in (0, 3)
                r.font.color.rgb = WHITE if i == 0 else INK
code(s, 0.6, 3.3, 8.3, 2.75, ["P3: EXPLAIN (ANALYZE, BUFFERS)",
                              "GroupAggregate  (rows=26511) (actual rows=56)",
                              "  -> Sort  (actual rows=26516)  quicksort 2424kB",
                              "    -> 4× Hash Join (date, location, source, lead)",
                              "      -> Bitmap Heap Scan on fact_flight_snapshot",
                              "           (rows=26511) (actual rows=26516)",
                              "           Heap Blocks: exact=3714 (z 4 723)",
                              "        -> Bitmap Index Scan on ix_ffs_departure_date",
                              "Execution Time: 49.683 ms"], 13)
stat(s, 9.2, 3.3, 3.5, "−35 %", "času s P3, buffre −22 %", ORANGE)
text(s, 9.2, 5.0, 3.5, 1.9, ["cost P3 11 807 > P1 9 597, no P1 podcenil riadky 11×",
                             "korelácia: zber 1,00, odlet 0,51 → 79 % stránok pre 7,5 % riadkov"], 13, bullets=True)

# 12 – závery
s = content(None, 12, "Zhrnutie a otvorené body. Ďakujeme, otázky.", dark=True)
text(s, 0.9, 0.8, 11.5, 0.8, "Závery", 36, WHITE, HEAD, True)
items = [("Pipeline funguje end-to-end", "zber aj dáta iných tímov → landing → raw → staging → 3 STAR marty → analýza; replay z raw overený"),
         ("Kvalita: ETL pre históriu, oprava v kóde pre budúcnosť", "HUF → EUR, trim miest, váženie zberu; generátor, MQTT, RabbitMQ a scrapery opravené (v2, testy)"),
         ("Príbeh", "7. 12. z BTS cez Kiwi (Ø 54 €); lacnejšie priletieť 5. 12. z BUD Ryanairom (~18 €); Otello takmer vždy vypredaný"),
         ("Otvorené", "GBP bez kurzu ECB, skupina 2 len 30 dní histórie, stiahnutie zóny La Scaly vyzerá ako predaj, ingest bez plánovača")]
for i, (h, d) in enumerate(items):
    y = 1.9 + i * 1.2
    rect(s, 0.9, y + 0.08, 0.5, 0.5, ORANGE if i == 3 else BLUE, MSO_SHAPE.OVAL)
    text(s, 0.9, y + 0.08, 0.5, 0.5, str(i + 1), 16, WHITE, bold=True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    text(s, 1.7, y, 10.8, 1.1, [([(h, {"bold": True, "size": 20, "color": WHITE})]), d], 16, ICE, space=2)

prs.save(OUT)
print("uložené:", OUT)
