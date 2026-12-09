"""ЗАГЛУШКА этапа 0. Владелец: трек C.

Здесь будет Kafka-воркер: читает emails.incoming, классифицирует,
пишет в БД и в emails.scored (docs/team/TASK_C.md, раздел 1).
"""
import time

from .logs import get_logger, log_event


def main() -> None:
    logger = get_logger("worker")
    log_event(logger, "startup", note="stage0 stub, does nothing")
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
