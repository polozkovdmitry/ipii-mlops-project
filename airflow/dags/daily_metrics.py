"""ЗАГЛУШКА этапа 0. Владелец: трек D.

Заменить реализацией по docs/team/TASK_D.md. dag_id менять нельзя
(CONTRACTS.md, раздел 11).
"""
from datetime import datetime

from airflow import DAG
from airflow.operators.empty import EmptyOperator

with DAG(
    dag_id="daily_metrics",
    schedule="*/10 * * * *",
    start_date=datetime(2026, 12, 1),
    catchup=False,
    max_active_runs=1,
    tags=["mailguard", "stub"],
    doc_md="Пересчёт витрины daily_metrics за сегодня и вчера (пока заглушка).",
) as dag:
    EmptyOperator(task_id="stub")
