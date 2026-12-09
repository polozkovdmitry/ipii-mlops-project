"""JSON Lines логирование в stdout и /logs/<service>.log (CONTRACTS.md, раздел 13)."""
import json
import logging
import os
import sys
from datetime import datetime, timezone

from . import config


class _JsonFormatter(logging.Formatter):
    def __init__(self, service: str):
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "level": record.levelname,
            "service": self.service,
            "event": record.getMessage(),
        }
        payload.update(getattr(record, "fields", {}))
        return json.dumps(payload, ensure_ascii=False, default=str)


def get_logger(service: str = config.SERVICE_NAME) -> logging.Logger:
    logger = logging.getLogger(f"mailguard.{service}")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    logger.propagate = False
    formatter = _JsonFormatter(service)

    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(formatter)
    logger.addHandler(stream)

    os.makedirs(config.LOG_DIR, exist_ok=True)
    file_handler = logging.FileHandler(os.path.join(config.LOG_DIR, f"{service}.log"), encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    return logger


def log_event(logger: logging.Logger, event: str, level: int = logging.INFO, **fields) -> None:
    logger.log(level, event, extra={"fields": fields})
