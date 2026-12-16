"""Запуск через stdin в контейнере airflow. Все записи идут во временные таблицы."""
import os
import sys
from contextlib import closing
from math import isclose

import psycopg2
from psycopg2.extras import RealDictCursor

sys.path.insert(0, "/opt/airflow/dags")
from daily_metrics import UPSERT


def verify(cur):
    cur.execute("""
        SET LOCAL TIME ZONE 'UTC';
        CREATE TEMP TABLE daily_metrics (LIKE public.daily_metrics INCLUDING ALL);
        CREATE TEMP TABLE v_emails (
            received_at timestamptz, predicted_label text, true_label text,
            feedback_label text, latency_ms real, model_version integer
        );
    """)
    cur.execute(UPSERT)
    cur.execute("SELECT * FROM daily_metrics")
    empty = cur.fetchall()
    assert len(empty) == 2 and all(r["n_emails"] == 0 and r["macro_f1_truth"] is None for r in empty)

    cur.execute("""
        INSERT INTO v_emails VALUES
            (current_date-2, 'spam','legit',NULL,100,1),
            (current_date-1, 'spam',NULL,'spam',4,1),
            (current_date, 'spam','legit','legit',1,2),
            (current_date, 'legit','legit',NULL,2,2),
            (current_date, 'phishing','phishing','phishing',3,10),
            (current_date, 'spam','phishing',NULL,4,10),
            (current_date, 'spam','spam',NULL,5,10),
            (current_date, 'phishing',NULL,'spam',6,10)
    """)
    cur.execute(UPSERT)
    cur.execute(UPSERT)
    cur.execute("SELECT * FROM daily_metrics ORDER BY day")
    yesterday, today = cur.fetchall()
    assert yesterday["n_emails"] == 1 and yesterday["n_corrections"] == 0
    assert yesterday["accuracy_truth"] is None and yesterday["fpr_legit_truth"] is None
    assert yesterday["recall_phishing_truth"] is None and yesterday["macro_f1_truth"] is None
    expected = dict(n_emails=6, n_with_truth=5, n_feedback=3, n_corrections=2,
                    n_pred_legit=1, n_pred_spam=3, n_pred_phishing=2, correction_rate=2/6,
                    fpr_legit_truth=1/2, recall_phishing_truth=1/2, accuracy_truth=3/5,
                    macro_f1_truth=(2/3 + 2/4 + 2/3)/3, p50_latency_ms=3.5, p95_latency_ms=5.75)
    for key, value in expected.items():
        assert isclose(today[key], value, rel_tol=1e-6), (key, today[key], value)
    assert today["model_versions_used"] == "2,10"
    print("OK · пустая витрина, границы UTC, повторный расчёт, классы, качество, задержка и версии")


if __name__ == "__main__":
    with closing(psycopg2.connect(os.environ["APP_DB_DSN"])) as connection:
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            verify(cursor)
