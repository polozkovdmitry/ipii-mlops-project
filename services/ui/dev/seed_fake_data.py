"""Только для отдельной пустой демобазы после регистрации v1 сервисом API."""
import os
import random
from datetime import timedelta
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb

LABELS = ["legit", "spam", "phishing"]
MESSAGES = {
    "legit": ("team", "Meeting agenda", "Please review the attached budget before our weekly meeting."),
    "spam": ("sales", "Special offer", "Discount sale, free shipping and a bonus on your next order."),
    "phishing": ("alerts", "Account notice", "Your account has been suspended pending verification."),
}


def seed(conn):
    rng = random.Random(42)
    conn.execute("LOCK TABLE emails, model_versions IN SHARE ROW EXCLUSIVE MODE")
    if conn.execute("SELECT 1 FROM model_versions WHERE version=0 AND note='Демоархив'").fetchone():
        print("Демонстрационные письма уже добавлены.")
        return
    versions = conn.execute("SELECT version,status FROM model_versions").fetchall()
    if versions != [(1, "active")] or conn.execute("SELECT 1 FROM emails LIMIT 1").fetchone():
        raise SystemExit("Нужна отдельная пустая база с одной активной v1. Запустите API до загрузки писем.")
    now = conn.execute("SELECT now()").fetchone()[0]
    start = now - timedelta(hours=60)
    change = now - timedelta(minutes=85)
    # Демоархив v0 никогда не активируется. Реальный артефакт активной v1 остаётся на месте.
    conn.execute("""
        INSERT INTO model_versions (version, path, status, created_at, activated_at, train_rows,
                                    feedback_rows, metrics, trigger, note)
        VALUES (0,'v1/model.joblib','archived',%s,%s,8000,0,%s,'baseline','Демоархив')
    """, (start, start, Jsonb({"test": {"accuracy": .83, "macro_f1": .77, "recall": {"phishing": .61}}})))
    conn.execute("""UPDATE model_versions SET activated_at=%s, created_at=%s,
                    note='Демонстрация · время активации смоделировано' WHERE version=1""", (change, change))
    emails, predictions, feedback = [], [], []
    for i in range(7200):
        # Уплотняем последние три часа, чтобы в каждом окне было достаточно разметки.
        age = rng.uniform(1, 180) if i < 2700 else rng.uniform(180, 3600)
        ts = now - timedelta(minutes=age)
        version = int(ts >= change)
        source = rng.choices(["simulator", "ui", "api"], [88, 5, 7])[0]
        truth = rng.choices(LABELS, [60, 25, 15])[0]
        accuracy = [(0.88, 0.84, 0.59), (0.985, 0.96, 0.91)][version][LABELS.index(truth)]
        pred = truth if rng.random() < accuracy else rng.choice([k for k in LABELS if k != truth])
        confidence = rng.uniform(.72, .999) if pred == truth else rng.uniform(.38, .79)
        scores = [confidence if k == pred else (1 - confidence) / 2 for k in LABELS]
        sender, subject, body = MESSAGES[truth]
        uid = uuid4()
        emails.append((uid, source, sender + "@example.org", f"{subject} #{i+1}", body,
                       truth if source == "simulator" else None, ts, ts))
        latency = rng.lognormvariate(1.7 - .2 * version, .45)
        predictions.append((uid, version, pred, *scores, latency, ts + timedelta(milliseconds=latency)))
        if rng.random() < (.6 if pred != truth else .015):
            feedback.append((uid, truth, "simulated" if source == "simulator" else "user",
                             ts + timedelta(seconds=30)))
    with conn.cursor() as cur:
        cur.executemany("""INSERT INTO emails (email_id,source,sender,subject,body,true_label,sent_at,received_at)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""", emails)
        cur.executemany("""INSERT INTO predictions (email_id,model_version,predicted_label,score_legit,
                           score_spam,score_phishing,latency_ms,created_at)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""", predictions)
        cur.executemany("""INSERT INTO feedback (email_id,correct_label,source,created_at)
                           VALUES (%s,%s,%s,%s)""", feedback)
    print(f"Добавлено писем: {len(emails)}, оценок: {len(feedback)}. Смена модели: {change}.")


if __name__ == "__main__":
    with psycopg.connect(os.environ["APP_DB_DSN"]) as connection:
        seed(connection)
