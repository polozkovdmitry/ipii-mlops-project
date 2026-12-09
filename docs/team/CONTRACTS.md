# Контракты MailGuard — версия v1

> Единственный источник правды о том, как части системы общаются между собой.
> Меняет только A. Любое изменение — новая версия документа и запись в разделе «История».
> Если в вашей части нужно отойти от контракта — напишите A **до** того, как отходить.

---

## 0. Общие правила

- **Python 3.11** во всех образах.
- Кодировка UTF-8, переводы строк LF (в репозитории есть `.gitattributes`).
- Время — UTC. В JSON — строка ISO-8601 с `Z` (`2026-12-10T14:03:22Z`), в БД — `TIMESTAMPTZ`.
- Идентификатор письма `email_id` — UUID v4 строкой. Его создаёт тот, кто первым создаёт письмо: симулятор или API.
- Язык: всё, что видит человек — на русском; код, имена таблиц и полей, ключи логов — на английском.
- Тексты писем в датасетах на английском. Модель работает с английским текстом, это ограничение отмечено в README.

## 1. Классы

| Код (везде в данных, БД, API) | Как показывать в UI и Grafana |
|---|---|
| `legit` | Обычное письмо |
| `spam` | Спам |
| `phishing` | Фишинг |

Порядок вероятностей всегда берётся из `model.classes_`; на фиксированный порядок полагаться нельзя.

## 2. Структура репозитория и владельцы

```
.
├── docker-compose.yml           A
├── .env                         A   (коммитится в репозиторий, только демо-значения)
├── .gitignore, .gitattributes   A
├── README.md                    A
├── requirements/ml.txt          A   общие закреплённые версии ML-библиотек
├── db/init/                     A   SQL-схема, выполняется при первом создании тома БД
├── docs/                        A   схема архитектуры, one-pager, docs/team/
├── scripts/                     A   smoke-тест
├── airflow/
│   ├── Dockerfile               A
│   └── dags/
│       ├── retrain_model.py     B
│       └── daily_metrics.py     D
├── ml/                          B   подготовка данных, обучение, пакет mailguard_ml
│   └── data/                    B   train.csv.gz, test.csv.gz, stream.csv.gz
├── models/
│   └── v1/                      B   базовая модель (коммитится); v2, v3… создаются при работе и в git не попадают
├── services/
│   ├── inference/               C   api + worker (один образ)
│   ├── simulator/               C   симулятор почты + бот обратной связи
│   └── ui/                      D   Streamlit
├── grafana/                     D   provisioning: источник данных и дашборды
├── tools/loadtest/              C   нагрузочный тест
└── logs/                        —   создаётся при работе, в git не попадает
```

## 3. Сервисы, порты, доступы

| Сервис (имя в compose) | Внутренний адрес | Порт на хосте | Доступ | Владелец |
|---|---|---|---|---|
| `postgres` | `postgres:5432` | 5433 | `mailguard` / `mailguard` | A |
| `kafka` | `kafka:9092` | 29092 | — | A |
| `kafka-init` | одноразовый, создаёт топики | — | — | A |
| `init-dirs` | одноразовый, даёт права на запись в `./models` и `./logs` (нужно на Linux) | — | — | A |
| `airflow` | `http://airflow:8080` | 8080 | `admin` / `admin` | A (образ), B и D (DAG-и) |
| `api` | `http://api:8000` | 8000 | Swagger: `/docs` | C |
| `worker` | — | — | — | C |
| `simulator` | — | — | — | C |
| `ui` | `http://ui:8501` | 8501 | — | D |
| `grafana` | `http://grafana:3000` | 3000 | анонимный просмотр; `admin` / `admin` | D (дашборды), A (сервис) |
| `kafka-ui` | — | 8090 | только с профилем `debug` | A |

Postgres на хосте — порт **5433**, чтобы не конфликтовать с локально установленным Postgres.

## 4. Переменные окружения (`.env`)

Каждый сервис получает нужные ему переменные из `.env` через compose. Значения ниже — по умолчанию.

