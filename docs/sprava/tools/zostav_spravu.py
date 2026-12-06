#!/usr/bin/env python3
"""Zostaví technickú správu (Word .docx) z Markdown kapitol docs/sprava/0*.md a INFORMACNY_BALICEK.md (issue #15).

Použitie:  python docs/sprava/tools/grafy.py && python docs/sprava/tools/diagramy.py
           python docs/sprava/tools/zostav_spravu.py          (potrebuje python-docx)
Výstup:    docs/sprava/Technicka_sprava_T9.docx  (obsah sa naplní vo Worde: F9 / Aktualizovať pole)

Podporovaný Markdown: nadpisy, odseky, odrážky / číslované zoznamy (2 úrovne), tabuľky, bloky kódu,
citácie (>), obrázky, **tučné**, *kurzíva*, `kód`, [odkaz](url). Bloky ```mermaid sa nahradia PNG
z diagramy.py.
"""
import re
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

SPRAVA = Path(__file__).resolve().parent.parent
ROOT = SPRAVA.parent.parent
OUT = SPRAVA / "Technicka_sprava_T9.docx"
CHAPTERS = sorted(SPRAVA.glob("0[1-9]_*.md"))
MERMAID_IMG = {"01": "diag_zber_leteniek.png", "02": "diag_zber_lascala.png",
               "06": "diag_datalake.png", "07": "diag_star.png"}
TEAM = ["Milan Mičieta", "Lucia Michaleková", "Kristián Mikolaj"]
ACCENT = RGBColor(0x1F, 0x4E, 0x8C)

# ---------------------------------------------------------------- dokument a štýly
doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
sec.left_margin = sec.right_margin = Cm(2.2)
sec.top_margin = sec.bottom_margin = Cm(2.2)
TEXT_W = Cm(21 - 4.4)

st = doc.styles
st["Normal"].font.name = "Calibri"
st["Normal"].font.size = Pt(11)
st["Normal"].paragraph_format.space_after = Pt(6)
st["Normal"].paragraph_format.line_spacing = 1.1
for name, size, before in (("Heading 1", 16, 18), ("Heading 2", 13, 14), ("Heading 3", 11.5, 10), ("Heading 4", 11, 8)):
    s = st[name]
    s.font.name, s.font.size, s.font.bold, s.font.color.rgb = "Calibri", Pt(size), True, ACCENT
    s.paragraph_format.space_before, s.paragraph_format.space_after = Pt(before), Pt(6)
    s.paragraph_format.keep_with_next = True
    rfonts = s.element.get_or_add_rPr().get_or_add_rFonts()
    for att in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        rfonts.attrib.pop(qn(att), None)
    rfonts.set(qn("w:ascii"), "Calibri")
    rfonts.set(qn("w:hAnsi"), "Calibri")
st["Heading 1"].paragraph_format.page_break_before = True


def shade(el, color):
    pr = el.get_or_add_pPr() if hasattr(el, "get_or_add_pPr") else el.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color)
    pr.append(shd)


def field(paragraph, instr):
    r = paragraph.add_run()
    for tag, text in (("begin", None), (None, instr), ("separate", None), (None, "—"), ("end", None)):
        if tag:
            fc = OxmlElement("w:fldChar")
            fc.set(qn("w:fldCharType"), tag)
            r._r.append(fc)
        elif text == instr:
            it = OxmlElement("w:instrText")
            it.set(qn("xml:space"), "preserve")
            it.text = instr
            r._r.append(it)
        else:
            t = OxmlElement("w:t")
            t.text = text
            r._r.append(t)


# ---------------------------------------------------------------- inline formát
INLINE = re.compile(r"(\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\(([^)]+)\)|(?<![\w*])\*([^*\s][^*]*?)\*(?!\w))")


def add_inline(p, text, size=None, bold=False):
    pos = 0
    for m in INLINE.finditer(text):
        if m.start() > pos:
            _run(p, text[pos:m.start()], size, bold)
        if m.group(2) is not None:
            add_inline(p, m.group(2), size, True)
        elif m.group(3) is not None:
            r = _run(p, m.group(3), size, bold)
            r.font.name = "Consolas"
            r.font.size = Pt((size or 11) - 1.5)
            r.font.color.rgb = RGBColor(0x33, 0x33, 0x33)
        elif m.group(4) is not None:
            add_inline(p, m.group(4), size, bold)
        else:
            _run(p, m.group(6), size, bold).italic = True
        pos = m.end()
    if pos < len(text):
        _run(p, text[pos:], size, bold)


def _run(p, text, size, bold):
    r = p.add_run(text)
    if size:
        r.font.size = Pt(size)
    if bold:
        r.bold = True
    return r


