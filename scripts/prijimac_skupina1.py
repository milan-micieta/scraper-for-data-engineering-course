#!/usr/bin/env python3
"""Collect flight sales from Kafka and theatre sales from RabbitMQ."""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

from confluent_kafka import Consumer, KafkaException
import pika


# Landing zóna data lake-u: prijímač sem iba pridáva (append-only JSONL + kurzory);
# do nemennej raw zóny ich presúva scripts/datalake.py ingest
LANDING_DIR = Path(__file__).resolve().parent.parent / "datalake" / "landing" / "skupina1"

# ==== NASTAVENIA PRIAMO V SÚBORE ====
TEAM = "team9"
KAFKA_PASSWORD = "51c3cd63bb9cce640a00ab93f975ef6d"
RABBIT_PASSWORD = "e0d4da6d775a596395ef4aebb8e95400"
# ====================================

KAFKA_BOOTSTRAP = "158.180.46.49:9092"
KAFKA_TOPIC = "flights.sales"
AMQP_HOST = "158.180.46.49"
AMQP_PORT = 5672
AMQP_VHOST = "/"


def load_event_ids(path: Path) -> set[str]:
    event_ids: set[str] = set()
    if not path.exists():
        return event_ids
    with path.open(encoding="utf-8") as source:
        for line in source:
            try:
                event = json.loads(line)
                if isinstance(event, dict) and event.get("event_id"):
                    event_ids.add(str(event["event_id"]))
            except json.JSONDecodeError:
                print(f"Preskakujem poškodený riadok v {path}", file=sys.stderr)
    return event_ids


def save_once(path: Path, event_ids: set[str], lock: threading.Lock, event: Any) -> bool:
    if not isinstance(event, dict) or not event.get("event_id"):
        raise ValueError("správa nemá event_id")
    event_id = str(event["event_id"])
    with lock:
        if event_id in event_ids:
            return False
        with path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(event, ensure_ascii=False) + "\n")
        event_ids.add(event_id)
    return True


def collect_kafka(
    team: str,
    password: str,
    path: Path,
    event_ids: set[str],
    lock: threading.Lock,
) -> None:
    consumer = Consumer(
        {
            "bootstrap.servers": KAFKA_BOOTSTRAP,
            "security.protocol": "SASL_PLAINTEXT",
            "sasl.mechanism": "PLAIN",
            "sasl.username": "reader",
            "sasl.password": password,
            "group.id": team,
            "auto.offset.reset": "earliest",
            "enable.auto.commit": True,
        }
    )
    consumer.subscribe([KAFKA_TOPIC])
    print(f"Kafka počúva {KAFKA_TOPIC} v skupine {team}", flush=True)
    try:
        while True:
            message = consumer.poll(1.0)
            if message is None:
                continue
            if message.error():
                print(f"Kafka chyba: {message.error()}", file=sys.stderr, flush=True)
                continue
            event = json.loads(message.value().decode("utf-8"))
            if save_once(path, event_ids, lock, event):
                print(f"Kafka uložené: {event['event_id']}", flush=True)
    finally:
        consumer.close()


def collect_rabbitmq(
    team: str,
    password: str,
    path: Path,
    event_ids: set[str],
    lock: threading.Lock,
) -> None:
    queue = f"theatre.sales.{team}"
    credentials = pika.PlainCredentials("reader", password)
    connection = pika.BlockingConnection(
        pika.ConnectionParameters(
            host=AMQP_HOST,
            port=AMQP_PORT,
            virtual_host=AMQP_VHOST,
            credentials=credentials,
        )
    )
    channel = connection.channel()
    channel.queue_declare(queue=queue, passive=True)
    channel.basic_qos(prefetch_count=50)

    def on_message(channel, method, properties, body):
        try:
            event = json.loads(body.decode("utf-8"))
            save_once(path, event_ids, lock, event)
            channel.basic_ack(method.delivery_tag)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError, OSError) as exc:
            print(f"RabbitMQ správa sa neuložila: {exc}", file=sys.stderr, flush=True)
            channel.basic_nack(method.delivery_tag, requeue=True)

    channel.basic_consume(queue=queue, on_message_callback=on_message)
    print(f"RabbitMQ počúva queue {queue}", flush=True)
    try:
        channel.start_consuming()
    finally:
        if connection.is_open:
            connection.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--team",
        default=TEAM,
        help="team name (default: hodnota konštanty TEAM v súbore)",
    )
    parser.add_argument("--output-dir", default=str(LANDING_DIR), help="directory for JSONL files (default: datalake/landing/skupina1)")
    args = parser.parse_args()

    if not KAFKA_PASSWORD or not RABBIT_PASSWORD:
        parser.error("V súbore nie sú vyplnené KAFKA_PASSWORD a RABBIT_PASSWORD")

    team = args.team.strip().lower()
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    flight_path = output_dir / f"{team}_flight_sales.jsonl"
    theatre_path = output_dir / f"{team}_theatre_sales.jsonl"
    flight_ids = load_event_ids(flight_path)
    theatre_ids = load_event_ids(theatre_path)
    lock = threading.Lock()

    kafka_thread = threading.Thread(
        target=collect_kafka,
        args=(team, KAFKA_PASSWORD, flight_path, flight_ids, lock),
        name="kafka-sales",
        daemon=True,
    )
    rabbit_thread = threading.Thread(
        target=collect_rabbitmq,
        args=(team, RABBIT_PASSWORD, theatre_path, theatre_ids, lock),
        name="rabbitmq-sales",
        daemon=True,
    )
    kafka_thread.start()
    rabbit_thread.start()
    print(
        f"Tím {team}: zber beží do {flight_path.name} a {theatre_path.name}. "
        "Ukončenie: Ctrl+C.",
        flush=True,
    )
    try:
        kafka_thread.join()
        rabbit_thread.join()
    except KeyboardInterrupt:
        print("Zber sa ukončuje.", flush=True)
        return 0
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KafkaException, pika.exceptions.AMQPConnectionError) as exc:
        print(f"Pripojenie zlyhalo: {exc}", file=sys.stderr)
        raise SystemExit(1)