```dotenv
# БД
POSTGRES_USER=mailguard
POSTGRES_PASSWORD=mailguard
POSTGRES_DB=mailguard
APP_DB_DSN=postgresql://mailguard:mailguard@postgres:5432/mailguard

# Kafka
KAFKA_BOOTSTRAP=kafka:9092
TOPIC_INCOMING=emails.incoming
TOPIC_SCORED=emails.scored

# Модель
MODELS_DIR=/models
MODEL_POLL_SEC=30

# Сервисы (адреса внутри docker-сети)
API_URL=http://api:8000
LOG_DIR=/logs

# Адреса для ссылок в браузере (UI показывает их пользователю)
PUBLIC_API_URL=http://localhost:8000
PUBLIC_GRAFANA_URL=http://localhost:3000
PUBLIC_AIRFLOW_URL=http://localhost:8080

# Симулятор
SIM_ENABLED=true
SIM_RATE_PER_SEC=2
SIM_FEEDBACK_RATE=0.5
STREAM_DATA_PATH=/data/stream.csv.gz

# Airflow
AIRFLOW_URL=http://airflow:8080
AIRFLOW_USER=admin
AIRFLOW_PASSWORD=admin
RETRAIN_MIN_NEW_FEEDBACK=50
```

## 5. Тома и пути внутри контейнеров

| Папка в репозитории | Путь в контейнере | Где смонтирована | Режим |
|---|---|---|---|
| `./models` | `/models` | airflow (rw), api (ro), worker (ro) | |
| `./ml` | `/opt/mailguard/ml` (+ в `PYTHONPATH`) | airflow | ro |
| `./ml/data` | `/data` | simulator | ro |
| `./logs` | `/logs` | все сервисы на Python | rw |
| `./airflow/dags` | `/opt/airflow/dags` | airflow | ro |

## 6. Kafka

- Образ `apache/kafka:3.9.0`, один узел в режиме KRaft (без ZooKeeper). Образы Bitnami **не используем**: они больше не публикуются бесплатно.
- Python-клиент: **`confluent-kafka`**.
- Топики создаёт `kafka-init`, автосоздание отключено.

| Топик | Партиций | Ключ | Кто пишет | Кто читает (consumer group) |
|---|---|---|---|---|
| `emails.incoming` | 3 | `email_id` | simulator | worker (`inference-worker`) |
| `emails.scored` | 3 | `email_id` | worker | simulator, бот обратной связи (`simulator-feedback`) |

Значение сообщения — JSON в UTF-8.

**`emails.incoming`**
```json
{
  "email_id": "8f6c1c1e-2b7a-4c1e-9d55-0a7f2e1b9c11",
  "source": "simulator",
  "sender": "alerts@paypa1-security.com",
  "subject": "Your account has been limited",
  "body": "Dear customer, ...",
  "sent_at": "2026-12-10T14:03:22Z",
  "true_label": "phishing"
}
```
`true_label` — истинная метка. Заполняется **только** симулятором, нужна только для оценки качества. Модель её не видит. Для писем не из симулятора — `null`.

**`emails.scored`**
```json
{
  "email_id": "8f6c1c1e-2b7a-4c1e-9d55-0a7f2e1b9c11",
  "source": "simulator",
  "predicted_label": "spam",
  "scores": {"legit": 0.10, "spam": 0.55, "phishing": 0.35},
  "model_version": 2,
  "latency_ms": 6.8,
  "scored_at": "2026-12-10T14:03:22Z",
  "true_label": "phishing"
}
```
`true_label` передаётся без изменений из входящего сообщения: по нему бот обратной связи решает, «пожаловаться» ли на ошибку.

## 7. База данных

Postgres 16. Один сервер, две базы: `mailguard` (приложение) и `airflow` (служебная база Airflow). Схема — `db/init/01_schema.sql`.

> ⚠️ Скрипты из `db/init/` выполняются **только при первом создании тома**. После изменения схемы: `docker compose down -v && docker compose up`.

