"""Наполнить демобазу исправлениями реальных ошибок v1 на потоке."""

import argparse
import hashlib
import sys
from pathlib import Path
from random import Random
from uuid import UUID

import joblib
from psycopg2.extras import execute_values

ML_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML_DIR))
from mailguard_ml import db
from mailguard_ml.retrain import models_dir
from mailguard_ml.train import SEED, load_data, texts


def seed(limit: int) -> int:
    directory = models_dir()
    model = joblib.load(directory / "v1" / "model.joblib")
    stream = load_data(ML_DIR / "data" / "stream.csv.gz")
    predicted = model.predict(texts(stream))
    errors = list(stream[predicted != stream["label"]].itertuples(index=False))
    Random(SEED).shuffle(errors)
    emails = []
    feedback = []
    for row in errors[:limit]:
        digest = hashlib.sha256(f"mailguard-seed/{row.sample_id}".encode()).digest()
        email_id = str(UUID(bytes=digest[:16], version=4))
        emails.append((email_id, row.sender, row.subject, row.body, row.label))
        feedback.append((email_id, row.label))
    with db.connect() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(421026)")
        db.register_baseline(cursor, directory)
        if not emails:
            return 0
        execute_values(
            cursor,
            """INSERT INTO emails (email_id, source, sender, subject, body, true_label, sent_at)
               VALUES %s ON CONFLICT (email_id) DO NOTHING""",
            emails,
            template="(%s::uuid, 'simulator', %s, %s, %s, %s, now())",
        )
        inserted = execute_values(
            cursor,
            """
            INSERT INTO feedback (email_id, correct_label, source)
            SELECT s.email_id, s.label, 'simulated' FROM (VALUES %s) AS s(email_id, label)
            WHERE NOT EXISTS (SELECT 1 FROM feedback f WHERE f.email_id = s.email_id)
            RETURNING feedback_id
            """,
            feedback,
            template="(%s::uuid, %s)",
            fetch=True,
        )
    return len(inserted)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=600, help="максимальное число исправленных писем")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit должен быть положительным")
    print(f"Добавлено исправлений: {seed(args.limit)}")


if __name__ == "__main__":
    main()
