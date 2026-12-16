from datetime import datetime, timezone

import streamlit as st

from charts import percent
from backend import RUNS, call, event, read

STATUS = {"active": "🟢 Активна", "archived": "В архиве", "rejected": "Отклонена"}
STATE = {"success": "Завершён", "queued": "В очереди", "running": "В работе", "failed": "Ошибка"}
TRIGGER = {"manual": "Вручную", "scheduled": "По расписанию", "schedule": "По расписанию",
           "baseline": "Базовая"}


def stamp(value):
    if not value:
        return "—"
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return value.astimezone(timezone.utc).strftime("%d.%m.%Y %H:%M:%S")


def models():
    st.title("Модели")
    st.caption("Метрики версий на контрольной выборке. Активную версию сервис загружает из реестра.")
    versions = read("SELECT * FROM model_versions ORDER BY version DESC")
    table = []
    for row in versions:
        test = (row["metrics"] or {}).get("test") or {}
        recall = test.get("recall") or {}
        if row["status"] == "active":
            a, b, c, d = st.columns(4)
            a.metric("Активная модель", f'v{row["version"]}')
            b.metric("Верных ответов", percent(test.get("accuracy")))
            c.metric("Macro-F1", percent(test.get("macro_f1")))
            d.metric("Полнота по фишингу", percent(recall.get("phishing")))
        table.append({"Версия": f'v{row["version"]}', "Статус": STATUS[row["status"]],
                      "Активация (UTC)": stamp(row["activated_at"]), "Запуск": TRIGGER.get(row["trigger"], "—"),
                      "Обучение": row["train_rows"], "Оценки": row["feedback_rows"],
                      "Верных ответов": percent(test.get("accuracy")), "Macro-F1": percent(test.get("macro_f1")),
                      "Полнота по фишингу": percent(recall.get("phishing")), "Примечание": row["note"]})
    if table:
        st.dataframe(table, hide_index=True, use_container_width=True)
    else:
        st.info("Версий пока нет. После запуска API здесь появится базовая модель.")
    st.subheader("Переобучение")
    st.caption("Последние 5 запусков Airflow. Новый кандидат станет активным, если пройдёт проверку качества.")
    action, update = st.columns([2, 1])
    update.button("Обновить статусы", use_container_width=True, icon=":material/refresh:")
    if action.button("Запустить переобучение", type="primary", use_container_width=True):
        result = call(RUNS, {"conf": {"trigger": "manual"}})
        if result is not None:
            event("retrain_requested", run_id=result.get("dag_run_id"))
            st.success("Airflow принял запрос. Обновите статусы через несколько секунд.")
    data = call(RUNS, params={"limit": 5, "order_by": "-execution_date"})
    if data is not None:
        runs = data.get("dag_runs", [])
        if runs:
            st.dataframe([{"Статус": STATE.get(r["state"], "Неизвестен"),
                           "Тип": TRIGGER.get(r.get("run_type"), "Другой"),
                           "Начало (UTC)": stamp(r["start_date"]), "Конец (UTC)": stamp(r["end_date"]),
                           "Идентификатор": r["dag_run_id"]} for r in runs],
                         hide_index=True, use_container_width=True)
        else:
            st.info("Запусков пока нет.")