```sql
CREATE TABLE emails (
    email_id    UUID PRIMARY KEY,
    source      TEXT NOT NULL CHECK (source IN ('simulator', 'ui', 'api')),
    sender      TEXT,
    subject     TEXT,
    body        TEXT NOT NULL,
    true_label  TEXT CHECK (true_label IN ('legit', 'spam', 'phishing')),  -- только симулятор
    sent_at     TIMESTAMPTZ,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE predictions (
    email_id        UUID PRIMARY KEY REFERENCES emails(email_id),  -- одно предсказание на письмо
    model_version   INT  NOT NULL,
    predicted_label TEXT NOT NULL CHECK (predicted_label IN ('legit', 'spam', 'phishing')),
    score_legit     REAL NOT NULL,
    score_spam      REAL NOT NULL,
    score_phishing  REAL NOT NULL,
    latency_ms      REAL NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE feedback (
    feedback_id   BIGSERIAL PRIMARY KEY,
    email_id      UUID NOT NULL REFERENCES emails(email_id),
    correct_label TEXT NOT NULL CHECK (correct_label IN ('legit', 'spam', 'phishing')),
    source        TEXT NOT NULL CHECK (source IN ('user', 'simulated')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX feedback_email_idx ON feedback (email_id, created_at DESC);

CREATE TABLE model_versions (
    version       INT PRIMARY KEY,
    path          TEXT NOT NULL,          -- относительно MODELS_DIR, например 'v3/model.joblib'
    status        TEXT NOT NULL CHECK (status IN ('active', 'archived', 'rejected')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    activated_at  TIMESTAMPTZ,
    train_rows    INT,
    feedback_rows INT,
    metrics       JSONB,                  -- копия поля "metrics" из meta.json
    trigger       TEXT,                   -- 'baseline' | 'schedule' | 'manual'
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
    n_corrections         INT  NOT NULL,   -- писем, где метка из feedback ≠ предсказанию
    correction_rate       REAL,            -- n_corrections / n_emails
    n_with_truth          INT  NOT NULL,   -- писем с true_label
    accuracy_truth        REAL,
    macro_f1_truth        REAL,
    fpr_legit_truth       REAL,            -- см. раздел 10
    recall_phishing_truth REAL,
    p50_latency_ms        REAL,
    p95_latency_ms        REAL,
    model_versions_used   TEXT,            -- например '2,3'
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Удобное представление для UI, Grafana и витрины: письмо + предсказание + последняя метка из feedback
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
```

**Правила записи**
- `emails` и `predictions` пишет только C (api и worker). Повторная доставка из Kafka не должна падать: `INSERT ... ON CONFLICT (email_id) DO NOTHING`.
- `feedback` пишет только api (`POST /feedback`).
- `model_versions` пишут api/worker (регистрация базовой модели) и DAG `retrain_model`.
- `daily_metrics` пишет только DAG `daily_metrics` (upsert по `day`).
- UI и Grafana — только чтение (кроме действий через API и Airflow).

## 8. Модель

**Артефакт:** `models/v<N>/model.joblib` + `models/v<N>/meta.json`.

**Формат модели:** `sklearn.pipeline.Pipeline` только из стандартных компонентов scikit-learn (например `TfidfVectorizer` → `LogisticRegression`). **Без своих классов, функций и lambda внутри пайплайна** — иначе модель не загрузится в другом сервисе.

**Вход модели — одна строка:**
```python
def make_text(subject: str | None, body: str | None) -> str:
    return f"{subject or ''}\n\n{body or ''}"
```
Эту функцию копируют дословно все, кто готовит вход для модели (B при обучении, C при инференсе). Вся остальная обработка текста — внутри пайплайна (параметры `TfidfVectorizer`).

**Использование:**
```python
model = joblib.load(f"{MODELS_DIR}/{path}")
proba = model.predict_proba([make_text(subject, body)])[0]
scores = dict(zip(model.classes_, proba))        # {'legit': .., 'phishing': .., 'spam': ..}
predicted_label = max(scores, key=scores.get)
```

**Версии библиотек:** все образы, которые обучают или загружают модель (airflow, api, worker), ставят `requirements/ml.txt`:
```
scikit-learn==1.5.2
scipy==1.14.1
numpy==1.26.4
pandas==2.1.4
joblib==1.4.2
threadpoolctl==3.5.0
```
(numpy и pandas совпадают с constraints Airflow 2.10.5 — их менять нельзя.)