# ---------------------------------------------------------------- blokové prvky
def add_table(rows):
    rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    header, body = rows[0], [r for r in rows[2:]]
    ncol = len(header)
    t = doc.add_table(rows=1 + len(body), cols=ncol)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    size = 9 if ncol <= 5 else 8
    for i, row in enumerate([header] + body):
        for j in range(ncol):
            cell = t.cell(i, j)
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.0
            add_inline(p, row[j] if j < len(row) else "", size, bold=(i == 0))
            if i == 0:
                shade(cell._tc, "DCE6F2")
    # opakovať hlavičku na novej strane
    trPr = t.rows[0]._tr.get_or_add_trPr()
    h = OxmlElement("w:tblHeader")
    h.set(qn("w:val"), "true")
    trPr.append(h)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def add_code(lines):
    for i, line in enumerate(lines):
        p = doc.add_paragraph()
        pf = p.paragraph_format
        pf.space_after = Pt(0) if i < len(lines) - 1 else Pt(8)
        pf.space_before = Pt(0)
        pf.line_spacing = 1.0
        pf.left_indent = Cm(0.2)
        r = p.add_run(line if line else " ")
        r.font.name = "Consolas"
        r.font.size = Pt(8)
        shade(p._p, "F3F3F3")


def add_image(path, caption=None, width=None):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = bool(caption)
    p.add_run().add_picture(str(path), width=width or Cm(15.5))
    if caption:
        c = doc.add_paragraph()
        c.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = c.add_run(caption)
        r.italic, r.font.size = True, Pt(9)


LIST_RE = re.compile(r"^(\s*)([-*]|\d+\.)\s+(.*)$")


def render_markdown(md, chapter=None, heading_map=None):
    lines = md.splitlines()
    i, para = 0, []

    def flush():
        if para:
            p = doc.add_paragraph()
            add_inline(p, " ".join(s.strip() for s in para))
            para.clear()

    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if s.startswith("```"):
            flush()
            lang = s[3:].strip()
            j = i + 1
            while not lines[j].strip().startswith("```"):
                j += 1
            block = lines[i + 1:j]
            if lang == "mermaid":
                add_image(SPRAVA / "img" / MERMAID_IMG[chapter])
            else:
                add_code(block)
            i = j + 1
            continue
        if not s or s == "---":
            flush()
            i += 1
            continue
        if s.startswith("Podklad pre technickú správu"):  # pracovná poznámka kapitoly
            while i < len(lines) and lines[i].strip():
                i += 1
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", s)
        if m:
            flush()
            level, text = len(m.group(1)), m.group(2)
            if heading_map:
                level, text = heading_map(level, text)
            doc.add_heading(re.sub(r"[*`]", "", text), level=level)
            i += 1
            continue
        if s.startswith("|"):
            flush()
            j = i
            while j < len(lines) and lines[j].strip().startswith("|"):
                j += 1
            add_table(lines[i:j])
            i = j
            continue
        m = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)$", s)
        if m:
            flush()
            add_image(SPRAVA / m.group(2), width=Cm(14.5))
            i += 1
            continue
        if s.startswith(">"):
            flush()
            q = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                q.append(lines[i].strip()[1:].strip())
                i += 1
            for chunk in " ".join(x if x else "\n" for x in q).split("\n"):
                if chunk.strip():
                    p = doc.add_paragraph()
                    p.paragraph_format.left_indent = Cm(0.6)
                    shade(p._p, "EEF3FA")
                    add_inline(p, chunk.strip(), 10)
            continue
        m = LIST_RE.match(line)
        if m:
            flush()
            indent, marker, text = m.groups()
            j = i + 1  # pokračovacie riadky položky
            while j < len(lines) and lines[j].strip() and not LIST_RE.match(lines[j]) \
                    and lines[j].startswith(" ") and not lines[j].strip().startswith(("|", "```", ">")):
                text += " " + lines[j].strip()
                j += 1
            lvl = 1 if len(indent) >= 2 else 0
            if marker[0].isdigit():  # číslo z Markdownu (Word by inak číslovanie nereštartoval)
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Cm(0.63 * (lvl + 1))
                p.paragraph_format.first_line_indent = Cm(-0.63)
                p.add_run(marker + "\t")
            else:
                p = doc.add_paragraph(style="List Bullet 2" if lvl else "List Bullet")
            p.paragraph_format.space_after = Pt(2)
            add_inline(p, text)
            i = j
            continue
        para.append(line)
        i += 1
    flush()


# ---------------------------------------------------------------- titulná strana
for _ in range(5):
    doc.add_paragraph()
