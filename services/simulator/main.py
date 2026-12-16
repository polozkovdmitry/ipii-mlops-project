"""Поток писем из CSV и имитация пользовательских исправлений."""
import csv
import gzip
import json
import os
import random
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests
from confluent_kafka import Consumer, KafkaException, Producer

API = os.environ["API_URL"].rstrip("/")
KAFKA = {"bootstrap.servers": os.environ["KAFKA_BOOTSTRAP"]}
INCOMING = os.environ["TOPIC_INCOMING"]
SCORED = os.environ["TOPIC_SCORED"]
RATE = float(os.getenv("SIM_RATE_PER_SEC", "2"))
CHANCE = float(os.getenv("SIM_FEEDBACK_RATE", "0.5"))
LOG = Path(os.getenv("LOG_DIR", "/logs")) / "simulator.log"


def utc():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def log(event, level="INFO", **data):
    line = json.dumps(dict(ts=utc(), service="simulator", level=level, event=event, **data),
                      ensure_ascii=False)
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as file:
        file.write(line + "\n")


def rows():
    csv.field_size_limit(2**24)
    while True:
        with gzip.open(os.environ["STREAM_DATA_PATH"], "rt", encoding="utf-8", newline="") as file:
            yield from csv.DictReader(file)


def send(producer):
    for count, row in enumerate(rows(), 1):
        started = time.monotonic()
        email = dict(email_id=str(uuid.uuid4()), source="simulator", sender=row["sender"],
                     subject=row["subject"], body=row["body"], sent_at=utc(), true_label=row["label"])
        errors = []
        producer.produce(INCOMING, key=email["email_id"], value=json.dumps(email, ensure_ascii=False),
                         on_delivery=lambda err, msg: errors.append(err) if err else None)
        producer.flush()
        if errors:
            raise KafkaException(errors[0])
        if count % 100 == 0:
            log("email_sent", count=count, email_id=email["email_id"])
        time.sleep(max(0, started + 1 / RATE - time.monotonic()))


def correction(item):
    if not isinstance(item, dict) or item.get("source") != "simulator":
        return None
    labels = ("legit", "spam", "phishing")
    truth, predicted = item.get("true_label"), item.get("predicted_label")
    if truth in labels and predicted in labels and truth != predicted and random.random() < CHANCE:
        return dict(email_id=item["email_id"], source="simulated", correct_label=truth)


def feedback():
    consumer = Consumer({**KAFKA, "group.id": "simulator-feedback",
                         "enable.auto.commit": False, "auto.offset.reset": "earliest"})
    consumer.subscribe([SCORED])
    try:
        while True:
            msg = consumer.poll(1)
            if msg is None:
                continue
            if msg.error():
                raise KafkaException(msg.error())
            try:
                payload = correction(json.loads(msg.value() or b""))
            except (ValueError, KeyError):
                log("message_failed", "WARNING", offset=msg.offset())
                payload = None
            if payload:
                while True:
                    try:
                        response = requests.post(API + "/feedback", json=payload, timeout=5)
                        if response.status_code in (404, 422):
                            log("feedback_rejected", "WARNING", status=response.status_code)
                            break
                        response.raise_for_status()
                        log("feedback_sent", email_id=payload["email_id"])
                        break
                    except requests.RequestException:
                        log("feedback_retry", "WARNING")
                        time.sleep(2)
            consumer.commit(message=msg, asynchronous=False)
    finally:
        consumer.close()


def run_bot():
    while True:
        try:
            feedback()
        except KafkaException:
            log("consumer_retry", "WARNING")
            time.sleep(2)


def main():
    LOG.parent.mkdir(parents=True, exist_ok=True)
    enabled = os.getenv("SIM_ENABLED", "true").lower() == "true"
    log("startup", enabled=enabled)
    if not enabled:
        threading.Event().wait()
        return
    if RATE <= 0 or not 0 <= CHANCE <= 1:
        raise ValueError("Проверьте SIM_RATE_PER_SEC и SIM_FEEDBACK_RATE")
    producer = Producer({**KAFKA, "enable.idempotence": True, "linger.ms": 0})
    while True:
        try:
            requests.get(API + "/health", timeout=3).raise_for_status()
            topics = producer.list_topics(timeout=5).topics
            if all(t in topics and topics[t].partitions for t in (INCOMING, SCORED)):
                break
        except (requests.RequestException, KafkaException):
            pass
        log("waiting_for_services", "WARNING")
        time.sleep(2)
    threading.Thread(target=run_bot, daemon=True).start()
    send(producer)


if __name__ == "__main__":
    main()
