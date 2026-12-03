#!/usr/bin/env python3
"""End-to-end smoke test for the local La Scala Kafka stream.

Usage:
    python src/test/python/test_kafka_local.py
    python src/test/python/test_kafka_local.py --bootstrap-servers 127.0.0.1:19092
"""

import argparse
import json
import sys
import time
import uuid
from datetime import datetime, timezone


def build_snapshot():
    return {
        "schema_version": 1,
        "event_id": f"python-test-{uuid.uuid4()}",
        "scraped_at": datetime.now(timezone.utc).isoformat(),
        "performance": "Python Kafka smoke test",
        "show_start": "2026-12-06T20:00:00+01:00",
        "currency": "EUR",
        "prices": [
            {
                "zoneId": "test-zone",
                "zoneName": "Test zone",
                "availableSeats": 10,
                "tariffId": "full",
                "tariffName": "Full",
                "price": 12.34,
                "presaleFee": 0.0,
                "commission": 0.0,
            }
        ],
    }


def run(bootstrap_servers, topic, timeout):
    try:
        from confluent_kafka import Consumer, Producer
        from confluent_kafka.admin import AdminClient, NewTopic
    except ImportError:
        raise SystemExit(
            "Missing dependency. Install it with: "
            "python -m pip install confluent-kafka"
        )

    admin = AdminClient({"bootstrap.servers": bootstrap_servers})
    topic_result = admin.create_topics(
        [NewTopic(topic, num_partitions=1, replication_factor=1)]
    )[topic]
    try:
        topic_result.result(timeout=timeout)
        print(f"Created topic {topic}")
    except Exception as exc:
        if "TOPIC_ALREADY_EXISTS" not in str(exc):
            raise RuntimeError(f"Could not create topic {topic}: {exc}") from exc
        print(f"Using existing topic {topic}")

    snapshot = build_snapshot()
    payload = json.dumps(snapshot, ensure_ascii=False).encode("utf-8")
    producer = Producer({"bootstrap.servers": bootstrap_servers})
    producer.produce(topic, key=snapshot["event_id"], value=payload)
    producer.flush(timeout)

    consumer = Consumer({
        "bootstrap.servers": bootstrap_servers,
        "group.id": f"python-smoke-{uuid.uuid4()}",
        "auto.offset.reset": "latest",
        "enable.auto.commit": False,
    })
    consumer.subscribe([topic])
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            message = consumer.poll(0.5)
            if message is None:
                continue
            if message.error():
                raise RuntimeError(f"Kafka consumer error: {message.error()}")
            received = json.loads(message.value().decode("utf-8"))
            if received.get("event_id") != snapshot["event_id"]:
                continue
            if received.get("schema_version") != 1:
                raise AssertionError("Unexpected schema_version")
            if received.get("prices", [{}])[0].get("price") != 12.34:
                raise AssertionError("Unexpected test price")
            consumer.commit(message=message, asynchronous=False)
            print("Kafka round trip succeeded:")
            print(json.dumps(received, ensure_ascii=False, indent=2))
            return
    finally:
        consumer.close()
    raise TimeoutError(
        f"Did not receive event {snapshot['event_id']} within {timeout} seconds"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-servers", default="127.0.0.1:19092")
    parser.add_argument("--topic", default="lascala.prices")
    parser.add_argument("--timeout", type=float, default=15)
    args = parser.parse_args()
    try:
        run(args.bootstrap_servers, args.topic, args.timeout)
    except Exception as exc:
        print(f"Kafka smoke test failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
