"""Общая навигация и оформление страниц."""
import os

import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

PAGES = [
    ("app.py", "Проверить письмо", "mark_email_read"),
    ("pages/history.py", "История", "inbox"),
    ("pages/analytics.py", "Аналитика", "monitoring"),
    ("pages/models.py", "Модели", "layers"),
]


def render(view):
    st.set_page_config(page_title="MailGuard", page_icon=":material/mark_email_read:", layout="wide")
    if view.__name__ != "history":
        st.session_state.pop("asof", None)
    st.markdown("""
    <style>
    [data-testid=stDecoration] {display:none}
    [data-testid=stMainBlockContainer] {max-width:1260px;padding-top:3rem;padding-bottom:3rem}
    [data-testid=stSidebar] {border-right:1px solid #e2eceb}
    [data-testid=stSidebarUserContent] {padding-top:2rem}
    [data-testid=stMetric] {background:#f2f7f7;border-radius:12px;padding:14px 18px}
    [data-testid=stVerticalBlockBorderWrapper] {border-color:#dbe5e8;border-radius:15px}
    h1 {letter-spacing:-.04em;font-size:2.1rem}
    h2 {letter-spacing:-.03em}
    .brand {display:flex;align-items:center;gap:12px;font-size:1.55rem;font-weight:750;letter-spacing:-.04em;margin-bottom:16px}
    .brand svg {width:39px;height:39px}
    .empty {text-align:center;padding:80px 8px;color:#516c7c;background:#f4f8f8;border-radius:12px}
    .empty div {font-size:52px;color:#087969}
    .score {display:flex;justify-content:space-between;font-size:15px}
    .track,.track div {height:9px;border-radius:9px}
    .track {background:#edf1f4;margin-top:6px;margin-bottom:4px}
    </style>""", unsafe_allow_html=True)

    with st.sidebar:
        st.markdown("""<div class="brand"><svg viewBox="0 0 40 40" fill="none">
          <rect width="40" height="40" rx="12" fill="#087969"/>
          <path d="M8 13h24v13H8z M8 13l12 9 12-9" stroke="white" stroke-width="2" stroke-linejoin="round"/>
          <circle cx="29" cy="27" r="8" fill="#11413E"/>
          <path d="M25 27l3 3 5-6" stroke="white" stroke-width="2"/></svg>MailGuard</div>""", unsafe_allow_html=True)
        for path, name, icon in PAGES:
            st.page_link(path, label=name, icon=f":material/{icon}:")
        st.divider()
        st.caption("СЕРВИСЫ")
        grafana = os.getenv("PUBLIC_GRAFANA_URL", "http://localhost:3000").rstrip("/")
        st.page_link(os.getenv("PUBLIC_API_URL", "http://localhost:8000").rstrip("/") + "/docs",
                     label="Swagger API", icon=":material/code:")
        st.page_link(grafana + "/d/mg-business/mailguard-e28094-biznes", label="Grafana · Бизнес", icon=":material/query_stats:")
        st.page_link(grafana + "/d/mg-tech/mailguard-e28094-tehnicheskij", label="Grafana · Система", icon=":material/speed:")
        st.page_link(os.getenv("PUBLIC_AIRFLOW_URL", "http://localhost:8080"),
                     label="Airflow", icon=":material/account_tree:")
    try:
        view()
    except SQLAlchemyError:
        st.error("Не удалось получить данные из PostgreSQL. Проверьте доступность базы и повторите запрос.")
