#!/usr/bin/env python3
"""Data lake tímu T9: landing -> raw (nemenné, particionované) + katalóg + overenie. Iba stdlib.

Zóny (koreň datalake/):
  landing/     sem zapisujú prijímače a exporty (append-only, meniteľné, kurzory prijímačov)
  raw/         nemenné kópie záznamov rozdelené podľa dňa udalosti, každý part-súbor má manifest
  quarantine/  záznamy, ktoré neprešli parsovaním alebo validáciou, s dôvodom
  _catalog/    katalóg datasetov, log ingestu (lineage), stav inkrementálneho načítania

Použitie:
  py -3.12 scripts/datalake.py ingest [--dataset skupina6/flight_sales ...]   # landing -> raw, potom katalóg
  py -3.12 scripts/datalake.py catalog                                         # prepočíta _catalog/catalog.json + .md
  py -3.12 scripts/datalake.py verify                                          # kontrola sha256 a počtu riadkov

Ingest je inkrementálny (pokračuje od uloženého bajtového offsetu každého landing súboru) a idempotentný
(deduplikácia podľa kľúča datasetu), opakované spustenie nič nepridá.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import stat
import sys
import time
import uuid
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, Iterator

LAKE = Path(__file__).resolve().parent.parent / "datalake"
csv.field_size_limit(1 << 30)


class Invalid(Exception):
    """Záznam neprešiel validáciou; text výnimky = dôvod v karanténe."""


# ---------------------------------------------------------------- pomocné funkcie validácie

def get(d: dict, path: str):
    cur = d
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def require(d: dict, *paths: str) -> None:
    for p in paths:
        v = get(d, p)
        if v is None or v == "":
            raise Invalid(f"missing field {p}")


def parse_ts(value, field: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise Invalid(f"missing timestamp {field}")
    s = value.strip().replace(" +", "+").replace(" -", "-")
    try:
        ts = datetime.fromisoformat(s)
    except ValueError:
        raise Invalid(f"unparseable timestamp {field}={value!r}") from None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def check_uuid(value, field: str = "event_id") -> str:
    try:
        uuid.UUID(str(value))
    except ValueError:
        raise Invalid(f"{field} is not UUID: {value!r}") from None
    return str(value)


def num(value, field: str, minimum: float | None = 0, allow_null: bool = False) -> float | None:
    if value is None and allow_null:
        return None
    try:
        x = float(value)
    except (TypeError, ValueError):
        raise Invalid(f"{field} is not a number: {value!r}") from None
    if minimum is not None and x < minimum:
        raise Invalid(f"{field} < {minimum}: {value!r}")
    return x


def version(d: dict, accepted: set[int]) -> None:
    v = d.get("schema_version")
    if v not in accepted:
        raise Invalid(f"unsupported schema_version {v!r} (accepted {sorted(accepted)})")


CCY = re.compile(r"^[A-Z]{3}$")
IATA = re.compile(r"^[A-Z]{3}$")


# ---------------------------------------------------------------- validátory datasetov
# Každý vráti (kľúč, čas udalosti); pri chybe vyhodí Invalid(dôvod).

def v_team6_flight(d: dict):
    require(d, "event_id", "occurred_at", "payload")
    version(d, {2})
    if d.get("event_type") != "ticket.sold":
        raise Invalid(f"unexpected event_type {d.get('event_type')!r}")
    num(get(d, "payload.total"), "payload.total")
    num(get(d, "payload.pax"), "payload.pax", minimum=1)
    if not CCY.match(str(get(d, "payload.currency") or "")):
        raise Invalid(f"bad currency {get(d, 'payload.currency')!r}")
    return check_uuid(d["event_id"]), parse_ts(d["occurred_at"], "occurred_at")


THEATRE6_TYPES = {"performance.added", "performance.changed", "performance.closed", "theatre_ticket.sold"}


def v_team6_theatre(d: dict):
    require(d, "event_id", "occurred_at", "event_type", "entity_key")
    version(d, {1})
    if d["event_type"] not in THEATRE6_TYPES:
        raise Invalid(f"unknown event_type {d['event_type']!r}")
    if d["event_type"] == "theatre_ticket.sold":
        num(get(d, "payload.total"), "payload.total")
        num(get(d, "payload.tickets"), "payload.tickets", minimum=1)
    return check_uuid(d["event_id"]), parse_ts(d["occurred_at"], "occurred_at")


def v_team1_flight(d: dict):
    require(d, "event_id", "sold_at", "flight_id", "departure_at")
    version(d, {1})
    num(d.get("price"), "price")
    for f in ("origin_airport", "destination_airport"):
        if not IATA.match(str(d.get(f) or "")):
            raise Invalid(f"bad IATA {f}={d.get(f)!r}")
    parse_ts(d["departure_at"], "departure_at")
    return check_uuid(d["event_id"]), parse_ts(d["sold_at"], "sold_at")


def v_team1_theatre(d: dict):
    require(d, "event_id", "sold_at", "performance_id")
    version(d, {1})
    num(d.get("price"), "price", allow_null=True)  # null/0 = bezplatné podujatie (kapitola 5.4)
    return check_uuid(d["event_id"]), parse_ts(d["sold_at"], "sold_at")


def _team2_common(d: dict, prefix: str):
    require(d, "event_id", "bundle_id", "sold_at", "price_eur")
    version(d, {1})
    if not str(d["event_id"]).startswith(prefix):
        raise Invalid(f"event_id {d['event_id']!r} is not {prefix}*")
    num(d["price_eur"], "price_eur")
    if d.get("currency", "EUR") != "EUR":   # návod: ceny v EUR
        raise Invalid(f"unexpected currency {d.get('currency')!r}")
    return str(d["event_id"]), parse_ts(d["sold_at"], "sold_at")


def v_team2_flight(d: dict):
    require(d, "from", "to", "departure_local")
    for f in ("from", "to"):
        if not IATA.match(str(d.get(f) or "")):
            raise Invalid(f"bad IATA {f}={d.get(f)!r}")
    parse_ts(d["departure_local"], "departure_local")   # miestny čas bez zóny
    return _team2_common(d, "flight-")


def v_team2_theatre(d: dict):
    require(d, "perf_id", "starts_at")
    parse_ts(d["starts_at"], "starts_at")
    return _team2_common(d, "theatre-")


def v_lascala(d: dict):
    require(d, "id", "event_id", "title", "scraped_at", "starts_at")
    if not str(d["id"]).isdigit():
        raise Invalid(f"id is not integer: {d['id']!r}")
    parse_ts(d["starts_at"], "starts_at")
    num(d.get("min_price"), "min_price", allow_null=True)
    return str(d["id"]), parse_ts(d["scraped_at"], "scraped_at")


def v_flight_prices(d: dict):
    require(d, "id", "scraped_at", "price", "currency", "source", "departure_time")
    num(d["price"], "price")
    if not CCY.match(d["currency"]):
        raise Invalid(f"bad currency {d['currency']!r}")
    parse_ts(d["departure_time"], "departure_time")
    return str(d["id"]), parse_ts(d["scraped_at"], "scraped_at")


def v_ecb(d: dict):
    require(d, "rate_date", "currency_code", "units_per_eur")
    num(d["units_per_eur"], "units_per_eur", minimum=1e-9)
    ts = parse_ts(d["rate_date"], "rate_date")
    return f"{d['rate_date']}|{d['currency_code']}", ts


# ---------------------------------------------------------------- definícia datasetov (katalóg = zdroj pravdy)

RETENTION_NONE = ("raw sa nemaže (do konca projektu + archív); karanténa 90 dní po vyriešení; "
                  "landing sa smie rotovať až po zastavení prijímača")

DATASETS: dict[str, dict] = {
    "skupina6/flight_sales": {
        "source_team": "skupina 6 (Faber, Dvorský, Mihalo)",
        "channel": "REST pull GET /api/v1/events?type=ticket.sold (15 min), kurzor next_after",
        "receiver": "scripts/prijimac_skupina6.py",
        "owner": "T9 (Mičieta) – prijímač a ingest",
        "description": "Predané letenky skupiny 6 (google_flights, ryanair), obálka v2 + payload",
        "landing": ["landing/skupina6/team6_flight_sales.jsonl",
                    "landing/skupina6_2026-12-05/team6_flight_sales.jsonl"],
        "format": "jsonl", "mode": "append", "time_field": "occurred_at",
        "validate": v_team6_flight, "facets": ["schema_version", "payload.flight_source", "payload.currency"],
        "retention": RETENTION_NONE + ". Zdroj drží celú históriu (REST after=0) – dá sa stiahnuť znova.",
        "downstream": "staging.team6_raw -> staging.team6_flight_sale -> dwh.fact_external_flight_sale",
    },
    "skupina6/theatre_events": {
        "source_team": "skupina 6 (Faber, Dvorský, Mihalo)",
        "channel": "SSE push /api/v1/theatre/stream, Last-Event-ID = stream_seq",
        "receiver": "scripts/prijimac_skupina6.py",
        "owner": "T9 (Mičieta) – prijímač a ingest",
        "description": "Udalosti divadla skupiny 6: performance.added/changed/closed a theatre_ticket.sold (v1)",
        "landing": ["landing/skupina6/team6_theatre_sales.jsonl",
                    "landing/skupina6_2026-12-05/team6_theatre_sales.jsonl"],
        "format": "jsonl", "mode": "append", "time_field": "occurred_at",
        "validate": v_team6_theatre, "facets": ["schema_version", "event_type", "data_origin", "payload.currency"],
        "retention": RETENTION_NONE + ". SSE prehrá históriu od Last-Event-ID 0 – dá sa stiahnuť znova.",
        "downstream": "staging.team6_raw -> staging.team6_theatre_event -> dwh.fact_external_theatre_sale",
    },
    "skupina1/flight_sales": {
        "source_team": "skupina 1",
        "channel": "Kafka topic flights.sales (SASL, consumer group team9, earliest)",
        "receiver": "scripts/prijimac_skupina1.py",
        "owner": "T9 (Mičieta) – prijímač a ingest",
        "description": "Predané letenky skupiny 1, plochý JSON v1 bez meny",
        "landing": ["landing/skupina1/team9_flight_sales.jsonl"],
        "format": "jsonl", "mode": "append", "time_field": "sold_at",
        "validate": v_team1_flight, "facets": ["schema_version", "airline"],
        "retention": RETENTION_NONE + ". Kafka drží ≈ 8 dní – staršie dáta existujú IBA v tomto lake-u.",
        "downstream": "staging.team1_raw -> staging.team1_flight_sale -> dwh.fact_external_flight_sale",
    },
    "skupina1/theatre_sales": {
        "source_team": "skupina 1",
        "channel": "RabbitMQ fronta theatre.sales.team9 (AMQP, ack po zápise)",
        "receiver": "scripts/prijimac_skupina1.py",
        "owner": "T9 (Mičieta) – prijímač a ingest",
        "description": "Predané vstupenky skupiny 1, plochý JSON v1 bez meny a miesta konania",
        "landing": ["landing/skupina1/team9_theatre_sales.jsonl"],
        "format": "jsonl", "mode": "append", "time_field": "sold_at",
        "validate": v_team1_theatre, "facets": ["schema_version"],
        "retention": RETENTION_NONE + ". Potvrdené správy fronta zmaže – dáta existujú IBA v tomto lake-u.",
        "downstream": "staging.team1_raw -> staging.team1_theatre_sale -> dwh.fact_external_theatre_sale",
    },
    "skupina2/flight_sales": {
        "source_team": "skupina 2 (Čajko, Dziak, Kontúr)",
        "channel": "MQTT topic di/SKUPINA2/flights (QoS 1, clean_session=False) + stream di.SKUPINA2.history (30 dní)",
        "receiver": "scripts/prijimac_skupina2.py",
        "owner": "T9 (Mičieta) – prijímač a ingest",
        "description": "Predané letenky skupiny 2 do Mníchova, plochý JSON v1, ceny v EUR, párované cez bundle_id",
        "landing": ["landing/skupina2/skupina2_letenky.jsonl"],
        "format": "jsonl", "mode": "append", "time_field": "sold_at",
        "validate": v_team2_flight, "facets": ["schema_version", "source", "airline"],
        "retention": RETENTION_NONE + ". Stream histórie drží 30 dní – staršie dáta existujú IBA v tomto lake-u.",
        "downstream": "staging.team2_raw -> staging.team2_flight_sale -> dwh.fact_external_flight_sale",
    },
    "skupina2/theatre_sales": {
        "source_team": "skupina 2 (Čajko, Dziak, Kontúr)",
        "channel": "RabbitMQ fronta reader.<skupina> na di.SKUPINA2.theatre + stream di.SKUPINA2.history (30 dní)",
        "receiver": "scripts/prijimac_skupina2.py",
        "owner": "T9 (Mičieta) – prijímač a ingest",
        "description": "Predané vstupenky Bayerische Staatsoper skupiny 2, plochý JSON v1, ceny v EUR",
        "landing": ["landing/skupina2/skupina2_vstupenky.jsonl"],
        "format": "jsonl", "mode": "append", "time_field": "sold_at",
        "validate": v_team2_theatre, "facets": ["schema_version", "type", "category"],
        "retention": RETENTION_NONE + ". Stream histórie drží 30 dní – staršie dáta existujú IBA v tomto lake-u.",
        "downstream": "staging.team2_raw -> staging.team2_theatre_sale -> dwh.fact_external_theatre_sale",
    },
    "lascala/snapshots": {
        "source_team": "T9 (vlastný scraper)",
        "channel": "export produkčnej tabuľky public.lascala do CSV (5. 12. 2026)",
        "receiver": "Spring scheduler LaScalaScraper -> Postgres -> CSV export",
        "owner": "T9 (Michaleková) – scraper; T9 (Mičieta) – ingest",
        "description": "Snapshoty dostupnosti a cien predstavení La Scala, raw_source = pôvodný JSON feedu",
        "landing": ["landing/lascala/lascala.csv"],
        "format": "csv", "mode": "snapshot", "time_field": "scraped_at",
        "validate": v_lascala, "facets": ["category", "currency", "sold_tickets_status"],
        "retention": RETENTION_NONE + ". Minulé snapshoty sa nedajú znova zoscrapovať.",
        "downstream": "staging.lascala -> staging.lascala_zone/_snapshot_ext -> dwh.fact_lascala_snapshot",
    },
    "flights/flight_prices": {
        "source_team": "T9 (vlastný scraper)",
        "channel": "dump produkčnej tabuľky public.flight_prices (INSERT ... VALUES, 30. 11. 2026)",
        "receiver": "Spring scheduler Kiwi/Ryanair -> Postgres -> SQL dump",
        "owner": "T9 (Mikolaj) – scraper; T9 (Mičieta) – ingest",
        "description": "Snapshoty cien leteniek Kiwi.com a Ryanair (1 riadok = 1 let v 1 zbere)",
        "landing": ["landing/flights/flight_prices.sql"],
        "format": "sql_values", "mode": "snapshot", "time_field": "scraped_at",
        "columns": ["id", "currency", "departure_time", "destination", "origin", "price", "scraped_at", "source",
                    "simulated_sold_tickets", "simulation_capacity", "simulation_method", "simulation_seed"],
        "validate": v_flight_prices, "facets": ["source", "currency"],
        "retention": RETENTION_NONE + ". Minulé ceny sa nedajú znova zoscrapovať.",
        "downstream": "archív + replay; staging.flight_prices sa zatiaľ plní z kópie DB (tut.flight_prices)",
    },
    "ecb/rates": {
        "source_team": "ECB (externý referenčný zdroj)",
        "channel": "eurofxref-hist.zip (stiahnuté 4. 12. 2026), výrez HUF prepísaný do dwh/flights/00_ecb_rates.sql",
        "receiver": "ručné stiahnutie",
        "owner": "T9 (Mičieta)",
        "description": "Denné referenčné kurzy ECB, 1 EUR = x HUF",
        "landing": ["../dwh/flights/00_ecb_rates.sql"],
        "format": "sql_values", "mode": "snapshot", "time_field": "rate_date", "partition": "month",
        "columns": ["rate_date", "currency_code", "units_per_eur"],
        "validate": v_ecb, "facets": ["currency_code"],
        "retention": "raw sa nemaže; zdroj ECB publikuje celú históriu – dá sa stiahnuť znova",
        "downstream": "staging.ecb_rate -> prepočet price_eur vo všetkých martoch",
    },
}


# ---------------------------------------------------------------- čítanie landing súborov

class Rec:
    __slots__ = ("line", "raw", "end", "data", "error")

    def __init__(self, line: int, raw: bytes, end: int, data=None, error: str | None = None):
        self.line, self.raw, self.end, self.data, self.error = line, raw, end, data, error


def read_jsonl(f, offset: int, line_no: int, mode: str, ctx: dict) -> Iterator[Rec]:
    f.seek(offset)
    for raw in f:
        line_no += 1
        end = offset + len(raw)
        if not raw.endswith(b"\n"):
            if mode == "append":   # prijímač práve zapisuje – neúplný riadok počká na ďalší beh
                ctx["pending_bytes"] = len(raw)
                return
            yield Rec(line_no, raw, end, error="truncated record (no terminating newline)")
            return
        offset = end
        body = raw.rstrip(b"\r\n")
        if not body.strip():
            yield Rec(line_no, raw, end, error="empty line")
            continue
        try:
            obj = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            yield Rec(line_no, raw, end, error=f"invalid JSON: {exc}")
            continue
        if not isinstance(obj, dict):
            yield Rec(line_no, raw, end, error="JSON is not an object")
            continue
        yield Rec(line_no, raw, end, obj)


def read_csv(f, offset: int, line_no: int, mode: str, ctx: dict) -> Iterator[Rec]:
    """CSV s viacriadkovými záznamami: fyzické riadky sa spájajú, kým je počet úvodzoviek párny."""
    if offset == 0:
        header = f.readline()
        line_no, offset = 1, len(header)
        ctx["header"] = header
    else:
        f.seek(0)
        ctx["header"] = f.readline()
        f.seek(offset)
    columns = next(csv.reader([ctx["header"].decode("utf-8").rstrip("\r\n")]))
    buf, quotes, start_line = [], 0, line_no + 1
    for phys in f:
        line_no += 1
        buf.append(phys)
        quotes += phys.count(b'"')
        if quotes % 2 or not phys.endswith(b"\n"):
            continue
        raw = b"".join(buf)
        offset += len(raw)
        buf, quotes = [], 0
        try:
            row = next(csv.reader(io.StringIO(raw.decode("utf-8"), newline="")))
        except (UnicodeDecodeError, csv.Error, StopIteration) as exc:
            yield Rec(start_line, raw, offset, error=f"invalid CSV: {exc}")
        else:
            if len(row) != len(columns):
                yield Rec(start_line, raw, offset, error=f"expected {len(columns)} columns, got {len(row)}")
            else:
                yield Rec(start_line, raw, offset, {c: (None if v == "NULL" else v) for c, v in zip(columns, row)})
        start_line = line_no + 1
    if buf:
        raw = b"".join(buf)
        if mode == "append":
            ctx["pending_bytes"] = len(raw)
            return
        yield Rec(start_line, raw, offset + len(raw), error="truncated record (unterminated quote / no newline)")


def sql_tuple(text: str) -> list[str | None]:
    """Rozdelí obsah SQL n-tice ('a', 1.0, null) na hodnoty; reťazce bez úvodzoviek, null -> None."""
    out, i, n = [], 0, len(text)
    while i < n:
        while i < n and text[i] in " \t":
            i += 1
        if i < n and text[i] == "'":
            i += 1
            buf = []
            while True:
                j = text.index("'", i)
                buf.append(text[i:j])
                if j + 1 < n and text[j + 1] == "'":
                    buf.append("'")
                    i = j + 2
                    continue
                i = j + 1
                break
            out.append("".join(buf))
        else:
            j = text.find(",", i)
            j = n if j < 0 else j
            tok = text[i:j].strip()
            out.append(None if tok.lower() == "null" else tok)
            i = j
        while i < n and text[i] in " \t":
            i += 1
        if i < n:
            if text[i] != ",":
                raise ValueError(f"unexpected {text[i]!r} at {i}")
            i += 1
    return out


TUPLE = re.compile(r"^\s*(?:values\s*)?\((.*)\)\s*[,;]?\s*$", re.IGNORECASE | re.DOTALL)


def read_sql_values(f, offset: int, line_no: int, mode: str, ctx: dict) -> Iterator[Rec]:
    """Riadky dumpu 'INSERT ... VALUES (..),' -> 1 n-tica = 1 záznam; ostatné riadky (DDL, komentáre) sa preskočia."""
    columns = ctx["columns"]
    f.seek(offset)
    for raw in f:
        line_no += 1
        offset += len(raw)
        text = raw.decode("utf-8").rstrip("\r\n")
        if text.lstrip().startswith("--"):
            continue
        m = TUPLE.match(text)
        if not m:
            ctx["skipped_lines"] = ctx.get("skipped_lines", 0) + 1
            continue
        try:
            vals = sql_tuple(m.group(1))
        except ValueError as exc:
            yield Rec(line_no, raw, offset, error=f"invalid SQL tuple: {exc}")
            continue
        if len(vals) != len(columns):
            yield Rec(line_no, raw, offset, error=f"expected {len(columns)} values, got {len(vals)}")
            continue
        obj = dict(zip(columns, vals))
        # raw = JSON objekt s hodnotami ako text literálu (bez pretypovania); pôvodný riadok je v manifeste/lineage
        yield Rec(line_no, (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"), offset, obj)


READERS: dict[str, Callable] = {"jsonl": read_jsonl, "csv": read_csv, "sql_values": read_sql_values}
EXT = {"jsonl": "jsonl", "csv": "csv", "sql_values": "jsonl"}


# ---------------------------------------------------------------- profil schémy (zlučiteľný medzi part-súbormi)

def json_type(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, int):
        return "integer"
    if isinstance(v, float):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "array"
    return "object"


def flatten(d: dict, prefix: str = "") -> Iterator[tuple[str, object]]:
    for k, v in d.items():
        key = prefix + k
        if isinstance(v, dict) and v:
            yield from flatten(v, key + ".")
        else:
            yield key, v


def profile_add(prof: dict, d: dict) -> None:
    for k, v in flatten(d):
        p = prof.setdefault(k, {"present": 0, "nulls": 0, "types": {}, "example": None})
        p["present"] += 1
        t = json_type(v)
        p["types"][t] = p["types"].get(t, 0) + 1
        if v is None:
            p["nulls"] += 1
        elif p["example"] is None:
            s = json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v
            p["example"] = s if len(s) <= 60 else s[:57] + "..."


def profile_merge(into: dict, other: dict) -> None:
    for k, p in other.items():
        q = into.setdefault(k, {"present": 0, "nulls": 0, "types": {}, "example": None})
        q["present"] += p["present"]
        q["nulls"] += p["nulls"]
        for t, c in p["types"].items():
            q["types"][t] = q["types"].get(t, 0) + c
        if q["example"] is None:
            q["example"] = p["example"]


# ---------------------------------------------------------------- stav (offsety, kľúče)

def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ds_slug(name: str) -> str:
    return name.replace("/", "__")


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_json_atomic(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def head_sha(path: Path, n: int = 4096) -> str:
    with path.open("rb") as f:
        return hashlib.sha256(f.read(n)).hexdigest()


def load_keys(path: Path) -> dict[str, str]:
    keys: dict[str, str] = {}
    if path.exists():
        with path.open(encoding="utf-8") as f:
            for line in f:
                k, _, h = line.rstrip("\n").partition("\t")
                keys[k] = h
    return keys


def make_readonly(path: Path) -> None:
    os.chmod(path, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)


def ranges_add(ranges: list, n: int) -> None:
    if ranges and ranges[-1][1] == n - 1:
        ranges[-1][1] = n
    else:
        ranges.append([n, n])


# ---------------------------------------------------------------- ingest

class PartWriter:
    def __init__(self, path: Path, header: bytes | None):
        n = 1
        while path.exists():   # dva behy v tej istej sekunde: nikdy neprepisovať existujúci part
            path = path.with_name(f"{path.stem.split('~')[0]}~{n}{path.suffix}")
            n += 1
        self.path, self.tmp = path, path.with_name(path.name + ".tmp")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.f = self.tmp.open("wb")
        self.sha, self.bytes, self.rows = hashlib.sha256(), 0, 0
        self.min_ts = self.max_ts = None
        self.profile: dict = {}
        self.facets: dict[str, Counter] = {}
        self.lineage: dict[str, list] = {}
        if header:
            self._write(header)

    def _write(self, b: bytes) -> None:
        self.f.write(b)
        self.sha.update(b)
        self.bytes += len(b)

    def add(self, rec: Rec, ts: datetime, landing: str, facets: list[str]) -> None:
        self._write(rec.raw if rec.raw.endswith(b"\n") else rec.raw + b"\n")
        self.rows += 1
        self.min_ts = ts if self.min_ts is None or ts < self.min_ts else self.min_ts
        self.max_ts = ts if self.max_ts is None or ts > self.max_ts else self.max_ts
        profile_add(self.profile, rec.data)
        for fa in facets:
            self.facets.setdefault(fa, Counter())[str(get(rec.data, fa))] += 1
        ranges_add(self.lineage.setdefault(landing, []), rec.line)

    def commit(self, lake: Path, run_id: str, dataset: str, partition: str) -> dict:
        self.f.close()
        self.tmp.replace(self.path)
        make_readonly(self.path)
        manifest = {
            "dataset": dataset, "partition": partition, "run_id": run_id,
            "file": self.path.relative_to(lake).as_posix(), "rows": self.rows, "bytes": self.bytes,
            "sha256": self.sha.hexdigest(), "min_event_time": iso(self.min_ts), "max_event_time": iso(self.max_ts),
            "lineage": [{"landing_file": k, "landing_lines": v} for k, v in self.lineage.items()],
            "facets": {k: dict(v.most_common()) for k, v in self.facets.items()},
            "profile": self.profile,
        }
        mpath = self.path.with_name(self.path.name.rsplit(".", 1)[0] + ".manifest.json")
        mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        make_readonly(mpath)
        return manifest


def partition_of(ts: datetime, granularity: str) -> str:
    d = ts.astimezone(timezone.utc).date()
    return f"month={d:%Y-%m}" if granularity == "month" else f"dt={d.isoformat()}"


def ingest_dataset(lake: Path, name: str, cfg: dict, run_id: str, log: list) -> dict:
    src, _, ds = name.partition("/")
    state_dir = lake / "_catalog" / "state"
    offsets_path = state_dir / "offsets.json"
    offsets = load_json(offsets_path, {})
    keys_path = state_dir / f"{ds_slug(name)}.keys"
    keys = load_keys(keys_path)
    new_keys: list[str] = []
    writers: dict[str, PartWriter] = {}
    quarantine: list[dict] = []
    ext = EXT[cfg["format"]]
    summary = Counter({k: 0 for k in ("records", "new", "duplicates", "invalid")})

    for landing in cfg["landing"]:
        t0 = time.monotonic()
        path = (lake / landing).resolve()
        skey = f"{name}|{landing}"
        st = offsets.get(skey, {"offset": 0, "line": 0})
        entry = {"run_id": run_id, "dataset": name, "landing_file": landing, "from_offset": st["offset"]}
        if not path.exists():
            entry.update(status="missing landing file")
            log.append(entry)
            print(f"  {name}: {landing} chýba, preskakujem")
            continue
        size = path.stat().st_size
        if size < st["offset"] or (st.get("head_sha256") and head_sha(path, st["head_len"]) != st["head_sha256"]):
            entry.update(status="landing file rewritten or truncated - skipped (reset state to re-ingest)")
            log.append(entry)
            print(f"  {name}: {landing} sa zmenil spätne (veľkosť/hlavička) – preskakujem", file=sys.stderr)
            continue
        c = Counter({k: 0 for k in ("records", "new", "duplicates", "invalid")})
        ctx: dict = {"columns": cfg.get("columns")}
        last_end = st["offset"]
        last_line = st["line"]
        with path.open("rb") as f:
            for rec in READERS[cfg["format"]](f, st["offset"], st["line"], cfg["mode"], ctx):
                c["records"] += 1
                last_end, last_line = rec.end, max(last_line, rec.line)
                reason, key, ts = rec.error, None, None
                if reason is None:
                    try:
                        key, ts = cfg["validate"](rec.data)
                    except Invalid as exc:
                        reason = str(exc)
                if reason is None:
                    h = hashlib.sha256(rec.raw.rstrip(b"\r\n")).hexdigest()[:16]
                    seen = keys.get(key)
                    if seen is not None:
                        if seen == h:
                            c["duplicates"] += 1
                            continue
                        reason = f"conflicting duplicate key {key} (different content)"
                if reason is not None:
                    c["invalid"] += 1
                    quarantine.append({"reason": reason, "landing_file": landing, "landing_line": rec.line,
                                       "raw": rec.raw.decode("utf-8", "replace")})
                    continue
                keys[key] = h
                new_keys.append(f"{key}\t{h}")
                part = partition_of(ts, cfg.get("partition", "day"))
                w = writers.get(part)
                if w is None:
                    p = lake / "raw" / src / ds / part / f"part-{run_id}.{ext}"
                    w = writers[part] = PartWriter(p, ctx.get("header") if cfg["format"] == "csv" else None)
                w.add(rec, ts, landing, cfg.get("facets", []))
                c["new"] += 1
        if cfg["format"] == "sql_values":
            # celý súbor je jeden „záznam“ exportu; riadky mimo n-tíc (DDL) sa počítajú zvlášť
            c["non_data_lines"] = ctx.get("skipped_lines", 0)
        head_len = st.get("head_len") or min(4096, size)   # odtlačok začiatku súboru – odhalí prepísanie/rotáciu
        offsets[skey] = {"offset": last_end, "line": last_line, "size_seen": size, "head_len": head_len,
                         "head_sha256": st.get("head_sha256") or head_sha(path, head_len), "last_run": run_id}
        entry.update(status="ok", to_offset=last_end, landing_size=size, pending_tail_bytes=ctx.get("pending_bytes", 0),
                     seconds=round(time.monotonic() - t0, 2), **c)
        log.append(entry)
        summary.update(c)
        print(f"  {name}: {landing}: záznamov {c['records']}, nových {c['new']}, duplicít {c['duplicates']}, "
              f"v karanténe {c['invalid']}")

    manifests = [w.commit(lake, run_id, name, part) for part, w in sorted(writers.items())]
    # poradie zápisu: part-súbory -> kľúče -> offsety; pád skôr = najhoršie znova načítaný úsek (duplicity sa odfiltrujú)
    if new_keys:
        keys_path.parent.mkdir(parents=True, exist_ok=True)
        with keys_path.open("a", encoding="utf-8") as f:
            f.write("\n".join(new_keys) + "\n")
    if quarantine:
        qp = lake / "quarantine" / src / ds / f"run-{run_id}.jsonl"
        qp.parent.mkdir(parents=True, exist_ok=True)
        with qp.open("w", encoding="utf-8") as f:
            for q in quarantine:
                f.write(json.dumps(q, ensure_ascii=False) + "\n")
    write_json_atomic(offsets_path, offsets)
    for e in log:
        if e["dataset"] == name and e.get("status") == "ok":
            e["partitions_written"] = [m["partition"] for m in manifests if
                                       any(l["landing_file"] == e["landing_file"] for l in m["lineage"])]
    summary["parts"] = len(manifests)
    return dict(summary)


def cmd_ingest(lake: Path, datasets: dict, names: list[str] | None) -> dict:
    run_id = utcnow().strftime("%Y%m%dT%H%M%SZ")
    for leftover in (lake / "raw").rglob("*.tmp") if (lake / "raw").exists() else []:
        print(f"Odstraňujem nedokončený súbor z prerušeného behu: {leftover}")
        leftover.unlink()
    t0 = time.monotonic()
    totals = {}
    for name in names or list(datasets):
        log: list = []
        print(f"[{run_id}] ingest {name}")
        totals[name] = ingest_dataset(lake, name, datasets[name], run_id, log)
        lp = lake / "_catalog" / "ingest_log.jsonl"
        lp.parent.mkdir(parents=True, exist_ok=True)
        with lp.open("a", encoding="utf-8") as f:
            for e in log:
                f.write(json.dumps({"ts": iso(utcnow()), **e}, ensure_ascii=False) + "\n")
    print(f"Ingest {run_id} hotový za {time.monotonic() - t0:.1f} s")
    return {"run_id": run_id, "datasets": totals}


# ---------------------------------------------------------------- katalóg

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_catalog(lake: Path, datasets: dict) -> dict:
    log = [json.loads(l) for l in (lake / "_catalog" / "ingest_log.jsonl").read_text(encoding="utf-8").splitlines()
           if l.strip()] if (lake / "_catalog" / "ingest_log.jsonl").exists() else []
    offsets = load_json(lake / "_catalog" / "state" / "offsets.json", {})
    out = {"generated_at": iso(utcnow()), "lake_root": "datalake/",
           "zones": {
               "landing": "zápis prijímačov a exportov; append-only, meniteľné (kurzory), nevaliduje sa",
               "raw": "nemenné part-súbory (read-only), particionované podľa UTC dňa udalosti, sha256 v manifeste",
               "quarantine": "záznamy, ktoré neprešli parsovaním/validáciou, s dôvodom a pozíciou v landing súbore",
               "_catalog": "catalog.json/md, ingest_log.jsonl (lineage), state/ (offsety, kľúče)",
               "staging (Postgres)": "typované, deduplikované; dá sa kedykoľvek zahodiť a znova načítať z raw",
               "dwh (Postgres)": "STAR schémy – curated/serving zóna"},
           "datasets": {}}
    for name, cfg in datasets.items():
        src, _, ds = name.partition("/")
        base = lake / "raw" / src / ds
        parts, prof, facets = [], {}, {}
        for mp in sorted(base.glob("*/part-*.manifest.json")) if base.exists() else []:
            m = json.loads(mp.read_text(encoding="utf-8"))
            profile_merge(prof, m["profile"])
            for fa, cnt in m.get("facets", {}).items():
                fc = facets.setdefault(fa, Counter())
                fc.update(cnt)
            parts.append({k: m[k] for k in ("partition", "file", "rows", "bytes", "sha256", "run_id",
                                            "min_event_time", "max_event_time")})
        qdir = lake / "quarantine" / src / ds
        qreasons = Counter()
        for qf in sorted(qdir.glob("*.jsonl")) if qdir.exists() else []:
            for l in qf.read_text(encoding="utf-8").splitlines():
                r = json.loads(l)["reason"]
                if r.startswith("conflicting duplicate"):
                    r = "conflicting duplicate key (different content)"
                qreasons[re.split(r": |=", r, maxsplit=1)[0]] += 1   # dôvod bez konkrétnej hodnoty
        dlog = [e for e in log if e["dataset"] == name and e.get("status") == "ok"]
        rows = sum(p["rows"] for p in parts)
        landing = []
        for lf in cfg["landing"]:
            p = (lake / lf).resolve()
            o = offsets.get(f"{name}|{lf}", {})
            landing.append({"file": lf, "bytes": p.stat().st_size if p.exists() else None,
                            "ingested_offset": o.get("offset"), "ingested_lines": o.get("line")})
        out["datasets"][name] = {
            **{k: cfg[k] for k in ("source_team", "channel", "receiver", "owner", "description", "format",
                                   "mode", "time_field", "retention", "downstream")},
            "raw_format": EXT[cfg["format"]] + (" (CSV záznamy bajtovo zhodné s exportom, hlavička v každom part-súbore)"
                                                if cfg["format"] == "csv" else
                                                " (riadky bajtovo zhodné s landing)" if cfg["format"] == "jsonl" else
                                                " (n-tica SQL -> JSON objekt, hodnoty ako text literálu)"),
            "partitioning": "month=YYYY-MM" if cfg.get("partition") == "month" else "dt=YYYY-MM-DD (UTC, " + cfg["time_field"] + ")",
            "dedup_key": {"lascala/snapshots": "id", "flights/flight_prices": "id",
                          "ecb/rates": "rate_date|currency_code"}.get(name, "event_id"),
            "landing": landing,
            "rows": rows, "partitions": len({p["partition"] for p in parts}), "files": len(parts),
            "bytes": sum(p["bytes"] for p in parts),
            "min_event_time": min((p["min_event_time"] for p in parts), default=None),
            "max_event_time": max((p["max_event_time"] for p in parts), default=None),
            "ingest_runs": sorted({e["run_id"] for e in dlog}),
            "last_ingest": max((e["ts"] for e in dlog), default=None),
            "totals_from_log": {k: sum(e.get(k, 0) for e in dlog) for k in ("records", "new", "duplicates", "invalid")},
            "quarantine": dict(qreasons.most_common()),
            "facets": {k: dict(v.most_common(12)) for k, v in facets.items()},
            "schema": {k: {"types": v["types"], "present": v["present"], "nulls": v["nulls"],
                           "example": v["example"]} for k, v in prof.items()},
            "parts": parts,
        }
    return out


def fmt_int(n) -> str:
    return f"{n:,}".replace(",", " ") if isinstance(n, int) else str(n)


def catalog_md(cat: dict) -> str:
    L = ["# Katalóg data lake-u T9", "",
         f"Generované `scripts/datalake.py catalog` {cat['generated_at']}. Strojová verzia: `catalog.json` "
         "(obsahuje aj sha256 každého part-súboru).", "",
         "| Dataset | Zdroj | Riadkov | Partícií | Súborov | MB | Udalosti od – do (UTC) | Karanténa | Duplicity pri ingeste |",
         "|---|---|---:|---:|---:|---:|---|---:|---:|"]
    for name, d in cat["datasets"].items():
        L.append(f"| `{name}` | {d['source_team']} | {fmt_int(d['rows'])} | {d['partitions']} | {d['files']} | "
                 f"{d['bytes'] / 1e6:.1f} | {(d['min_event_time'] or '')[:10]} – {(d['max_event_time'] or '')[:10]} | "
                 f"{fmt_int(sum(d['quarantine'].values()))} | {fmt_int(d['totals_from_log']['duplicates'])} |")
    for name, d in cat["datasets"].items():
        L += ["", f"## `{name}`", "", d["description"], "",
              f"- **Kanál:** {d['channel']}", f"- **Prijímač / pôvod:** `{d['receiver']}`",
              f"- **Vlastník:** {d['owner']}", f"- **Formát raw:** {d['raw_format']}",
              f"- **Particionovanie:** `{d['partitioning']}`, kľúč deduplikácie `{d['dedup_key']}`",
              f"- **Landing:** " + ", ".join(f"`{l['file']}` ({fmt_int(l['ingested_lines'])} riadkov spracovaných)"
                                             for l in d["landing"]),
              f"- **Retencia:** {d['retention']}", f"- **Downstream:** {d['downstream']}",
              f"- **Ingest behy:** {', '.join(d['ingest_runs'])}; posledný {d['last_ingest']}"]
        if d["quarantine"]:
            L.append("- **Karanténa:** " + "; ".join(f"{r} ({fmt_int(c)})" for r, c in d["quarantine"].items()))
        if d["facets"]:
            L.append("- **Rozdelenie hodnôt:** " + "; ".join(
                f"`{k}`: " + ", ".join(f"{v} {fmt_int(c)}" for v, c in cnt.items()) for k, cnt in d["facets"].items()))
        L += ["", "| Pole | Typy (počet) | Prítomné | NULL | Príklad |", "|---|---|---:|---:|---|"]
        for f, s in d["schema"].items():
            ex = (s["example"] or "").replace("|", "\\|").replace("\n", " ")
            types = ", ".join(f"{t} {fmt_int(c)}" for t, c in s["types"].items())
            L.append(f"| `{f}` | {types} | {fmt_int(s['present'])} | {fmt_int(s['nulls'])} | {ex[:50]} |")
    return "\n".join(L) + "\n"


def cmd_catalog(lake: Path, datasets: dict) -> dict:
    cat = build_catalog(lake, datasets)
    write_json_atomic(lake / "_catalog" / "catalog.json", cat)
    (lake / "_catalog" / "catalog.md").write_text(catalog_md(cat), encoding="utf-8")
    print(f"Katalóg: {lake / '_catalog' / 'catalog.json'} ({len(cat['datasets'])} datasetov)")
    return cat


# ---------------------------------------------------------------- overenie nemennosti

def cmd_verify(lake: Path) -> int:
    cat = load_json(lake / "_catalog" / "catalog.json", None)
    if cat is None:
        print("Chýba _catalog/catalog.json – spusti najprv catalog", file=sys.stderr)
        return 2
    t0, problems, checked, nbytes = time.monotonic(), [], 0, 0
    known = set()
    for name, d in cat["datasets"].items():
        for p in d["parts"]:
            path = lake / p["file"]
            known.add(path.resolve())
            if not path.exists():
                problems.append(f"{name}: chýba {p['file']}")
                continue
            checked += 1
            nbytes += path.stat().st_size
            if sha256_file(path) != p["sha256"]:
                problems.append(f"{name}: sha256 nesedí {p['file']}")
            if os.access(path, os.W_OK):
                problems.append(f"{name}: súbor nie je read-only {p['file']}")
    raw = lake / "raw"
    for f in raw.rglob("part-*") if raw.exists() else []:
        if not f.name.endswith(".manifest.json") and f.resolve() not in known:
            problems.append(f"súbor mimo katalógu: {f.relative_to(lake).as_posix()}")
    print(f"Overených {checked} part-súborov ({nbytes / 1e6:.1f} MB) za {time.monotonic() - t0:.1f} s; "
          f"problémov: {len(problems)}")
    for p in problems:
        print("  " + p)
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lake", type=Path, default=LAKE, help="koreň data lake-u (predvolene datalake/)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("ingest", help="landing -> raw (inkrementálne), potom katalóg")
    pi.add_argument("--dataset", action="append", choices=list(DATASETS), help="iba vybrané datasety")
    sub.add_parser("catalog", help="prepočíta _catalog/catalog.json a catalog.md")
    sub.add_parser("verify", help="overí sha256, read-only a úplnosť part-súborov voči katalógu")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    lake = a.lake.resolve()
    if a.cmd == "ingest":
        cmd_ingest(lake, DATASETS, a.dataset)
        cmd_catalog(lake, DATASETS)
        return 0
    if a.cmd == "catalog":
        cmd_catalog(lake, DATASETS)
        return 0
    return cmd_verify(lake)


if __name__ == "__main__":
    raise SystemExit(main())
