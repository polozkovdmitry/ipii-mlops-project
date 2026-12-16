"""Измерение HTTP и пути от публикации в Kafka до записи в predictions."""
import argparse
import json
import math
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import psycopg
import requests
from confluent_kafka import Producer

MAIL = dict(subject="Team meeting", body="Please review the attached agenda before our meeting on Friday.",
            source="api", sender="loadtest@local")


def http(n, concurrency):
    def client(count):
        elapsed = []
        with requests.Session() as session:
            for _ in range(count):
                start = time.perf_counter()
                response = session.post(os.environ["API_URL"] + "/predict", json=MAIL, timeout=30)
                response.raise_for_status()
                elapsed.append((time.perf_counter() - start) * 1000)
        return elapsed

    counts = [n // concurrency + (i < n % concurrency) for i in range(concurrency)]
    start = time.perf_counter()
    with ThreadPoolExecutor(concurrency) as pool:
        samples = sorted(t for group in pool.map(client, counts) for t in group)
    duration = time.perf_counter() - start
    percentiles = [samples[math.ceil(q * n) - 1] for q in (0.50, 0.95, 0.99)]
    print(f"| {concurrency} | {n} | {n/duration:.2f} | " +
          " | ".join(f"{p:.2f}" for p in percentiles) + " |")


def stream(n):
    producer = Producer({"bootstrap.servers": os.environ["KAFKA_BOOTSTRAP"],
                         "enable.idempotence": True, "message.timeout.ms": 30000})
    topic = os.environ["TOPIC_INCOMING"]
    producer.list_topics(timeout=10)
    ids = [uuid.uuid4() for _ in range(n)]
    failures = []

    def delivered(err, msg):
        if err:
            failures.append(err)

    with psycopg.connect(os.environ["APP_DB_DSN"], autocommit=True) as conn:
        conn.execute("CREATE TEMP TABLE batch (email_id UUID PRIMARY KEY)")
        with conn.cursor().copy("COPY batch FROM STDIN") as copy:
            for key in ids:
                copy.write_row((key,))
        conn.execute("ANALYZE batch")
        start = time.perf_counter()
        for key in ids:
            sent_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            mail = dict(MAIL, email_id=str(key), sent_at=sent_at, true_label=None)
            producer.produce(topic, key=str(key), value=json.dumps(mail), on_delivery=delivered)
        if producer.flush(35) or failures:
            raise RuntimeError(f"Ошибка публикации в Kafka: {failures}")
        while True:
            total, = conn.execute("SELECT count(*) FROM batch JOIN predictions USING(email_id)").fetchone()
            seconds = time.perf_counter() - start
            if total == n:
                print(f"Kafka → БД: {total}/{n}, {seconds:.3f} с, {n/seconds:.2f} писем/с")
                return
            if seconds > 180:
                raise TimeoutError(f"Обработано {total}/{n}. Проверьте логи worker.")
            time.sleep(0.05)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--http", type=int, default=300, help="Запросов на каждый уровень параллельности")
    parser.add_argument("--stream", type=int, default=1500, help="Писем в Kafka")
    parser.add_argument("--clients", type=int, nargs="+", default=[1, 4, 16])
    args = parser.parse_args()
    if args.http < 0 or args.stream < 0 or any(c < 1 or (args.http and c > args.http) for c in args.clients):
        parser.error("Проверьте число запросов и клиентов")
    if args.http:
        print("| Клиенты | Запросы | RPS | p50, мс | p95, мс | p99, мс |")
        print("|---:|---:|---:|---:|---:|---:|")
        for clients in args.clients:
            http(args.http, clients)
    if args.stream:
        stream(args.stream)
