"""Проверка, история и общая форма обратной связи."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from html import escape

import streamlit as st

from backend import API, call, event, read

LABELS = {"legit": "Обычное письмо", "spam": "Спам", "phishing": "Фишинг"}
COLORS = {"legit": "#087969", "spam": "#BA620D", "phishing": "#C53955"}
SOURCES = {"ui": "Интерфейс", "api": "API", "simulator": "Симулятор"}
EXAMPLES = {
    "legit": ("alex@example.org", "Weekly team meeting",
              "Hi Mark,\n\nPlease find attached the agenda for the energy trading meeting on Tuesday. "
              "We will review the gas schedules and the Enron budget for next quarter.\n\nThanks,\nAlex"),
    "spam": ("offers@example.org", "Limited time offer! Save 80% today",
             "Special promotion! Buy now and get a free bonus. Lowest prices, huge discounts "
             "and free shipping. Order today! To unsubscribe from future offers, reply REMOVE."),
    "phishing": ("alerts@example.org", "Your account has been limited",
                 "Dear customer,\n\nWe have detected unusual activity on your account. "
                 "Please verify your account information immediately. Your account will remain "
                 "suspended until verification is complete.\n\nAccount Security Team"),
}


def fill_example(label):
    state = st.session_state
    state.sender, state.subject, state.body = EXAMPLES.get(label, ("", "", ""))
    state.pop("result", None)


def feedback(email_id, predicted, current=None):
    st.markdown("**Как вы оцениваете результат?**")
    choices = [("Верно", predicted)] + [("Это " + title.lower(), key) for key, title in LABELS.items()]
    for idx, (col, (title, label)) in enumerate(zip(st.columns(2) + st.columns(2), choices)):
        if col.button(title, key=f"fb-{email_id}-{idx}", use_container_width=True):
            result = call(API + "/feedback", {"email_id": email_id, "correct_label": label, "source": "user"})
            if result is not None:
                event("feedback_submitted", email_id=email_id, correct_label=label)
                st.session_state.saved = (email_id, label)
                st.session_state.feedback_notice = label
                st.rerun()
    saved = st.session_state.get("saved")
    if saved and saved[0] == email_id and (current is None or current == saved[1]):
        st.success(f"Оценка сохранена · {LABELS[saved[1]]}")
    elif current:
        st.caption("Последняя оценка · " + LABELS[current])


def check():
    st.session_state.pop("feedback_notice", None)
    st.title("Проверить письмо")
    st.caption("Модель обучена на английском языке. Введите письмо или выберите пример.")
    left, right = st.columns([1.13, 1], gap="medium")
    with left, st.container(border=True):
        st.markdown("**Примеры писем**")
        for col, key in zip(st.columns([1.6, 1, 1.1]), LABELS):
            col.button(LABELS[key], on_click=fill_example, args=(key,), use_container_width=True)
        sender = st.text_input("Отправитель", key="sender", placeholder="name@example.org")
        subject = st.text_input("Тема", key="subject", placeholder="Тема письма")
        body = st.text_area("Текст", key="body", height=175, placeholder="Вставьте текст письма…")
        submit, clear = st.columns([2, 1])
        clear.button("Очистить", on_click=fill_example, args=(None,), use_container_width=True)
        if submit.button("Проверить письмо", type="primary", use_container_width=True):
            st.session_state.pop("result", None)
            if not body.strip():
                st.warning("Добавьте текст письма.")
            else:
                event("prediction_requested", source="ui")
                with st.spinner("Проверяем письмо…"):
                    data = call(API + "/predict", dict(sender=sender, subject=subject, body=body, source="ui"))
                if data is not None:
                    try:
                        assert_result(data)
                    except (KeyError, ValueError, TypeError):
                        st.error("Сервис вернул неполный результат. Повторите проверку позже.")
                    else:
                        st.session_state.result = ((sender, subject, body), data)
    with right, st.container(border=True):
        st.markdown("**Результат проверки**")
        result = st.session_state.get("result")
        if not result or result[0] != (sender, subject, body):
            st.markdown('<div class="empty"><div>✉</div>Здесь появятся класс письма<br>и оценка уверенности модели.</div>',
                        unsafe_allow_html=True)
            st.caption("Письмо и результат сохранятся в истории. Не вводите пароли и личные данные.")
            return
        data = result[1]
        pred = data["predicted_label"]
        st.markdown(f'<h2 style="color:{COLORS[pred]}">{LABELS[pred]}</h2>', unsafe_allow_html=True)
        for key, title in LABELS.items():
            score = data["scores"][key] * 100
            st.markdown(f'<div class="score">{title}<b>{score:.1f} %</b></div>'
                        f'<div class="track"><div style="width:{score}%;background:{COLORS[key]}"></div></div>',
                        unsafe_allow_html=True)
        st.caption(f'Модель v{data["model_version"]}   ·   Задержка {data["latency_ms"]:.2f} мс')
        st.divider()
        feedback(data["email_id"], pred)


def assert_result(data):
    if (not data["email_id"] or data["predicted_label"] not in LABELS
            or not isinstance(data["model_version"], int) or not data["latency_ms"] >= 0
            or not all(0 <= data["scores"][key] <= 1 for key in LABELS)):
        raise ValueError


def filters(page):
    today = datetime.now(timezone.utc).date()
    dates, source, third = st.columns([1.35, 1, 1])
    period = dates.date_input("Период (UTC)", (today - timedelta(days=2), today),
                              format="DD.MM.YYYY", key=page + "_dates")
    src = source.selectbox("Источник", [None, *SOURCES], format_func=lambda k: SOURCES.get(k, "Все источники"),
                           key=page + "_source")
    if len(period) != 2:
        st.info("Укажите начало и конец периода.")
        st.stop()
    params = dict(start=period[0], end=period[1] + timedelta(days=1))
    where = "received_at >= :start AND received_at < :end"
    if src:
        where += " AND source = :source"
        params["source"] = src
    if page == "history":
        label = third.selectbox("Класс", [None, *LABELS], format_func=lambda k: LABELS.get(k, "Все классы"))
        if label:
            where += " AND predicted_label = :label"
            params["label"] = label
    else:
        versions = read("SELECT version FROM model_versions ORDER BY version DESC")
        version = third.selectbox("Модель", [None] + [v["version"] for v in versions],
                                  format_func=lambda v: "Все версии" if v is None else f"v{v}")
        if version is not None:
            where += " AND model_version = :version"
            params["version"] = version
    return where, params


def history():
    st.title("История")
    if label := st.session_state.pop("feedback_notice", None):
        st.success(f"Оценка сохранена · {LABELS[label]}")
    st.caption("Последние 500 писем по выбранным условиям. Выберите строку, чтобы прочитать письмо и оценить ответ.")
    where, params = filters("history")
    search, corrections = st.columns([2.35, 1])
    term = search.text_input("Поиск по теме", placeholder="Часть темы письма").strip()
    mode = corrections.selectbox("Исправление", ["Все письма", "С исправлением", "Без исправления"])
    if term:
        where += " AND strpos(lower(subject), lower(:term)) > 0"
        params["term"] = term
    if mode != "Все письма":
        where += " AND (feedback_label <> predicted_label) IS " + ("TRUE" if mode == "С исправлением" else "NOT TRUE")
    # Фиксируем верхнюю границу, чтобы новые письма не сдвинули выбранную строку.
    if st.button("Обновить список", icon=":material/refresh:") or "asof" not in st.session_state:
        st.session_state.asof = datetime.now(timezone.utc)
    rows = read(f"""SELECT email_id, received_at, source, subject, sender, predicted_label,
                           confidence, feedback_label, model_version
                    FROM v_emails WHERE {where} AND received_at <= :asof
                    ORDER BY received_at DESC, email_id LIMIT 500""", **params, asof=st.session_state.asof)
    if not rows:
        st.info("Писем по этим условиям пока нет.")
        return
    table = [{"Время (UTC)": r["received_at"].strftime("%d.%m %H:%M:%S"),
              "Тема": r["subject"] or "Без темы", "Отправитель": r["sender"] or "—",
              "Источник": SOURCES[r["source"]], "Прогноз": LABELS.get(r["predicted_label"], "Ожидание"),
              "Уверенность": f'{r["confidence"]:.1%}' if r["confidence"] is not None else "—",
              "Оценка": LABELS.get(r["feedback_label"], "—"),
              "Модель": f'v{r["model_version"]}' if r["model_version"] is not None else "—"} for r in rows]
    ids = "".join(str(r["email_id"]) for r in rows)
    selection = st.dataframe(table, hide_index=True, use_container_width=True,
                             height=min(350, 38 + 35 * len(rows)), on_select="rerun",
                             selection_mode="single-row", key="mail-" + sha256(ids.encode()).hexdigest())
    if selection.selection.rows:
        row = rows[selection.selection.rows[0]]
        email_id = str(row["email_id"])
        detail = read("SELECT subject, sender, body FROM emails WHERE email_id = :id", id=email_id)
        if detail:
            with st.container(border=True):
                mail = detail[0]
                st.markdown(f'<h3>{escape(mail["subject"] or "Без темы")}</h3>', unsafe_allow_html=True)
                st.text(mail["sender"] or "Отправитель не указан")
                st.code(mail["body"], language=None, wrap_lines=True)
                if row["predicted_label"]:
                    st.markdown("Прогноз · **" + LABELS[row["predicted_label"]] + "**")
                    feedback(email_id, row["predicted_label"], row["feedback_label"])
