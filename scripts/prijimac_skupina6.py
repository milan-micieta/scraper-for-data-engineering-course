#!/usr/bin/env python3
"""Zber leteniek (REST) a divadelných predstavení (SSE) pre tím team6."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import requests

try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass


BASE_URL = "https://api-production-14512.up.railway.app"
REST_URL = f"{BASE_URL}/api/v1/events"
SSE_URL = f"{BASE_URL}/api/v1/theatre/stream"

TEAM = "team6"

# Landing zóna data lake-u: prijímač sem iba pridáva (append-only JSONL + kurzory);
# do nemennej raw zóny ich presúva scripts/datalake.py ingest
LANDING_DIR = Path(__file__).resolve().parent.parent / "datalake" / "landing" / "skupina6"

# Vystupne subory - rovnake nazvy ako pri Kafka/RabbitMQ
REST_FILE = LANDING_DIR / f"{TEAM}_flight_sales.jsonl"
SSE_FILE = LANDING_DIR / f"{TEAM}_theatre_sales.jsonl"

# Kurzory - ukladaju sa az po uspesnom zapise
REST_CURSOR_FILE = LANDING_DIR / f"{TEAM}_rest.cursor"
SSE_CURSOR_FILE = LANDING_DIR / f"{TEAM}_sse.cursor"

POLL_SECONDS = 15 * 60
TIMEOUT = (10, 90)

# SSE kurzor sa uklada najviac raz za tento interval (menej zamkov na Windows)
CURSOR_SAVE_SECONDS = 5


# ---------- pomocne ----------

def read_cursor(path: Path) -> int:
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except (FileNotFoundError, ValueError):
        return 0


def write_cursor(path: Path, value: int, retries: int = 5) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(str(value), encoding="utf-8")
    for attempt in range(retries):
        try:
            tmp.replace(path)  # atomicky
            return
        except PermissionError:
            # Windows: subor kratko drzi antivirus / indexer / OneDrive
            if attempt == retries - 1:
                raise
            time.sleep(0.2 * (attempt + 1))


def load_event_ids(path: Path) -> set[str]:
    ids: set[str] = set()
    if not path.exists():
        return ids
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                ev = json.loads(line)
                if isinstance(ev, dict) and ev.get("event_id"):
                    ids.add(str(ev["event_id"]))
            except json.JSONDecodeError:
                pass
    return ids


def append_event(path: Path, event: dict) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


# ---------- REST (letenky) ----------

def collect_rest(session: requests.Session, seen_ids: set[str]) -> None:
    after = read_cursor(REST_CURSOR_FILE)
    while True:
        r = session.get(
            REST_URL,
            params={"after": after, "limit": 5000, "type": "ticket.sold"},
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        page = r.json()

        new_count = 0
        for ev in page.get("events", []):
            eid = str(ev.get("event_id", ""))
            if not eid or eid in seen_ids:
                continue
            append_event(REST_FILE, ev)
            seen_ids.add(eid)
            new_count += 1

        # kurzor az po zapise
        after = int(page["next_after"])
        write_cursor(REST_CURSOR_FILE, after)

        if new_count:
            print(f"REST: +{new_count} eventov (after={after})", flush=True)

        if not page.get("has_more", False):
            return


# ---------- SSE (divadlo) ----------

def collect_sse(session: requests.Session, seen_ids: set[str]) -> None:
    last_id = read_cursor(SSE_CURSOR_FILE)
    saved_id = last_id
    last_save = time.monotonic()

    while True:
        try:
            with session.get(
                SSE_URL,
                headers={"Last-Event-ID": str(last_id)},
                stream=True,
                timeout=TIMEOUT,
            ) as r:
                r.raise_for_status()
                data_lines: list[str] = []

                for line in r.iter_lines(decode_unicode=True):
                    if line is None:
                        continue
                    if line == "":
                        if data_lines:
                            raw = "\n".join(data_lines)
                            try:
                                ev = json.loads(raw)
                            except json.JSONDecodeError:
                                data_lines = []
                                continue

                            eid = str(ev.get("event_id", ""))
                            seq = ev.get("stream_seq")

                            if eid and eid not in seen_ids:
                                append_event(SSE_FILE, ev)
                                seen_ids.add(eid)

                            if seq is not None:
                                last_id = int(seq)
                                if time.monotonic() - last_save >= CURSOR_SAVE_SECONDS:
                                    write_cursor(SSE_CURSOR_FILE, last_id)
                                    saved_id = last_id
                                    last_save = time.monotonic()
                        data_lines = []
                        continue

                    if line.startswith(":"):
                        continue
                    if line.startswith("data:"):
                        data_lines.append(line[5:].lstrip())

        except (requests.RequestException, ValueError, OSError) as exc:
            print(f"SSE vypadok: {exc}; reconnect o 10 s", flush=True)
            time.sleep(10)
        finally:
            # dopis posledny kurzor pri odpojeni
            if last_id != saved_id:
                try:
                    write_cursor(SSE_CURSOR_FILE, last_id)
                    saved_id = last_id
                    last_save = time.monotonic()
                except OSError:
                    pass  # skusi sa znova pri dalsom ulozeni


# ---------- main ----------

def main() -> None:
    LANDING_DIR.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers["Accept"] = "application/json"

    rest_seen = load_event_ids(REST_FILE)
    sse_seen = load_event_ids(SSE_FILE)

    sse_thread = threading.Thread(
        target=collect_sse,
        args=(session, sse_seen),
        name="team6-sse",
        daemon=True,
    )
    sse_thread.start()

    while True:
        try:
            collect_rest(session, rest_seen)
            time.sleep(POLL_SECONDS)
        except (requests.RequestException, KeyError, TypeError, ValueError, OSError) as exc:
            print(f"REST vypadok: {exc}; retry o 30 s", flush=True)
            time.sleep(30)


if __name__ == "__main__":
    main()