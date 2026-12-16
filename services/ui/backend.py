"""Доступ к сервисам и журналирование без содержимого писем."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import requests
import streamlit as st
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

API = os.getenv("API_URL", "http://api:8000").rstrip("/")
AIRFLOW = os.getenv("AIRFLOW_URL", "http://airflow:8080").rstrip("/")
RUNS = AIRFLOW + "/api/v1/dags/retrain_model/dagRuns"
AUTH = (os.getenv("AIRFLOW_USER", "admin"), os.getenv("AIRFLOW_PASSWORD", "admin"))


def event(name, **fields):
    row = dict(ts=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               service="ui", level="INFO", event=name, **fields)
    line = json.dumps(row, ensure_ascii=False)
    print(line, flush=True)
    try:
        path = Path(os.getenv("LOG_DIR", "/logs"))
        path.mkdir(parents=True, exist_ok=True)
        with (path / "ui.log").open("a", encoding="utf-8") as file:
            file.write(line + "\n")
    except OSError:
        st.warning("Не удалось записать ui.log. Проверьте права на каталог журналов.")


@st.cache_resource
def engine():
    url = make_url(os.environ["APP_DB_DSN"]).set(drivername="postgresql+psycopg")
    return create_engine(url, pool_pre_ping=True, connect_args={
        "connect_timeout": 4,
        "options": "-c default_transaction_read_only=on -c timezone=UTC -c statement_timeout=15000",
    })


def read(sql, **params):
    with engine().connect() as conn:
        return [dict(row) for row in conn.execute(text(sql), params).mappings()]


def call(url, payload=None, *, params=None):
    airflow = url == RUNS
    name = "Airflow" if airflow else "Сервис классификации"
    try:
        response = requests.request("POST" if payload is not None else "GET", url,
                                    auth=AUTH if airflow else None, params=params,
                                    json=payload, timeout=(3, 10))
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError
        return data
    except requests.HTTPError as error:
        status = error.response.status_code
        if status == 404 and url.endswith("/feedback"):
            st.error("Письмо не найдено. Обновите историю.")
        elif status == 422:
            st.error("Проверьте поля письма. Введите непустой текст.")
        elif airflow and status in (401, 403):
            st.error("Airflow отклонил запрос. Проверьте настройки доступа.")
        else:
            st.error(f"{name} вернул ошибку {status}. Повторите попытку позже.")
    except (requests.RequestException, ValueError):
        st.error(f"{name} недоступен или не ответил вовремя. Проверьте подключение и повторите попытку.")
    return None