**`meta.json`:**
```json
{
  "version": 3,
  "created_at": "2026-12-12T10:00:00Z",
  "classes": ["legit", "phishing", "spam"],
  "sklearn_version": "1.5.2",
  "train_rows": 24000,
  "feedback_rows": 340,
  "trigger": "schedule",
  "metrics": {
    "test": {
      "accuracy": 0.95, "macro_f1": 0.93,
      "precision": {"legit": 0.97, "spam": 0.95, "phishing": 0.85},
      "recall":    {"legit": 0.98, "spam": 0.94, "phishing": 0.80}
    },
    "feedback_holdout": null
  }
}
```

**Активная модель** — строка в `model_versions` со `status = 'active'` (всегда ровно одна).

Активация версии `N` (так же делается откат):
```sql
BEGIN;
UPDATE model_versions SET status = 'archived' WHERE status = 'active';
UPDATE model_versions SET status = 'active', activated_at = now() WHERE version = :N;
COMMIT;
```

**Первый запуск:** если в `model_versions` нет активной модели, api и worker при старте регистрируют `v1` из `models/v1/meta.json` (`INSERT ... ON CONFLICT (version) DO NOTHING`, `status='active'`, `trigger='baseline'`).

**Горячая замена:** api и worker раз в `MODEL_POLL_SEC` секунд проверяют активную версию в `model_versions`. Если она изменилась — загружают новую модель и подменяют её без остановки. Если загрузка упала — продолжают работать на старой и пишут ошибку в лог.

## 9. HTTP API (сервис `api`, владелец C)

Swagger — `http://localhost:8000/docs`. Ошибки валидации — 422 (стандарт FastAPI).

**`GET /health`** → `200 {"status": "ok", "model_version": 3}`

**`POST /predict`** — классифицировать письмо синхронно. Письмо и предсказание сохраняются в БД.
```json
// запрос
{"subject": "Win a prize", "body": "Click here ...", "sender": "x@y.com", "source": "ui"}
// ответ 200
{"email_id": "…uuid…", "predicted_label": "spam",
 "scores": {"legit": 0.05, "spam": 0.85, "phishing": 0.10},
 "model_version": 3, "latency_ms": 7.4}
```
`body` обязателен и не пуст; `subject` и `sender` — необязательны; `source` — `ui` или `api` (по умолчанию `api`).

**`POST /feedback`** — сообщить правильный класс.
```json
// запрос
{"email_id": "…uuid…", "correct_label": "legit", "source": "user"}
// ответ 201
{"feedback_id": 123}
```
`source` — `user` (по умолчанию) или `simulated` (бот). Неизвестный `email_id` → 404.

**`GET /model`** → активная модель:
```json
{"version": 3, "path": "v3/model.joblib", "activated_at": "…", "metrics": {…}}
```

**`POST /model/reload`** — проверить активную версию немедленно, не дожидаясь `MODEL_POLL_SEC`. Ответ — как у `GET /model`.

## 10. Метрики (единые определения)

- **feedback_label** — последняя метка из `feedback` (то, что сообщил пользователь).
- **true_label** — истинная метка; есть только у писем из симулятора.

| Метрика | Определение |
|---|---|
| Объём | число писем за период |
| Распределение классов | доля `predicted_label` каждого класса |
| Уверенность | `confidence` = максимальный из трёх scores |
| Задержка | p50 / p95 `latency_ms` |
| Доля исправлений | писем, где `feedback_label` ≠ `predicted_label`, / все письма |
| **Ложная блокировка (FPR)** | среди писем с `true_label = 'legit'` — доля с `predicted_label` ∈ {spam, phishing}. Главная бизнес-метрика: заблокированное нормальное письмо стоит дороже всего |
| **Пойманный фишинг (recall)** | среди писем с `true_label = 'phishing'` — доля с `predicted_label = 'phishing'` |
| Онлайн-качество | accuracy и macro-F1 по письмам с `true_label` |
| Заблокировано угроз | число писем с `predicted_label` ∈ {spam, phishing} |

**Переобучение использует только `feedback`**, а не `true_label`: так же было бы в реальной жизни.

