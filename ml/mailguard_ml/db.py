import json
import os
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import psycopg2
from psycopg2.extras import Json, RealDictCursor


@contextmanager
def connect():
    conn = psycopg2.connect(os.environ["APP_DB_DSN"], connect_timeout=10)
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cursor:
            yield cursor
    finally:
        conn.close()


def register_baseline(cursor, models_dir: Path) -> None:
    cursor.execute("SELECT 1 FROM model_versions WHERE status = 'active'")
    if cursor.fetchone():
        return
    meta = json.loads((models_dir / "v1" / "meta.json").read_text(encoding="utf-8"))
    cursor.execute(
        """
        INSERT INTO model_versions (
            version, path, status, created_at, activated_at, train_rows, feedback_rows, metrics, trigger, note
        )
        VALUES (1, 'v1/model.joblib', 'active', %s, now(), %s, %s, %s, 'baseline', 'Базовая модель')
        ON CONFLICT DO NOTHING
        """,
        (meta["created_at"], meta["train_rows"], meta["feedback_rows"], Json(meta["metrics"])),
    )


def count_new_feedback(cursor) -> int:
    cursor.execute(
        """
        SELECT count(*) AS total
        FROM feedback
        WHERE created_at > COALESCE((SELECT max(created_at) FROM model_versions), '-infinity')
        """
    )
    return cursor.fetchone()["total"]


def feedback_snapshot(cursor) -> tuple[datetime, list[dict]]:
    cursor.execute("SELECT clock_timestamp() AS watermark")
    watermark = cursor.fetchone()["watermark"]
    cursor.execute(
        """
        SELECT DISTINCT ON (f.email_id) f.email_id, e.subject, e.body, f.correct_label AS label
        FROM feedback f JOIN emails e USING (email_id)
        WHERE f.created_at <= %s
        ORDER BY f.email_id, f.created_at DESC, f.feedback_id DESC
        """,
        (watermark,),
    )
    return watermark, cursor.fetchall()


def next_version(cursor) -> int:
    cursor.execute("SELECT COALESCE(max(version), 0) + 1 AS version FROM model_versions")
    return cursor.fetchone()["version"]


def register_candidate(cursor, meta: dict, watermark: str, promoted: bool, note: str) -> None:
    version = meta["version"]
    cursor.execute(
        """
        INSERT INTO model_versions (
            version, path, status, created_at, train_rows, feedback_rows, metrics, trigger, note
        )
        VALUES (%s, %s, 'rejected', %s, %s, %s, %s, %s, %s)
        """,
        (version, f"v{version}/model.joblib", watermark, meta["train_rows"], meta["feedback_rows"],
         Json(meta["metrics"]), meta["trigger"], note),
    )
    if promoted:
        cursor.execute("UPDATE model_versions SET status = 'archived' WHERE status = 'active'")
        cursor.execute(
            "UPDATE model_versions SET status = 'active', activated_at = now() WHERE version = %s",
            (version,),
        )
