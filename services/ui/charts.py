"""Агрегация в PostgreSQL, в браузер попадают только готовые ряды."""
import plotly.graph_objects as go
import streamlit as st

from backend import read
from mail import COLORS, LABELS, filters

BLUE = "#3864C5"
TEAL = COLORS["legit"]
RED = COLORS["phishing"]


def percent(value):
    return "—" if value is None else f"{value:.1%}"


def chart(title, rows, series, *, bars=False, ratio=False, x="bucket"):
    with st.container(border=True):
        st.markdown("**" + title + "**")
        fig = go.Figure()
        for key, name, color in series:
            options = dict(x=[row[x] for row in rows], y=[row[key] for row in rows],
                           name=name, marker_color=color)
            if bars:
                fig.add_bar(**options)
            else:
                fig.add_scatter(**options, mode="lines+markers", line=dict(width=2, color=color), marker_size=5)
        fig.update_layout(height=260, barmode="stack", hovermode="x unified",
                          margin=dict(l=42, r=12, t=12, b=36), showlegend=len(series) > 1,
                          legend=dict(orientation="h", x=0, y=-0.2), font_color="#40586B",
                          xaxis=dict(automargin=True),
                          yaxis=dict(automargin=True, rangemode="tozero", tickformat=".0%" if ratio else None,
                                     gridcolor="#E2EBEF"))
        if x == "bin":
            fig.update_xaxes(type="category", tickangle=-35)
        else:
            fig.update_xaxes(tickformat="%d.%m<br>%H:%M", hoverformat="%d.%m.%Y %H:%M")
        st.plotly_chart(fig, theme=None, use_container_width=True, config={"displayModeBar": False})


def analytics():
    st.title("Аналитика")
    st.caption("Письма сгруппированы по времени получения. Качество рассчитано по истинным меткам симулятора.")
    where, params = filters("analytics")
    days = (params["end"] - params["start"]).days
    unit = "day" if days > 14 else "hour"
    rows = read(f"""
        SELECT date_trunc('{unit}', received_at) AS bucket, count(*) AS total,
               count(*) FILTER (WHERE predicted_label='legit') AS legit,
               count(*) FILTER (WHERE predicted_label='spam') AS spam,
               count(*) FILTER (WHERE predicted_label='phishing') AS phishing,
               count(*) FILTER (WHERE feedback_label <> predicted_label)::float / count(*) AS rate,
               count(*) FILTER (WHERE true_label='legit') AS normal,
               count(*) FILTER (WHERE true_label='legit' AND predicted_label IN ('spam','phishing')) AS fp,
               count(*) FILTER (WHERE true_label='phishing') AS threats,
               count(*) FILTER (WHERE true_label='phishing' AND predicted_label='phishing') AS caught,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95
        FROM v_emails WHERE {where} GROUP BY 1 ORDER BY 1
    """, **params)
    if not rows:
        st.info("За этот период писем нет. Попробуйте изменить фильтры.")
    else:
        for row in rows:
            row["fpr"] = row["fp"] / row["normal"] if row["normal"] else None
            row["recall"] = row["caught"] / row["threats"] if row["threats"] else None

        def total(key):
            return sum(r[key] for r in rows)

        def rate(num, den):
            return percent(total(num) / total(den) if total(den) else None)

        for col, (name, value) in zip(st.columns(4), [
            ("Всего писем", total("total")), ("Заблокировано угроз", total("spam") + total("phishing")),
            ("Ложная блокировка", rate("fp", "normal")), ("Поймано фишинга", rate("caught", "threats")),
        ]):
            col.metric(name, value)
        st.caption("Группировка по " + ("дням" if unit == "day" else "часам") + " · UTC")
        chart("Объём писем по классам", rows, [(k, v, COLORS[k]) for k, v in LABELS.items()], bars=True)
        a, b = st.columns(2)
        with a:
            if total("normal") + total("threats"):
                chart("Качество фильтрации", rows, [("fpr", "Ложная блокировка", RED),
                                                    ("recall", "Поймано фишинга", TEAL)], ratio=True)
            else:
                st.info("Для расчёта FPR и полноты нужны обычные или фишинговые письма с истинными метками.")
            chart("Доля исправлений", rows, [("rate", "Исправлено", BLUE)], bars=True, ratio=True)
        with b:
            chart("Задержка, мс", rows, [("p50", "Медиана", TEAL), ("p95", "95-й процентиль", BLUE)])
            hist = read(f"""SELECT least(9, floor(confidence::float * 10)::int) AS bucket, count(*) AS n
                             FROM v_emails WHERE {where} AND confidence IS NOT NULL GROUP BY 1""", **params)
            counts = {r["bucket"]: r["n"] for r in hist}
            bins = [{"bin": f"{i*10}–{i*10+10}%", "n": counts.get(i, 0)} for i in range(10)]
            chart("Уверенность модели", bins, [("n", "Писем", TEAL)], x="bin", bars=True)
    st.subheader("Суточная витрина")
    if "source" in params or "version" in params:
        st.caption("Сбросьте фильтры источника и модели. Витрина содержит только общие итоги дня.")
        return
    daily = read("""SELECT * FROM daily_metrics WHERE day >= :start AND day < :end ORDER BY day DESC""", **params)
    if daily:
        st.caption("Пересчёт каждые 10 минут · последнее обновление " +
                   max(d["updated_at"] for d in daily).strftime("%d.%m %H:%M UTC"))
        st.dataframe([{"Дата": d["day"], "Писем": d["n_emails"], "Размечено": d["n_with_truth"],
                       "Исправлено": percent(d["correction_rate"]), "Верных ответов": percent(d["accuracy_truth"]),
                       "Macro-F1": percent(d["macro_f1_truth"]), "FPR": percent(d["fpr_legit_truth"]),
                       "Поймано фишинга": percent(d["recall_phishing_truth"]),
                       "Версии": d["model_versions_used"] or "—"} for d in daily],
                     use_container_width=True, hide_index=True)
    else:
        st.caption("Витрина за выбранный период пока не заполнена.")
