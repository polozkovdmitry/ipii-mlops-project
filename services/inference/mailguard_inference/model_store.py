"""Загрузка активной модели (CONTRACTS.md, раздел 8).

ЗАГЛУШКА этапа 0: модель загружается при старте и по POST /model/reload.
Фоновую проверку раз в MODEL_POLL_SEC (горячую замену) добавляет трек C.
"""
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
        self._model = None
        self.version: int | None = None

    def ensure_baseline_registered(self) -> None:
        """Если активной модели нет — регистрирует v1 из models/v1/meta.json."""
        with db.connect() as conn:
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

    def refresh(self) -> bool:
        """Загружает активную версию, если она сменилась. True — если модель была заменена."""
        with db.connect() as conn:
            row = conn.execute("SELECT version, path FROM model_versions WHERE status = 'active'").fetchone()
        if row is None:
            raise RuntimeError("В model_versions нет активной модели")
        if row["version"] == self.version:
            return False
        try:
            model = joblib.load(Path(config.MODELS_DIR) / row["path"])
        except Exception as exc:  # остаёмся на старой модели
            log_event(self._logger, "model_reload_failed", logging.ERROR, model_version=row["version"], error=str(exc))
            if self._model is None:
                raise
            return False
        with self._lock:
            self._model, self.version = model, row["version"]
        log_event(self._logger, "model_loaded", model_version=row["version"], path=row["path"])
        return True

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
