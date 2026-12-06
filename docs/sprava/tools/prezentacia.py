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
s = content(None, 1,
            "[0:00–0:25 | 25 s]\n"
            "Dobrý deň, sme Tím 9 a v našom zadaní sme postavili kompletný dátový pipeline pre doménu cien "
            "jednosmerných leteniek do Milána a vstupeniek do Teatro alla Scala. Celú prácu spája jedna konkrétna "
            "biznis otázka: kedy, odkiaľ a u koho je najvýhodnejšie letieť na Primu della Scala 7. decembra? "
            "Prejdeme si cestu dát od zberu a generátorov cez výmenu s inými tímami a data lake až po DWH, analýzu a query plán.",
            dark=True)
text(s, 0.9, 1.6, 11.5, 0.5, "Dátové inžinierstvo · technická prezentácia zadania", 16, ICE)
text(s, 0.9, 2.2, 11.5, 0.9, "Letenky do Milána a Teatro alla Scala", 40, WHITE, HEAD, True)
text(s, 0.9, 3.25, 11.5, 0.8, "Kedy, odkiaľ a u koho letieť na Primu della Scala 7. 12.?", 24, ICE, HEAD, italic=True)
text(s, 0.9, 5.1, 11.5, 1.2, ["Tím 9:  Milan Mičieta (XX %) · Lucia Michaleková (XX %) · Kristián Mikolaj (XX %)",
                               "7. 12. 2026"], 16, ICE, space=8)

# 2 – doména a zdroje
s = content("Doména a zdroje dát", 2,
            "[0:25–1:15 · 50 s]\n"
            "Všetky výsledky v správe aj prezentácii stoja na reálne nazbieraných dátach. Za päť týždňov, od 6. októbra "
            "do 11. novembra, sme nazbierali 351 913 cenových snapshotov priamych leteniek na piatich trasách z Viedne, "
            "Budapešti a Bratislavy do Milána – z agregátora Kiwi.com (229 tisíc riadkov) a priamo od dopravcu Ryanair "
            "(122 tisíc riadkov). K tomu máme 134 882 snapshotov Teatro alla Scala za 92 predstavení, referenčné kurzy ECB "
            "na prepočet forintov na eurá a dáta od všetkých troch cudzích skupín – skupiny 6, skupiny 1 aj skupiny 2, "
            "od ktorej máme 8 410 balíkov letenka a vstupenka.")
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
            "[1:15–2:00 · 45 s]\n"
            "Zber leteniek riadi Java Spring Boot pomocou plánovačov, ktoré spúšťajú Python skripty s Playwrightom. "
            "Pri Kiwi zachytávame priamo GraphQL odpovede prehliadača, pri Ryanairi voláme ich availability API v4. "
            "Vždy ukladáme iba najlacnejšiu priamu ponuku do append-only tabuľky v Postgrese. Pri overení dát sme zistili "
            "dve veci: po prvé, kadencia nebola rovnomerná – do 13. októbra bežal lokálny profil zhruba štyrikrát za hodinu, "
            "potom produkčný raz za hodinu a 14. októbra bol sedemhodinový výpadok servera, preto v analýzach vážime po dňoch. "
            "Po druhé, Ryanair pre Budapešť vracia ceny v HUF a názov mesta s medzerou na konci, čo čistíme až v ETL.")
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
            "[2:00–2:50 · 50 s]\n"
            "Pri La Scale bežal scraper každých 15 minút – z 2 044 behov má 98,5 % interval 15 ± 1 minútu a jediný výpadok "
            "14. októbra sa zhoduje s letenkami, takže stál celý server. Kontrola surového JSON feedu odhalila dve chyby: "
            "pole available_seats nadhodnocuje voľné miesta o 33 %, pretože rovnaké sedadlo počíta zvlášť za každú cenovú tarifu, "
            "takže v stagingu počítame každú zónu iba raz. Zároveň zo 56 156 simulovaných lístkov je reálne opodstatnených len 47 %. "
            "Graf ukazuje, že 7 z 11 predstavení je vypredaných už týždeň vopred, december je viac než dvojnásobne drahší "
            "a premiéra Otella 7. decembra bola vypredaná v 81 % snapshotov.")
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
            "[2:50–3:45 · 55 s]\n"
            "Keďže ani aerolínie, ani La Scala nezverejňujú reálny počet predaných lístkov, dopĺňame dáta deterministickým "
            "generátorom – rýchlosť predaja rastie s blížiacim sa odletom z 0,5 na 1,5 lístka za hodinu a náhodná zložka "
            "vychádza z pevného seedu a hashu letu. Pri nezávislej reprodukcii v Pythone sme dosiahli zhodu v 99,45 % riadkov. "
            "Audit verzie v1, ktorou vznikli historické dáta, odhalil štyri chyby: kapacita 189 sa nevynucovala, MQTT posielalo "
            "správu za každý snapshot aj pri nule predajov, ceny z Budapešti išli v HUF ako price_eur a RabbitMQ nemalo unikátne "
            "event_id. Všetky štyri sme 6. decembra opravili do verzie v2 a pokryli 16 unit testami; históriu koriguje ETL.")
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
            "[3:45–4:45 · 60 s]\n"
            "Pre dáta ostatných tímov sme napísali at-least-once prijímače s deduplikáciou podľa event_id, ktoré zapisujú kurzor "
            "až po uložení správy na disk. Na Windows sme pri tom opravili chybu v os.replace, ktorá bez retry zastavila SSE vlákno. "
            "Všetky tri tímy hodnotíme jednotnou maticou desiatich kritérií K1 až K10, kde rozhoduje horší stream tímu. "
            "Skupina 2 získala 85 bodov za 8 410 čistých balíkov letenka a opera v eurách bez výpadkov, slabinou je len 30-dňová história. "
            "Skupina 6 získala 80 bodov – má 112 662 udalostí a kompletnú históriu, body stratila za 73-hodinový výpadok. "
            "Skupina 1 má 52,5 bodu – 32 492 záznamov bez meny a dokumentácie s heslami v kóde. Pri rovnakých váhach majú skupiny 2 a 6 zhodne 80.")
