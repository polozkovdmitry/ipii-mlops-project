"""Kafka → модель → PostgreSQL → Kafka. Фиксируем смещения после подтверждения публикации."""
import json
import logging
import signal
from datetime import timezone
from typing import Literal

from confluent_kafka import Consumer, KafkaException, Producer, TopicPartition
from pydantic import AwareDatetime, BaseModel, UUID4, model_validator

from . import config, db
from .logs import get_logger, log_event
from .model_store import ModelStore

logger = get_logger("worker")


class Incoming(BaseModel):
    email_id: UUID4
    source: Literal["simulator", "api", "ui"]
    sender: str | None = None
    subject: str | None = None
    body: str
    sent_at: AwareDatetime
    true_label: Literal["legit", "spam", "phishing"] | None

    @model_validator(mode="after")
    def check_fields(self):
        if (self.source == "simulator") != (self.true_label is not None):
            raise ValueError("Неверная разметка")
        if not self.body.strip() or any("\x00" in (v or "") for v in (self.sender, self.subject, self.body)):
            raise ValueError("Некорректный текст")
        return self


def process(messages, consumer, producer, conn, store):
    offsets = {}
    failures = []

    def delivered(error, msg):
        if error:
            failures.append(error)

    for msg in messages:
        if msg.error():
            raise KafkaException(msg.error())
        offsets[msg.partition()] = TopicPartition(msg.topic(), msg.partition(), msg.offset() + 1)
        try:
            mail = Incoming.model_validate_json(msg.value() or b"")
        except ValueError:
            log_event(logger, "message_failed", logging.WARNING, partition=msg.partition(),
                      offset=msg.offset(), error="Некорректное входное сообщение")
            continue
        result = db.save(conn, mail.email_id, mail, store.predict(mail.subject, mail.body))
        result["email_id"] = str(mail.email_id)
        result["scored_at"] = result["scored_at"].astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        producer.produce(config.TOPIC_SCORED, key=result["email_id"],
                         value=json.dumps(result), on_delivery=delivered)
        log_event(logger, "email_scored", email_id=mail.email_id,
                  model_version=result["model_version"], latency_ms=result["latency_ms"])

    if producer.flush(30) or failures:
        raise RuntimeError(f"Нет подтверждения Kafka: {failures}")
    for partition in consumer.commit(offsets=list(offsets.values()), asynchronous=False):
        if partition.error:
            raise KafkaException(partition.error)


def main():
    log_event(logger, "startup")
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    store = ModelStore(logger)
    with store.running(), db.connect() as conn:
        kafka = {"bootstrap.servers": config.KAFKA_BOOTSTRAP}
        producer = Producer({**kafka, "enable.idempotence": True, "message.timeout.ms": 25000})
        consumer = Consumer({**kafka, "group.id": "inference-worker",
                             "enable.auto.commit": False, "auto.offset.reset": "earliest"})
        consumer.subscribe([config.TOPIC_INCOMING])
        try:
            while not stopping:
                messages = consumer.consume(32, timeout=0.1)
                if messages:
                    process(messages, consumer, producer, conn, store)
        except Exception as exc:
            # При сбое инфраструктуры Compose перезапустит процесс с последнего коммита.
            log_event(logger, "worker_failed", logging.ERROR, error=type(exc).__name__)
            raise
        finally:
            consumer.close()


if __name__ == "__main__":
    main()