for text, size, bold, color in (
        ("Technická univerzita v Košiciach · Fakulta elektrotechniky a informatiky", 11, False, None),
        ("Dátové inžinierstvo", 13, False, None),
        ("", 11, False, None),
        ("Technická správa zadania", 24, True, ACCENT),
        ("Ceny leteniek do Milána a Teatro alla Scala:", 15, False, None),
        ("zber, data lake, dátový sklad a analýza", 15, False, None),
        ("", 11, False, None),
        ("Tím 9", 13, True, None)):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(text)
    r.font.size, r.bold = Pt(size), bold
    if color:
        r.font.color.rgb = color
t = doc.add_table(rows=1 + len(TEAM), cols=2)
t.style = "Table Grid"
t.alignment = WD_TABLE_ALIGNMENT.CENTER
for i, (a, b) in enumerate([("Člen tímu", "Podiel na práci")] + [(n, "XX %") for n in TEAM]):
    for j, v in enumerate((a, b)):
        c = t.cell(i, j)
        c.width = Cm(6 if j == 0 else 4)
        p = c.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER if j else WD_ALIGN_PARAGRAPH.LEFT
        r = p.add_run(v)
        r.bold = i == 0
        if i == 0:
            shade(c._tc, "DCE6F2")
for _ in range(6):
    doc.add_paragraph()
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.add_run("Košice, 7. 12. 2026")

# ---------------------------------------------------------------- obsah
p = doc.add_paragraph()
p.add_run().add_break(WD_BREAK.PAGE)
h = doc.add_paragraph()
r = h.add_run("Obsah")
r.bold, r.font.size, r.font.color.rgb = True, Pt(16), ACCENT
toc_anchor = doc.add_paragraph()
toc_anchor.paragraph_format.space_after = Pt(0)

# zapnúť automatickú aktualizáciu polí (čísla strán) pri otvorení vo Worde
upd = OxmlElement("w:updateFields")
upd.set(qn("w:val"), "true")
doc.settings.element.append(upd)

# päta s číslom strany
fp = sec.footer.paragraphs[0]
fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
field(fp, "PAGE")

# ---------------------------------------------------------------- úvod
UVOD = """# Úvod

**Doména.** Sledujeme ceny jednosmerných priamych leteniek z Viedne, Bratislavy a Budapešti
do Milána a ponuku vstupeniek do Teatro alla Scala v Miláne. Spoločný príbeh: otvorenie
sezóny La Scaly (*Prima della Scala*, 7. 12. 2026) a jeho vplyv na ceny leteniek.

**Zdroje dát.**

| Zdroj | Typ | Spôsob zberu | Reálne dáta v správe |
|---|---|---|---|
| Kiwi.com | agregátor leteniek | Playwright, zachytenie GraphQL odpovedí | áno, 229 233 snapshotov |
| Ryanair | dopravca | Playwright + availability API v4 | áno, 122 680 snapshotov |
| Teatro alla Scala | predaj vstupeniek | Playwright, interný JSON feed | áno, 134 882 snapshotov (kapitola 2) |
| ECB | referenčné kurzy | `eurofxref-hist.zip` | áno, kurzy HUF/EUR |
| Skupiny 1, 2, 6 | dáta iných tímov | Kafka, MQTT, RabbitMQ, REST, SSE | áno, všetky tri (kapitola 5) |

**Výber zdrojov.** Zdroje sme vyberali tak, aby pokryli obe strany príbehu a dali sa zbierať opakovane
bez ručnej práce:
- *Kiwi.com* je agregátor, jedným dotazom pokrýva viac dopravcov a všetky tri mestá odletu.
- *Ryanair* je hlavný nízkonákladový dopravca na trasách do Milána (BGY); jeho availability API vracia ceny
  priamo od dopravcu, takže sa dá porovnať s agregátorom.
- *Teatro alla Scala* má interný JSON feed s cenami po zónach a tarifách a s dostupnosťou miest, teda
  štruktúrované dáta bez parsovania HTML.
- *ECB* poskytuje oficiálne referenčné kurzy; potrebujeme ich na prepočet cien Ryanairu z Budapešti (HUF).

**Návrhové rozhodnutia zberu.**

| Rozhodnutie | Dôvod | Cena rozhodnutia |
|---|---|---|
| iba priame lety (Kiwi `stopNumber=0~true`, Ryanair `IncludeConnectingFlights=false` a 1 segment) | ide o cestu na konkrétne podujatie; prestupové spoje majú iné trvanie a riziko, ich cena nie je porovnateľná s priamym letom ani medzi zdrojmi | trasy bez priameho letu (Košice, Bratislava – Ryanair) nemajú dáta |
| horizont 60 dní pred odletom | pokrýva bežné okno nákupu krátkych letov; 7. 12. vstúpil do horizontu 8. 10., teda na začiatku zberu; beh Kiwi (60 dní × ≈ 13 s ≈ 13 min) sa zmestí do hodiny | nákupy viac ako 60 dní vopred nevidíme |
| letenky každú hodinu, La Scala každých 15 min | podľa `tools/zmeny_cien.py` pri ~4 behoch za hodinu (6. – 13. 10.) sa najlacnejšia cena dňa medzi dvoma snapshotmi zmenila iba v 8 % (Kiwi) a 4 % (Ryanair) prípadov, pri hodinových v 23 % a 17 %; 15-min zber leteniek by dal 4× viac riadkov s malou novou informáciou a vyššie riziko blokovania. Beh La Scaly má limit 90 s a dostupnosť miest (z nej sa počíta predaj) sa mení rýchlejšie | zmeny ceny, ktoré sa vrátia v rámci hodiny, nevidíme |
| Kiwi cieľ `milan-italy`, Ryanair cieľ `BGY` | Kiwi vyhľadáva podľa mesta; Ryanair dotaz vyžaduje IATA letisko a nakonfigurovali sme BGY, hlavnú základňu Ryanairu v Miláne | Kiwi zahŕňa aj MXP a LIN, Ryanair iba BGY. **Porovnanie predajcov v kapitole 8.4 preto nie je 1 : 1**: rozdiel ceny môže byť spôsobený aj iným letiskom, nielen predajcom |

**Rozsah dát.** Analýzy pracujú s exportom tabuľky `flight_prices` (351 913 riadkov, zber 6. 10. – 11. 11. 2026).
La Scala vychádza z exportu tabuľky `lascala` (134 882 snapshotov, zber 13. 10. – 3. 11. 2026).

**Štruktúra správy.**
- Kapitoly 1–3: zber dát a generátory predaja.
- Kapitoly 4–5: výmena dát s inými tímami a ich zhodnotenie.
- Kapitola 6: data lake.
- Kapitola 7: STAR schéma a ETL. Informačný balíček je v prílohe A.
- Kapitola 8: analytické dotazy s vizualizáciami.
- Kapitola 9: plán vykonania komplexného dotazu.
"""
render_markdown(UVOD)

