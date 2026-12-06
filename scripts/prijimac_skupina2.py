#!/usr/bin/env python3
"""Dlhodobý prijímač predaných leteniek a vstupeniek zo SKUPINA2.

Podľa návodu skupiny 2 (Pripojenie_k_datam_skupina_Cajko_Dziak_Kontur.pdf):
  1. pri štarte dočíta zmeškané predaje zo streamu di.SKUPINA2.history (drží 30 dní),
  2. potom počúva naživo: letenky MQTT di/SKUPINA2/flights, vstupenky fronta reader.<skupina>.
Každé event_id sa uloží iba raz (história aj živé správy sa prekrývajú).

  python prijimac_skupina2.py               # história od začiatku + živé správy
  python prijimac_skupina2.py 2026-11-06    # história od dňa (UTC) + živé správy
"""

from __future__ import annotations

import datetime
import getpass
import json
import os
import re
import ssl
import sys
import threading
import time
from pathlib import Path

import pika
import pika.exceptions
import paho.mqtt.client as mqtt


HOST = "cow.rmq2.cloudamqp.com"
VHOST = "pmybbpdr"
MQTT_TOPIC = "di/SKUPINA2/flights"
THEATRE_EXCHANGE = "di.SKUPINA2.theatre"
HISTORY_STREAM = "di.SKUPINA2.history"
RECONNECT_SECONDS = 10

GROUP = (
    os.getenv("SKUPINA2_GROUP")
    or input("Názov vašej skupiny (napr. skupina3): ")
).strip().lower()
if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,29}", GROUP):
    sys.exit("Názov skupiny musí mať 2–30 znakov: malé písmená, čísla alebo pomlčka.")

PASSWORD = (
    os.getenv("SKUPINA2_PASSWORD")
    or getpass.getpass("CloudAMQP heslo: ")
).strip()
if not PASSWORD:
    sys.exit("Heslo nesmie byť prázdne.")

QUEUE = f"reader.{GROUP}"
MQTT_CLIENT_ID = f"{GROUP}-consumer"
# Landing zóna data lake-u: prijímač sem iba pridáva (append-only JSONL + kurzory);
# do nemennej raw zóny ich presúva scripts/datalake.py ingest
LANDING_DIR = Path(__file__).resolve().parent.parent / "datalake" / "landing" / "skupina2"
FLIGHTS_FILE = LANDING_DIR / "skupina2_letenky.jsonl"
THEATRE_FILE = LANDING_DIR / "skupina2_vstupenky.jsonl"


def known_event_ids(path: Path) -> set[str]:
    ids: set[str] = set()
    if path.exists():
        with path.open(encoding="utf-8") as f:
            for line in f:
                try:
                    event_id = json.loads(line).get("event_id")
                except json.JSONDecodeError:
                    continue
                if event_id:
                    ids.add(str(event_id))
    return ids


SEEN: dict[Path, set[str]] = {FLIGHTS_FILE: set(), THEATRE_FILE: set()}
SEEN_LOCK = threading.Lock()  # MQTT callback beží vo vlastnom vlákne


def save(path: Path, payload: bytes) -> bool:
    """Pripíše správu do landing JSONL; duplicitné event_id preskočí."""
    message = json.loads(payload.decode("utf-8"))
    event_id = str(message.get("event_id") or "")
    with SEEN_LOCK:
        if event_id and event_id in SEEN[path]:
            return False
        with path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(message, ensure_ascii=False) + "\n")
        if event_id:
            SEEN[path].add(event_id)
    print(path.name, message.get("bundle_id") or event_id, flush=True)
    return True


def connect_amqp() -> pika.BlockingConnection:
    tls = ssl.create_default_context()
    return pika.BlockingConnection(
        pika.ConnectionParameters(
            host=HOST,
            port=5671,
            virtual_host=VHOST,
            credentials=pika.PlainCredentials(VHOST, PASSWORD),
            ssl_options=pika.SSLOptions(tls, server_hostname=HOST),
            heartbeat=60,
        )
    )


def history_target(routing_key: str) -> Path:
    return FLIGHTS_FILE if routing_key.endswith("flights") else THEATRE_FILE


