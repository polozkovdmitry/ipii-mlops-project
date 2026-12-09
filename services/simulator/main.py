"""ЗАГЛУШКА этапа 0. Владелец: трек C.

Здесь будет симулятор почты (stream.csv.gz → emails.incoming) и бот обратной связи
(emails.scored → POST /feedback). См. docs/team/TASK_C.md, раздел 2.
"""
import json
import os
import time
from datetime import datetime, timezone


def log(event: str, **fields) -> None:
    line = json.dumps(
        {"ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "level": "INFO",
         "service": "simulator", "event": event, **fields},
        ensure_ascii=False,
    )
    print(line, flush=True)
    log_dir = os.getenv("LOG_DIR", "/logs")
    os.makedirs(log_dir, exist_ok=True)
    with open(os.path.join(log_dir, "simulator.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


if __name__ == "__main__":
    log("startup", note="stage0 stub, does nothing")
    while True:
        time.sleep(3600)