## 11. Airflow

- Образ: `apache/airflow:2.10.5-python3.11` + `requirements/ml.txt`. Один контейнер: scheduler и webserver вместе, LocalExecutor, метаданные в базе `airflow` того же Postgres.
- DAG-и не ставятся на паузу при создании (`AIRFLOW__CORE__DAGS_ARE_PAUSED_AT_CREATION=false`), примеры DAG-ов отключены.
- Код B подключается как `import mailguard_ml` (папка `ml/` смонтирована, `PYTHONPATH` настроен).
- Подключение к базе приложения — через переменную `APP_DB_DSN` (без Airflow Connections). В образе уже есть `psycopg2` и `SQLAlchemy 1.4`.
- REST API включён с basic auth.

| DAG id | Владелец | Расписание | Что делает |
|---|---|---|---|
| `retrain_model` | B | `0 * * * *` (каждый час), `catchup=False`, `max_active_runs=1` | переобучение по feedback (подробно — TASK_B) |
| `daily_metrics` | D | `*/10 * * * *`, `catchup=False` | пересчитывает `daily_metrics` за сегодня и вчера (upsert) |

Ручной запуск переобучения (кнопка в UI):
```
POST http://airflow:8080/api/v1/dags/retrain_model/dagRuns
Basic auth: admin / admin
{"conf": {"trigger": "manual"}}
```

## 12. Файлы данных (владелец B)

`ml/data/{train,test,stream}.csv.gz` — CSV в gzip, UTF-8, с заголовком:

| Колонка | Тип | Описание |
|---|---|---|
| `sample_id` | str | уникальный id строки |
| `source_dataset` | str | откуда строка: `enron`, `nazario` и т. п. |
| `sender` | str, может быть пустым | |
| `subject` | str, может быть пустым | |
| `body` | str | |
| `label` | str | `legit` / `spam` / `phishing` |

- `train` — обучение базовой модели.
- `test` — фиксированный набор для сравнения версий модели. Никогда не меняется и не попадает в обучение.
- `stream` — что симулятор отправляет в Kafka, **строго по порядку строк** (доля фишинга растёт к концу — см. TASK_B, «Сценарий дрейфа»). Дойдя до конца, симулятор начинает сначала.

Суммарный размер `ml/data` — не больше 50 МБ.

## 13. Логирование

- Каждый Python-сервис пишет логи в stdout **и** в файл `/logs/<service>.log` в формате JSON Lines:
```json
{"ts": "2026-12-10T14:03:22Z", "level": "INFO", "service": "worker", "event": "email_scored", "email_id": "…", "model_version": 2, "latency_ms": 6.8}
```
- Обязательные события:

| Сервис | События |
|---|---|
| api | `startup`, `model_loaded`, `model_reload_failed`, `prediction_made`, `feedback_received` |
| worker | `startup`, `model_loaded`, `model_reload_failed`, `email_scored`, `message_failed` |
| simulator | `startup`, `email_sent` (раз в 100 писем — сводка), `feedback_sent` |
| retrain_model | `retrain_started`, `retrain_skipped`, `candidate_trained`, `model_promoted`, `model_rejected` |
| ui | `prediction_requested`, `feedback_submitted`, `retrain_requested` |

## 14. Заглушки этапа 0 (чем пользоваться, пока чужая часть не готова)

| Заглушка | Где | Заменяет |
|---|---|---|
| Небольшие `train/test/stream.csv.gz` (по ~200 строк) | `ml/data/` | данные B |
| Тестовая модель `v1` в правильном формате (3 класса, обучена на образце) | `models/v1/` | модель B |
| API-заглушка: `/health`, `/predict`, `/feedback`, `/model` по контракту, на тестовой модели | `services/inference/` | сервис C |
| Пустые сервисы-«заглушки» для worker, simulator, ui | соответствующие папки | C, D |
| DAG-заглушки `retrain_model` и `daily_metrics` (одна пустая задача) | `airflow/dags/` | B, D |
| Инфраструктура: postgres, kafka, kafka-init, airflow, grafana поднимаются и проходят healthcheck | `docker-compose.yml` | — |

## История

- **v1** — первая версия.