def catch_up_history(offset) -> int:
    """Dočíta predaje zo streamu histórie (čítanie nič nemaže); vráti počet nových správ."""
    connection = connect_amqp()
    added = 0
    try:
        channel = connection.channel()
        channel.basic_qos(prefetch_count=200)  # stream vyžaduje prefetch a potvrdzovanie
        for method, properties, body in channel.consume(
            HISTORY_STREAM, inactivity_timeout=5, arguments={"x-stream-offset": offset}
        ):
            if method is None:  # 5 s nič nové = dočítané
                break
            try:
                added += save(history_target(method.routing_key), body)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                print(f"História: správa sa neuložila: {exc}", file=sys.stderr, flush=True)
            channel.basic_ack(method.delivery_tag)
        channel.cancel()
    finally:
        if connection.is_open:
            connection.close()
    return added


def consume_theatre() -> None:
    connection = connect_amqp()
    channel = connection.channel()
    channel.queue_declare(queue=QUEUE, durable=True)
    channel.queue_bind(
        queue=QUEUE,
        exchange=THEATRE_EXCHANGE,
        routing_key="theatre.sales",
    )
    channel.basic_qos(prefetch_count=50)

    def on_message(channel, method, properties, body):
        try:
            save(THEATRE_FILE, body)
        except (UnicodeDecodeError, json.JSONDecodeError, OSError) as exc:
            print(f"RabbitMQ správa sa neuložila: {exc}", file=sys.stderr, flush=True)
            channel.basic_nack(method.delivery_tag, requeue=True)
            return
        channel.basic_ack(method.delivery_tag)

    channel.basic_consume(queue=QUEUE, on_message_callback=on_message)
    print(f"RabbitMQ počúva queue {QUEUE}", flush=True)
    try:
        channel.start_consuming()
    finally:
        if connection.is_open:
            connection.close()


def consume_mqtt() -> mqtt.Client:
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=MQTT_CLIENT_ID,
        clean_session=False,
    )
    client.username_pw_set(f"{VHOST}:{VHOST}", PASSWORD)
    client.tls_set_context(ssl.create_default_context())

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"MQTT pripojenie odmietnuté: {reason_code}", file=sys.stderr, flush=True)
            return
        client.subscribe(MQTT_TOPIC, qos=1)
        print(f"MQTT počúva topic {MQTT_TOPIC}", flush=True)

    def on_message(client, userdata, message):
        try:
            save(FLIGHTS_FILE, message.payload)
        except (UnicodeDecodeError, json.JSONDecodeError, OSError) as exc:
            print(f"MQTT správa sa neuložila: {exc}", file=sys.stderr, flush=True)

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(HOST, 8883, keepalive=60)
    client.loop_start()
    return client


def history_offset(args: list[str]):
    if not args:
        return "first"
    return datetime.datetime.fromisoformat(args[0]).replace(tzinfo=datetime.timezone.utc)


def main() -> None:
    offset = history_offset(sys.argv[1:])
    LANDING_DIR.mkdir(parents=True, exist_ok=True)
    for path in SEEN:
        SEEN[path] = known_event_ids(path)
    mqtt_client = None
    try:
        # história beží pred živým odberom: naraz max. jedno AMQP spojenie (prosba v návode)
        try:
            print(f"Dočítavam históriu {HISTORY_STREAM} od {offset} …", flush=True)
            print(f"Doplnených {catch_up_history(offset)} správ z histórie.", flush=True)
        except pika.exceptions.ProbableAuthenticationError:
            sys.exit("Nesprávne heslo.")
        except (pika.exceptions.AMQPError, OSError) as exc:
            print(f"História sa nedočítala ({exc!r}); pokračujem živými správami.",
                  file=sys.stderr, flush=True)
        mqtt_client = consume_mqtt()
        print(
            f"Skupina {GROUP} je pripojená. "
            "Prijímač beží nepretržite; ukončenie: Ctrl+C.",
            flush=True,
        )
        while True:
            try:
                consume_theatre()
            except (
                pika.exceptions.AMQPConnectionError,
                pika.exceptions.ChannelError,
                OSError,
            ) as exc:
                print(
                    f"RabbitMQ spojenie vypadlo ({exc}); "
                    f"opakujem o {RECONNECT_SECONDS}s.",
                    file=sys.stderr,
                    flush=True,
                )
                time.sleep(RECONNECT_SECONDS)
    except KeyboardInterrupt:
        print("Prijímač sa ukončuje.", flush=True)
    finally:
        if mqtt_client is not None:
            mqtt_client.loop_stop()
            mqtt_client.disconnect()


if __name__ == "__main__":
    main()