for i, (v, l, c) in enumerate((("112 662", "skupina 6: 95 499 letov + 17 163 divadlo", NAVY),
                               ("32 492", "skupina 1: 31 948 letov + 544 divadlo", NAVY),
                               ("8 410", "skupina 2: párov letenka + opera (EUR)", NAVY),
                               ("73 h", "výpadok sk. 6 (5.–8. 11.), nedoplnený", ORANGE))):
    stat(s, 0.6 + i * 3.08, 1.55, 2.85, v, l, c)
rows6 = [("Kritérium (váha)", "Skupina 6", "Skupina 1", "Skupina 2"),
         ("úplnosť · jedinečnosť · validita (35)", "2/2/2: 0 NULL, 0 duplicít, 0 chýb", "0/2/2: chýba mena aj počet", "2/2/2: 0 duplicít, 0 chýb, EUR"),
         ("konzistencia (15)", "2: 1 porušenie z 95 499", "1: aritmetika sa nedá overiť", "2: 8 410/8 410 párov sedí"),
         ("kontinuita (15)", "0: výpadok 73,3 h bez doplnenia", "2: bez výpadku (max. 1,2 h)", "2: 98,9 % slotov (max. 30 min)"),
         ("vierohodnosť · schéma (15)", "2/1: reálne ceny; 2 nezdok. typy", "1/0: umelý tok, bez dokumentácie", "1/1: rozvrh 6–18 h; 2 rozpory"),
         ("doručenie · dok. · bezp. (20)", "2/2/1: replay celej histórie", "1/0/0: Kafka ~8 dní, heslá v kóde", "1/2/1: história 30 dní, TLS + env"),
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
            "[4:45–5:40 · 55 s]\n"
            "Všetky vlastné aj cudzie zdroje najprv tečú do súborového data lake-u, ktorý spravuje scripts/datalake.py nad štandardnou "
            "knižnicou Pythonu. Oddelili sme meniteľnú landing zónu od nemennej raw zóny particionovanej podľa UTC dňa udalosti. "
            "Každý part-súbor v raw je bajtovo zhodný so vstupom, je read-only a má vedľa seba manifest so SHA-256, profilom schémy "
            "a lineage späť na čísla riadkov v landing súbore. Spolu držíme 648 816 záznamov v 9 datasetoch, 248 súboroch a 923 MB. "
            "Ingest je inkrementálny a idempotentný – opakovaný beh nepridá nič a skončí za 0,6 sekundy. Odfiltrovali sme 88 199 duplicít "
            "a jeden useknutý riadok La Scaly skončil v karanténe. Príkaz verify potvrdil 0 chýb a replay z raw do DWH dal identické čísla.")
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
                               "opakovaný beh: +0 riadkov (0,6 s); 88 199 duplicít, 1 v karanténe",
                               "verify sha256: 0 chýb; replay raw → DWH 8:38, rovnaké čísla"], 13, bullets=True)
text(s, 0.6, 6.55, 7.0, 0.4, "raw = bajtovo zhodné so záznamom v landing, metadáta v manifeste; súbory read-only",
     12, MUTED)

