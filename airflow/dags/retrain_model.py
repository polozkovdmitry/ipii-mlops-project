"""Почасовое переобучение классификатора по обратной связи."""

import pendulum
from airflow import DAG
from airflow.decorators import task
from airflow.operators.python import get_current_context


def run_parameters() -> tuple[str, str]:
    context = get_current_context()
    conf = context["dag_run"].conf or {}
    return context["run_id"], "manual" if conf.get("trigger") == "manual" else "schedule"


with DAG(
    dag_id="retrain_model",
    schedule="0 * * * *",
    start_date=pendulum.datetime(2026, 12, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    tags=["mailguard"],
    doc_md="Переобучение по исправлениям пользователей и проверка качества перед активацией.",
) as dag:

    @task.short_circuit
    def check_feedback() -> bool:
        from mailguard_ml import retrain

        return retrain.check_feedback(*run_parameters())

    @task
    def build_dataset() -> dict:
        from mailguard_ml import retrain

        return retrain.build_dataset(*run_parameters())

    @task
    def train_candidate(state: dict) -> int:
        from mailguard_ml import retrain

        return retrain.train_candidate(state)

    @task
    def evaluate_and_promote(state: dict, version: int) -> str:
        from mailguard_ml import retrain

        return retrain.evaluate_and_promote(state, version)

    ready = check_feedback()
    dataset = build_dataset()
    ready >> dataset
    candidate = train_candidate(dataset)
    evaluate_and_promote(dataset, candidate)
