"""Два календарных дня UTC. Письмо относится ко дню получения."""
import os
from datetime import datetime, timedelta, timezone

from airflow import DAG
from airflow.decorators import task

# F1 класса = 2 TP / (число истинных + число предсказанных).
# Для отсутствующего класса F1 = 0. Без разметки качество неизвестно.
UPSERT = """
WITH days(day) AS (VALUES (current_date - 1), (current_date)),
mail AS MATERIALIZED (
    SELECT received_at::date AS day, predicted_label AS pred, true_label AS truth,
           feedback_label, latency_ms, model_version
    FROM v_emails
    WHERE received_at >= current_date - 1 AND received_at < current_date + 1
), per_class AS (
    SELECT day, label,
           count(*) FILTER (WHERE truth = label AND pred = label) AS tp,
           count(*) FILTER (WHERE truth = label) AS actual,
           count(*) FILTER (WHERE pred = label) AS predicted
    FROM mail CROSS JOIN (VALUES ('legit'), ('spam'), ('phishing')) AS classes(label)
    WHERE truth IS NOT NULL
    GROUP BY day, label
), quality AS (
    SELECT day, avg(coalesce(2.0 * tp / nullif(actual + predicted, 0), 0)) AS macro_f1
    FROM per_class GROUP BY day
), stats AS (
    SELECT day, count(*) AS total,
           count(*) FILTER (WHERE pred = 'legit') AS legit,
           count(*) FILTER (WHERE pred = 'spam') AS spam,
           count(*) FILTER (WHERE pred = 'phishing') AS phishing,
           count(feedback_label) AS feedback,
           count(*) FILTER (WHERE feedback_label <> pred) AS corrections,
           count(truth) AS labelled,
           count(*) FILTER (WHERE pred = truth)::float / nullif(count(truth), 0) AS accuracy,
           count(*) FILTER (WHERE truth = 'legit' AND pred IN ('spam','phishing'))::float
               / nullif(count(*) FILTER (WHERE truth = 'legit'), 0) AS fpr,
           count(*) FILTER (WHERE truth = 'phishing' AND pred = truth)::float
               / nullif(count(*) FILTER (WHERE truth = 'phishing'), 0) AS recall,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50,
           percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95,
           array_to_string(array_agg(DISTINCT model_version ORDER BY model_version)
                           FILTER (WHERE model_version IS NOT NULL), ',') AS versions
    FROM mail GROUP BY day
)
INSERT INTO daily_metrics (
    day, n_emails, n_pred_legit, n_pred_spam, n_pred_phishing, n_feedback,
    n_corrections, correction_rate, n_with_truth, accuracy_truth, macro_f1_truth,
    fpr_legit_truth, recall_phishing_truth, p50_latency_ms, p95_latency_ms,
    model_versions_used, updated_at
)
SELECT day, coalesce(total,0), coalesce(legit,0), coalesce(spam,0), coalesce(phishing,0),
       coalesce(feedback,0), coalesce(corrections,0), corrections::float / nullif(total,0),
       coalesce(labelled,0), accuracy, macro_f1, fpr, recall, p50, p95, versions, now()
FROM days LEFT JOIN stats USING (day) LEFT JOIN quality USING (day)
ON CONFLICT (day) DO UPDATE SET
    n_emails = excluded.n_emails, n_pred_legit = excluded.n_pred_legit,
    n_pred_spam = excluded.n_pred_spam, n_pred_phishing = excluded.n_pred_phishing,
    n_feedback = excluded.n_feedback, n_corrections = excluded.n_corrections,
    correction_rate = excluded.correction_rate, n_with_truth = excluded.n_with_truth,
    accuracy_truth = excluded.accuracy_truth, macro_f1_truth = excluded.macro_f1_truth,
    fpr_legit_truth = excluded.fpr_legit_truth, recall_phishing_truth = excluded.recall_phishing_truth,
    p50_latency_ms = excluded.p50_latency_ms, p95_latency_ms = excluded.p95_latency_ms,
    model_versions_used = excluded.model_versions_used, updated_at = excluded.updated_at
"""


with DAG(
    dag_id="daily_metrics",
    schedule="*/10 * * * *",
    start_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    tags=["mailguard"],
    doc_md="Витрина за вчера и сегодня по UTC. Учитывается последняя оценка письма.",
) as dag:
    @task(retries=2, retry_delay=timedelta(minutes=1))
    def refresh():
        from contextlib import closing
        import psycopg2

        with closing(psycopg2.connect(os.environ["APP_DB_DSN"], connect_timeout=10)) as conn:
            with conn, conn.cursor() as cur:
                cur.execute("SET LOCAL TIME ZONE 'UTC'")
                cur.execute(UPSERT)

    refresh()
