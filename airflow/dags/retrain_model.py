"""ЗАГЛУШКА этапа 0. Владелец: трек B.

Заменить реализацией по docs/team/TASK_B.md. dag_id и расписание менять нельзя
(CONTRACTS.md, раздел 11): на них завязана кнопка переобучения в UI.
"""
from datetime import datetime

from airflow import DAG
from airflow.operators.empty import EmptyOperator

with DAG(
    dag_id="retrain_model",
    schedule="0 * * * *",
    start_date=datetime(2026, 12, 1),
    catchup=False,
    max_active_runs=1,
    tags=["mailguard", "stub"],
    doc_md="Переобучение модели по обратной связи пользователей (пока заглушка).",
) as dag:
    EmptyOperator(task_id="stub")
