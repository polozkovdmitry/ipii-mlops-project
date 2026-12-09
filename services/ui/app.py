"""ЗАГЛУШКА этапа 0. Владелец: трек D. См. docs/team/TASK_D.md."""
import os

import streamlit as st

st.set_page_config(page_title="MailGuard", page_icon="✉️")
st.title("MailGuard")
st.info("Интерфейс в разработке (заглушка этапа 0).")

st.markdown(
    f"""
- [Swagger API]({os.getenv("PUBLIC_API_URL", "http://localhost:8000")}/docs)
- [Grafana]({os.getenv("PUBLIC_GRAFANA_URL", "http://localhost:3000")})
- [Airflow]({os.getenv("PUBLIC_AIRFLOW_URL", "http://localhost:8080")})
"""
)
