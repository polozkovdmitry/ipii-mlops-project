-- Схема базы приложения mailguard. Источник: CONTRACTS.md, раздел 7.
-- Выполняется только при первом создании тома. После изменений: docker compose down -v

CREATE TABLE emails (
    email_id    UUID PRIMARY KEY,
    source      TEXT NOT NULL CHECK (source IN ('simulator', 'ui', 'api')),
    sender      TEXT,
    subject     TEXT,
    body        TEXT NOT NULL,
    true_label  TEXT CHECK (true_label IN ('legit', 'spam', 'phishing')),
    sent_at     TIMESTAMPTZ,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX emails_received_at_idx ON emails (received_at);

CREATE TABLE predictions (
    email_id        UUID PRIMARY KEY REFERENCES emails(email_id),
    model_version   INT  NOT NULL,
    predicted_label TEXT NOT NULL CHECK (predicted_label IN ('legit', 'spam', 'phishing')),
    score_legit     REAL NOT NULL,
    score_spam      REAL NOT NULL,
    score_phishing  REAL NOT NULL,
    latency_ms      REAL NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX predictions_created_at_idx ON predictions (created_at);

CREATE TABLE feedback (
    feedback_id   BIGSERIAL PRIMARY KEY,
    email_id      UUID NOT NULL REFERENCES emails(email_id),
    correct_label TEXT NOT NULL CHECK (correct_label IN ('legit', 'spam', 'phishing')),
    source        TEXT NOT NULL CHECK (source IN ('user', 'simulated')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX feedback_email_idx ON feedback (email_id, created_at DESC);
CREATE INDEX feedback_created_at_idx ON feedback (created_at);

CREATE TABLE model_versions (
    version       INT PRIMARY KEY,
    path          TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('active', 'archived', 'rejected')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    activated_at  TIMESTAMPTZ,
    train_rows    INT,
    feedback_rows INT,
    metrics       JSONB,
    trigger       TEXT,
    note          TEXT
);
CREATE UNIQUE INDEX model_versions_one_active ON model_versions ((status)) WHERE status = 'active';

CREATE TABLE daily_metrics (
    day                   DATE PRIMARY KEY,
    n_emails              INT  NOT NULL,
    n_pred_legit          INT  NOT NULL,
    n_pred_spam           INT  NOT NULL,
    n_pred_phishing       INT  NOT NULL,
    n_feedback            INT  NOT NULL,
    n_corrections         INT  NOT NULL,
    correction_rate       REAL,
    n_with_truth          INT  NOT NULL,
    accuracy_truth        REAL,
    macro_f1_truth        REAL,
    fpr_legit_truth       REAL,
    recall_phishing_truth REAL,
    p50_latency_ms        REAL,
    p95_latency_ms        REAL,
    model_versions_used   TEXT,
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE VIEW v_emails AS
SELECT e.email_id, e.source, e.sender, e.subject, e.body, e.true_label, e.sent_at, e.received_at,
       p.model_version, p.predicted_label,
       p.score_legit, p.score_spam, p.score_phishing,
       GREATEST(p.score_legit, p.score_spam, p.score_phishing) AS confidence,
       p.latency_ms, p.created_at AS predicted_at,
       f.correct_label AS feedback_label, f.source AS feedback_source, f.created_at AS feedback_at
FROM emails e
LEFT JOIN predictions p ON p.email_id = e.email_id
LEFT JOIN LATERAL (
    SELECT correct_label, source, created_at
    FROM feedback fb WHERE fb.email_id = e.email_id
    ORDER BY created_at DESC LIMIT 1
) f ON true;