# 8 – STAR a ETL
s = content("STAR schéma a ETL v SQL", 8,
            "[5:40–6:40 · 60 s]\n"
            "Dátový sklad vychádza z informačného balíčka v prílohe A: navrhli sme tri STAR marty – letenky, La Scala a cudzie tímy – "
            "ktoré zdieľajú konformné dimenzie dim_date, dim_location, dim_lead_time a dim_currency pre drill-across dotazy. "
            "Hlavnou transformáciou je prepočet maďarských forintov na eurá pomocou CROSS JOIN LATERAL na posledný kurz ECB k dňu zberu; "
            "bez neho by priemer Ryanairu z Budapešti bol vyše 10 tisíc namiesto reálnych 57 eur. Každý full reload beží v jednej "
            "transakcii s kontrolami kvality pred COMMIT – pri testovacom riadku Wien ETL vyhodil chybu a urobil ROLLBACK. "
            "Pre externý mart máme overené aj inkrementálne ETL so stabilnými surogátnymi kľúčmi.")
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

# 9 – analýza: deň (všetky tímy)
s = content("7. 12. stojí 3,7× viac – čisto taliansky efekt", 9,
            "[6:40–7:25 · 45 s]\n"
            "Prejdime k analýze. Pretože do 13. októbra bežal náš scraper štyrikrát za hodinu a potom raz za hodinu, naše ceny "
            "vážime cez pohľad v_daily, aby mal každý deň zberu váhu 1. V spoločnom pohľade v_all_flights_daily potom porovnávame "
            "naše ceny leteniek do Milána s cenami ostatných tímov – Skupina 6 do Londýna a Skupina 2 do Mníchova v eurách, "
            "a oddelene Skupina 1 bez meny. Na grafe vidíme, že v Miláne stojí sobota 5. decembra len 22 eur, pondelok 7. decembra "
            "na Primu 82 eur (3,7-násobok) a utorok 8. decembra na sviatok Immacolata až 261 eur. Čiary ostatných tímov dokazujú, "
            "že ide o lokálny taliansky efekt – Londýn v ten istý deň dokonca klesá na 90 eur.")
image(s, "b_december.png", 0.45, 1.4, w=7.45)
code(s, 8.05, 1.45, 4.7, 2.2, ["-- zjednotené pohľady v_all_flights_daily",
                               "SELECT full_date,",
                               " avg(price_eur) FILTER (WHERE team='team9'),",
                               " avg(price_eur) FILTER (WHERE team='skupina6'),",
                               " avg(price_eur) FILTER (WHERE team='skupina2')",
                               "FROM v_all_flights_daily JOIN dim_date ...",
                               "WHERE year=2026 AND month=12 AND day<=14;"], 11)
text(s, 8.05, 3.85, 4.7, 2.6, [([("Miláno (T9): ", {"bold": True}), "22 € · 82 € · 261 € (5. · 7. · 8. 12.)"]),
                               ([("Londýn (Sk. 6): ", {"bold": True}), "8. 12. klesá na 90 € (r = −0,09)"]),
                               ([("Mníchov (Sk. 2): ", {"bold": True}), "213–343 € (tradiční dopravcovia)"]),
                               ([("Skupina 1 (XXX): ", {"bold": True}), "35–66 bez meny, bez špičky 8. 12."])],
     13.5, space=6)
text(s, 0.5, 6.55, 7.4, 0.4, "v_daily dáva každému dňu nášho zberu váhu 1; v_all_qb_december_den porovnáva všetky 4 tímy", 11.5, MUTED)

# 10 – analýza: mesto, predajca, predstih a súvislosť s predstaveniami (všetky tímy)
s = content("Cena letenky: rozhoduje predstih a sviatok, nie bežné predstavenie", 10,
            "[7:25–8:15 · 50 s]\n"
            "Keďže počty predajov cudzích tímov sú generované, neporovnávame ich objemy, ale súvislosť medzi reálnou cenou letenky "
            "pred odletom a termínmi divadelných predstavení naprieč všetkými štyrmi tímami. Graf vľavo porovnáva spoločné letiská "
            "Bratislava, Budapešť a Viedeň: 7. decembra do Milána vychádza najlepšie Bratislava cez Kiwi za 54 eur, kým na tých "
            "istých letiskách stoja lety Skupiny 6 do Londýna 70 až 134 eur a Skupiny 2 do Mníchova 276 až 343 eur. "
            "Graf vpravo dáva hlavnú odpoveď: bežné predstavenie ceny leteniek nezvyšuje – v Miláne je rozdiel len 60 centov, "
            "v Londýne aj Mníchove sú dni bez predstavenia dokonca drahšie, lebo pripadajú na sviatočné termíny mimo repertoáru. "
            "Cenu naprieč všetkými tímami ťahá predstih pred odletom (posledný týždeň je o 62 až 112 % drahší) a v Miláne až "
            "kombinácia Opery, Primy 7. decembra a sviatku 8. decembra.")
