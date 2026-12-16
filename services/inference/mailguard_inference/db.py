import psycopg
from psycopg.rows import dict_row

from . import config


def connect() -> psycopg.Connection:
    return psycopg.connect(config.DB_DSN, connect_timeout=5, autocommit=True, row_factory=dict_row)


def save(conn, email_id, mail, result):
    """Фиксируем обе записи вместе. При повторе возвращаем исходное предсказание."""
    with conn.transaction():
        conn.execute("""
            INSERT INTO emails (email_id, source, sender, subject, body, sent_at, true_label)
            VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (email_id) DO NOTHING
        """, (email_id, mail.source, mail.sender, mail.subject, mail.body,
              getattr(mail, "sent_at", None), getattr(mail, "true_label", None)))
        scores = result["scores"]
        inserted = conn.execute("""
            INSERT INTO predictions (email_id, model_version, predicted_label,
                                     score_legit, score_spam, score_phishing, latency_ms)
            VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (email_id) DO NOTHING
            RETURNING created_at
        """, (email_id, result["model_version"], result["predicted_label"],
              scores["legit"], scores["spam"], scores["phishing"], result["latency_ms"])).fetchone()
        if inserted:
            return dict(result, source=mail.source, true_label=getattr(mail, "true_label", None),
                        scored_at=inserted["created_at"])
        return conn.execute("""
            SELECT source, true_label, model_version, predicted_label, latency_ms,
                   created_at AS scored_at,
                   json_build_object('legit',score_legit,'spam',score_spam,'phishing',score_phishing) AS scores
            FROM predictions JOIN emails USING (email_id) WHERE email_id=%s
        """, (email_id,)).fetchone()