# ---------------------------------------------------------------- kapitoly
for ch in CHAPTERS:
    md = ch.read_text(encoding="utf-8")
    md = md.replace("je v\n`INFORMACNY_BALICEK.md`", "je v prílohe A").replace("`INFORMACNY_BALICEK.md`", "príloha A")
    render_markdown(md, chapter=ch.name[:2])

# ---------------------------------------------------------------- príloha A: informačný balíček
ib = (ROOT / "INFORMACNY_BALICEK.md").read_text(encoding="utf-8")


def ib_heading(level, text):
    if level == 1:
        return 1, "Príloha A: Informačný balíček"
    return level, re.sub(r"^(\d+(?:\.\d+)*)\.?\s", lambda m: f"A.{m.group(1)} ", text)


render_markdown(ib, heading_map=ib_heading)

# naplniť viditeľný obsah (úrovne 1 a 2) pred toc_anchor, aby sa zobrazil ihneď v každom prehliadači
def _extract_headings(md, heading_map=None):
    out, in_code = [], False
    for line in md.splitlines():
        s = line.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        m = re.match(r"^(#{1,2})\s+(.*)$", s)
        if m:
            lvl, txt = len(m.group(1)), m.group(2)
            if heading_map:
                lvl, txt = heading_map(lvl, txt)
            out.append((lvl, re.sub(r"[*`]", "", txt)))
    return out


toc_items = _extract_headings(UVOD)
for ch in CHAPTERS:
    toc_items.extend(_extract_headings(ch.read_text(encoding="utf-8")))
toc_items.extend(_extract_headings(ib, heading_map=ib_heading))

for lvl, title in toc_items:
    tp = toc_anchor.insert_paragraph_before()
    pf = tp.paragraph_format
    pf.line_spacing = 1.05
    if lvl == 1:
        pf.space_before, pf.space_after = Pt(4), Pt(1)
        tr = tp.add_run(title)
        tr.bold, tr.font.size, tr.font.color.rgb = True, Pt(10.5), ACCENT
    else:
        pf.left_indent = Cm(0.65)
        pf.space_before, pf.space_after = Pt(0), Pt(1)
        tr = tp.add_run(title)
        tr.font.size = Pt(9.5)

doc.save(OUT)
print("uložené:", OUT)
