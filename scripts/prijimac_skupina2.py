#!/usr/bin/env python3
"""Dlhodobý prijímač predaných leteniek a vstupeniek zo SKUPINA2."""

from __future__ import annotations

import getpass
import json
import os
import re
import ssl
import sys
import time
from pathlib import Path

import pika
import pika.exceptions
import paho.mqtt.client as mqtt


HOST = "cow.rmq2.cloudamqp.com"
VHOST = "pmybbpdr"
MQTT_TOPIC = "di/SKUPINA2/flights"
THEATRE_EXCHANGE = "di.SKUPINA2.theatre"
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
FLIGHTS_FILE = LANDING_DIR / f"skupina2_letenky_{GROUP}.jsonl"
THEATRE_FILE = LANDING_DIR / f"skupina2_vstupenky_{GROUP}.jsonl"


def save(path: Path, payload: bytes) -> None:
    message = json.loads(payload.decode("utf-8"))
    with path.open("a", encoding="utf-8") as output:
        output.write(json.dumps(message, ensure_ascii=False) + "\n")
    print(path.name, message.get("bundle_id") or message.get("event_id", ""), flush=True)


def consume_theatre() -> None:
    tls = ssl.create_default_context()
    connection = pika.BlockingConnection(
        pika.ConnectionParameters(
            host=HOST,
            port=5671,
            virtual_host=VHOST,
            credentials=pika.PlainCredentials(VHOST, PASSWORD),
            ssl_options=pika.SSLOptions(tls, server_hostname=HOST),
            heartbeat=60,
        )
    )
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


def main() -> None:
    LANDING_DIR.mkdir(parents=True, exist_ok=True)
    mqtt_client = None
    try:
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
