from contextlib import contextmanager
import json
import logging
import threading
import time
from pathlib import Path

import joblib
from psycopg.types.json import Jsonb

from . import config, db
from .logs import log_event


def make_text(subject: str | None, body: str | None) -> str:
    return f"{subject or ''}\n\n{body or ''}"


class ModelStore:
    def __init__(self, logger: logging.Logger):
        self._logger = logger
        self._lock = threading.Lock()
        self._refresh_lock = threading.Lock()
        self._model = None
        self.info = None
        self.version: int | None = None

    def ensure_baseline_registered(self) -> None:
        """Если активной модели нет — регистрирует v1 из models/v1/meta.json."""
        with db.connect() as conn, conn.transaction():
            conn.execute("LOCK TABLE model_versions IN SHARE ROW EXCLUSIVE MODE")
            if conn.execute("SELECT 1 FROM model_versions WHERE status = 'active'").fetchone():
                return
            meta = json.loads((Path(config.MODELS_DIR) / "v1" / "meta.json").read_text(encoding="utf-8"))
            conn.execute(
                """
                INSERT INTO model_versions
                    (version, path, status, activated_at, train_rows, feedback_rows, metrics, trigger, note)
                VALUES (1, 'v1/model.joblib', 'active', now(), %s, %s, %s, 'baseline',
                        'Зарегистрирована автоматически при первом запуске')
                ON CONFLICT (version) DO NOTHING
                """,
                (meta.get("train_rows"), meta.get("feedback_rows", 0), Jsonb(meta.get("metrics"))),
            )

            conn.execute("""
                UPDATE model_versions SET status='active', activated_at=now()
                WHERE version=1 AND status <> 'active'
            """)

    @contextmanager
    def running(self):
        self.ensure_baseline_registered()
        self.refresh()
        stopped = threading.Event()

        def poll():
            while not stopped.wait(max(1, config.MODEL_POLL_SEC)):
                self.refresh()

        thread = threading.Thread(target=poll, daemon=True)
        thread.start()
        try:
            yield
        finally:
            stopped.set()
            thread.join(timeout=5)

    def refresh(self):
        # Сериализуем ручную и фоновую загрузку. Предсказания не ждут чтения файла.
        with self._refresh_lock:
            row = None
            try:
                with db.connect() as conn:
                    row = conn.execute("""
                        SELECT version, path, activated_at, metrics
                        FROM model_versions WHERE status='active'
                    """).fetchone()
                if not row:
                    raise RuntimeError("Нет активной модели")
                if self.info == row:
                    return
                model = joblib.load(Path(config.MODELS_DIR) / row["path"])
                if set(model.classes_) != {"legit", "spam", "phishing"}:
                    raise ValueError("Неожиданные классы модели")
                model.predict_proba([make_text(None, "test")])
            except Exception as exc:
                log_event(self._logger, "model_reload_failed", logging.ERROR,
                          model_version=row and row["version"], error=str(exc))
                if self._model is None:
                    raise
                return
            with self._lock:
                self._model, self.version, self.info = model, row["version"], row
            log_event(self._logger, "model_loaded", model_version=self.version, path=row["path"])

    def predict(self, subject: str | None, body: str | None) -> dict:
        with self._lock:
            model, version = self._model, self.version
        started = time.perf_counter()
        proba = model.predict_proba([make_text(subject, body)])[0]
        latency_ms = (time.perf_counter() - started) * 1000
        scores = {str(label): float(p) for label, p in zip(model.classes_, proba)}
        return {
            "predicted_label": max(scores, key=scores.get),
            "scores": scores,
            "model_version": version,
            "latency_ms": round(latency_ms, 3),
        }
