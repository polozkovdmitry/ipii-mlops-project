"""Интеграционная проверка на работающем стенде. Оставляет тестовые записи."""
import json
import os
import time
import uuid
from datetime import datetime, timezone

import psycopg
import requests
from confluent_kafka import Producer

api = os.environ["API_URL"]


def request(path, status=200, data=None):
    response = requests.request("POST" if data is not None else "GET",
                                api + path, json=data, timeout=10)
    assert response.status_code == status, (path, response.status_code)
    return response.json()


assert request("/health")["status"] == "ok"
assert request("/model/reload", data={})["version"] == request("/model")["version"]
request("/predict", 422, {"body": " "})
result = request("/predict", data={"body": "Meeting tomorrow at noon", "source": "ui"})
assert set(result["scores"]) == {"spam", "phishing", "legit"}
assert abs(sum(result["scores"].values()) - 1) < 1e-5
request("/feedback", 404, {"email_id": str(uuid.uuid4()), "correct_label": "legit"})
request("/feedback", 201, {"email_id": result["email_id"], "correct_label": "legit"})
print("HTTP и обратная связь прошли проверку")

topic = os.environ["TOPIC_INCOMING"]
producer = Producer({"bootstrap.servers": os.environ["KAFKA_BOOTSTRAP"]})
key = str(uuid.uuid4())
mail = dict(email_id=key, sender="check@local", subject="Meeting", body="See you tomorrow",
            sent_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            source="api", true_label=None)
for value in (b"{", json.dumps(mail), json.dumps(mail)):
    producer.produce(topic, key=key, value=value)
assert producer.flush(10) == 0
with psycopg.connect(os.environ["APP_DB_DSN"], autocommit=True) as db:
    for _ in range(100):
        if db.execute("SELECT count(*) FROM predictions WHERE email_id=%s", (key,)).fetchone() == (1,):
            break
        time.sleep(0.2)
    else:
        raise TimeoutError("Нет предсказания после битого сообщения")
print("После битого сообщения обработано письмо", key)