image(s, "c_den_mesto_zdroj.png", 0.45, 1.4, w=6.55)
image(s, "d_kedy_kupit.png", 7.1, 1.4, w=5.75)
text(s, 0.55, 5.5, 6.4, 1.4, ["Na Primu 7. 12. najlacnejšie: Bratislava cez Kiwi (54 €, min. 29 €)",
                              "Rovnaké letiská pre iné mestá: Londýn 70–134 €, Mníchov 276–343 €"], 13.5, bullets=True)
text(s, 7.15, 5.5, 5.65, 1.4, ["Bežné predstavenie cenu nedvíha (Miláno +0,6 €, Londýn/Mníchov menej)",
                               "Hlavný faktor je predstih <7 d (+62 až +112 %) a Opera / Prima / sviatok"], 13.5, bullets=True)

# 11 – query plan
s = content("Plán dotazu: selekcia na fakte, nie na dimenzii", 11,
            "[8:15–9:15 · 60 s]\n"
            "Na záver technickej časti sme analyzovali plán vykonania komplexného dotazu nad piatimi tabuľkami – faktom a štyrmi "
            "dimenziami – s filtrom na december 2026. V prvom variante bez FK indexov urobil Postgres Seq Scan všetkých 351 913 "
            "riadkov za 80,7 milisekundy. Ani po pridaní FK indexov v druhom variante sa plán nezmenil, lebo Postgres nemá "
            "optimalizáciu star join a neprenesie filter z dim_date na fakt, pričom 11-násobne podcenil počet riadkov. "
            "V treťom variante sme preto filtrovali smart key departure_date_key priamo na fakte: odhad sa spresnil na 26 511 "
            "oproti 26 516 riadkom, plánovač prepol na Bitmap Index Scan, buffre klesli o 22 % a čas o 35 % na 49,7 milisekundy. "
            "Čítanie 79 % stránok pre 7,5 % riadkov vysvetľuje korelácia – tabuľka je zoradená podľa zberu, nie podľa odletu.")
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
text(s, 9.2, 5.0, 3.5, 1.9, ["P3 má vyšší cost len preto, že P1 podcenil riadky 11×",
                             "korelácia: zber 1,00 vs. odlet 0,51 → číta 79 % stránok pre 7,5 % riadkov"], 13, bullets=True)

# 12 – závery
s = content(None, 12,
            "[9:15–10:00 · 45 s]\n"
            "Ak to zhrniem v štyroch bodoch: po prvé, celý pipeline funguje end-to-end od reálneho zberu a troch cudzích tímov "
            "cez nemenný data lake až po tri STAR marty a analytiku s overeným replayom. Po druhé, problémy s kvalitou sme riešili "
            "v ETL pre históriu a opravami v2 s unit testami pre budúcnosť. Po tretie, bežné predstavenie ceny leteniek nedvíha – "
            "rozhoduje predstih a sviatky; na Primu 7. decembra je najlepšia Bratislava cez Kiwi za 54 eur, alebo priletieť už "
            "5. decembra Ryanairom z Budapešti za 18 eur, hoci samotný Otello je takmer neustále vypredaný. Po štvrté, otvorené "
            "ostávajú štyri známe obmedzenia: kurz GBP, 30-dňová história skupiny 2, stiahnutie zóny La Scaly a plánovač ingestu. "
            "Ďakujeme za pozornosť a radi zodpovieme vaše otázky.",
            dark=True)
text(s, 0.9, 0.8, 11.5, 0.8, "Závery", 36, WHITE, HEAD, True)
items = [("Pipeline funguje end-to-end", "zber aj dáta iných tímov → landing → raw → staging → 3 STAR marty → analýza; replay z raw overený"),
         ("Kvalita: ETL pre históriu, oprava v kóde pre budúcnosť", "HUF → EUR, trim miest, váženie zberu; generátor, MQTT, RabbitMQ a scrapery opravené (v2, testy)"),
         ("Príbeh", "bežné predstavenie cenu nedvíha – rozhoduje predstih a sviatok; 7. 12. BTS Kiwi (54 €), 5. 12. BUD Ryanair (18 €); Otello vypredaný"),
         ("Otvorené", "GBP bez kurzu ECB, skupina 2 len 30 dní histórie, stiahnutie zóny La Scaly vyzerá ako predaj, ingest bez plánovača")]
for i, (h, d) in enumerate(items):
    y = 1.9 + i * 1.2
    rect(s, 0.9, y + 0.08, 0.5, 0.5, ORANGE if i == 3 else BLUE, MSO_SHAPE.OVAL)
    text(s, 0.9, y + 0.08, 0.5, 0.5, str(i + 1), 16, WHITE, bold=True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    text(s, 1.7, y, 10.8, 1.1, [([(h, {"bold": True, "size": 20, "color": WHITE})]), d], 16, ICE, space=2)

prs.save(OUT)
print("uložené:", OUT)
