#!/usr/bin/env python3
"""Prijímač dát tímu 9 pre ostatné skupiny: letenky z MQTT a vstupenky La Scala z RabbitMQ.

Návod: micieta-michalekova-mikolaj.md (časti MQTT a RabbitMQ). Formát správ: schema_version 2
(kapitola 4 technickej správy). Heslo sa zadáva cez CLOUDAMQP_PASSWORD alebo interaktívne.

Environment premenné (všetky voliteľné, inak sa skript opýta / použije odvodenú hodnotu):
  CLOUDAMQP_CONSUMER_ID   názov skupiny, napr. SKUPINA2
  CLOUDAMQP_CLIENT_ID     MQTT client_id, predvolene <skupina>-consumer
  CLOUDAMQP_QUEUE         RabbitMQ queue, predvolene theatre.<SKUPINA>
  CLOUDAMQP_PASSWORD      heslo k CloudAMQP

Výstup (append-only JSONL v aktuálnom priečinku): team9_letenky.jsonl, team9_vstupenky.jsonl.
Doručenie je at-least-once; duplicitné správy sa odfiltrujú podľa event_id.
"""

from __future__ import annotations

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


HOST = "swallow.lmq.cloudamqp.com"
VHOST = "ohcweerr"
MQTT_TOPIC = "di/team9/flights"
THEATRE_EXCHANGE = "di.team9.theatre"
ROUTING_KEY = "theatre.sales"
RECONNECT_SECONDS = 10

FLIGHTS_FILE = Path("team9_letenky.jsonl")
THEATRE_FILE = Path("team9_vstupenky.jsonl")


def load_event_ids(path: Path) -> set[str]:
    """event_id už uložených správ (deduplikácia pri opätovnom doručení)."""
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


class JsonlSink:
    """Zapisuje správy do JSONL; každé event_id iba raz."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.seen = load_event_ids(path)
        self.lock = threading.Lock()

    def save(self, payload: bytes) -> bool:
        message = json.loads(payload.decode("utf-8"))
        event_id = str(message.get("event_id") or "")
        with self.lock:
            if event_id and event_id in self.seen:
                return False
            with self.path.open("a", encoding="utf-8") as output:
                output.write(json.dumps(message, ensure_ascii=False) + "\n")
            if event_id:
                self.seen.add(event_id)
        print(self.path.name, event_id, flush=True)
        return True


def read_config() -> tuple[str, str, str, str]:
    group = (os.getenv("CLOUDAMQP_CONSUMER_ID") or input("Názov vašej skupiny (napr. SKUPINA2): ")).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{1,29}", group):
        sys.exit("Názov skupiny musí mať 2–30 znakov: písmená, čísla alebo pomlčka.")
    client_id = (os.getenv("CLOUDAMQP_CLIENT_ID") or f"{group.lower()}-consumer").strip()
    queue = (os.getenv("CLOUDAMQP_QUEUE") or f"theatre.{group.upper()}").strip()
    password = (os.getenv("CLOUDAMQP_PASSWORD") or getpass.getpass("CloudAMQP heslo: ")).strip()
    if not password:
        sys.exit("Heslo nesmie byť prázdne.")
    return group, client_id, queue, password


def consume_theatre(queue: str, password: str, sink: JsonlSink) -> None:
    tls = ssl.create_default_context()
    connection = pika.BlockingConnection(
        pika.ConnectionParameters(
            host=HOST,
            port=5671,
            virtual_host=VHOST,
            credentials=pika.PlainCredentials(VHOST, password),
            ssl_options=pika.SSLOptions(tls, server_hostname=HOST),
            heartbeat=60,
        )
    )
    channel = connection.channel()
    channel.queue_declare(queue=queue, durable=True)
    channel.queue_bind(queue=queue, exchange=THEATRE_EXCHANGE, routing_key=ROUTING_KEY)
    channel.basic_qos(prefetch_count=50)

    def on_message(channel, method, properties, body):
        try:
            sink.save(body)
        except (UnicodeDecodeError, json.JSONDecodeError, OSError) as exc:
            print(f"RabbitMQ správa sa neuložila: {exc}", file=sys.stderr, flush=True)
            channel.basic_nack(method.delivery_tag, requeue=True)
            return
        channel.basic_ack(method.delivery_tag)  # ack až po zápise na disk

    channel.basic_consume(queue=queue, on_message_callback=on_message)
    print(f"RabbitMQ počúva queue {queue}", flush=True)
    try:
        channel.start_consuming()
    finally:
        if connection.is_open:
            connection.close()


def consume_mqtt(client_id: str, password: str, sink: JsonlSink) -> mqtt.Client:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id, clean_session=False)
    client.username_pw_set(f"{VHOST}:{VHOST}", password)
    client.tls_set_context(ssl.create_default_context())

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"MQTT pripojenie odmietnuté: {reason_code}", file=sys.stderr, flush=True)
            return
        client.subscribe(MQTT_TOPIC, qos=1)
        print(f"MQTT počúva topic {MQTT_TOPIC}", flush=True)

    def on_message(client, userdata, message):
        try:
            sink.save(message.payload)
        except (UnicodeDecodeError, json.JSONDecodeError, OSError) as exc:
            print(f"MQTT správa sa neuložila: {exc}", file=sys.stderr, flush=True)

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(HOST, 8883, keepalive=60)
    client.loop_start()
    return client


def main() -> None:
    group, client_id, queue, password = read_config()
    flights = JsonlSink(FLIGHTS_FILE)
    theatre = JsonlSink(THEATRE_FILE)
    mqtt_client = None
    try:
        mqtt_client = consume_mqtt(client_id, password, flights)
        print(f"Skupina {group} je pripojená. Prijímač beží nepretržite; ukončenie: Ctrl+C.", flush=True)
        while True:
            try:
                consume_theatre(queue, password, theatre)
            except (pika.exceptions.AMQPConnectionError, pika.exceptions.ChannelError, OSError) as exc:
                print(f"RabbitMQ spojenie vypadlo ({exc}); opakujem o {RECONNECT_SECONDS}s.",
                      file=sys.stderr, flush=True)
                time.sleep(RECONNECT_SECONDS)
    except KeyboardInterrupt:
        print("Prijímač sa ukončuje.", flush=True)
    finally:
        if mqtt_client is not None:
            mqtt_client.loop_stop()
            mqtt_client.disconnect()


if __name__ == "__main__":
    main()
