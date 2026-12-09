# Трек A — Платформа, интеграция, документация

> Владелец: координатор. Нужен компьютер с 16 ГБ RAM.
> Если вы ИИ-агент: прочитайте `PLAN.md` и `CONTRACTS.md` целиком. Контракты — истина; если реализация с ними расходится, сначала спросите человека.

## Ваша зона

`docker-compose.yml`, `.env`, `.gitignore`, `.gitattributes`, `README.md`, `requirements/`, `db/`, `docs/`, `scripts/`, `airflow/Dockerfile`, а также интеграция всех треков.

---

## Этап 0 — до рассылки (8–9 дек)

1. **Каркас репозитория** по CONTRACTS, раздел 2.
2. **`.gitignore`** — сейчас он исключает `.env`, `data/` и `models/`, а их нужно коммитить. Убрать эти строки и добавить:
   ```
   logs/
   ml/raw/
   models/*
   !models/v1/
   ```
3. **`.gitattributes`:** `* text=auto eol=lf` (иначе скрипты, сохранённые на Windows, ломаются в контейнерах).
4. **`.env`** по CONTRACTS, раздел 4, закоммитить.
5. **`requirements/ml.txt`** по CONTRACTS, раздел 8.
6. **`db/init/`:** `00_airflow_db.sql` (`CREATE DATABASE airflow;`), `01_schema.sql` (CONTRACTS, раздел 7).
7. **`docker-compose.yml`:**
   - `postgres:16-alpine` — healthcheck `pg_isready`, порт 5433:5432;
   - `apache/kafka:3.9.0` — KRaft, один узел; listeners `kafka:9092` (внутри сети) и `localhost:29092` (с хоста); `KAFKA_HEAP_OPTS=-Xmx512m -Xms512m`; `auto.create.topics.enable=false`; healthcheck;
   - `kafka-init` — тот же образ: `kafka-topics.sh --create --if-not-exists` для двух топиков по 3 партиции;
   - `airflow` — свой образ из `airflow/Dockerfile` (`FROM apache/airflow:2.10.5-python3.11` + `requirements/ml.txt`). Один контейнер, команда: `airflow db migrate` → `airflow users create` (`admin` / `admin`) → `airflow scheduler &` + `exec airflow webserver`. Переменные:
     - `AIRFLOW__CORE__EXECUTOR=LocalExecutor`
     - `AIRFLOW__DATABASE__SQL_ALCHEMY_CONN=...airflow`
     - `AIRFLOW__CORE__LOAD_EXAMPLES=false`
     - `AIRFLOW__CORE__DAGS_ARE_PAUSED_AT_CREATION=false`
     - `AIRFLOW__API__AUTH_BACKENDS=airflow.api.auth.backend.basic_auth,airflow.api.auth.backend.session`
     - `AIRFLOW__WEBSERVER__WORKERS=2`
     - `PYTHONPATH=/opt/mailguard/ml`

     Тома — по CONTRACTS, раздел 5;
   - `grafana/grafana-oss` (закреплённая версия 11.x) — `GF_AUTH_ANONYMOUS_ENABLED=true`, `GF_AUTH_ANONYMOUS_ORG_ROLE=Viewer`, монтирование `grafana/provisioning` и `grafana/dashboards`;
   - `api`, `worker`, `simulator`, `ui` — сборка из своих папок;
   - `kafka-ui` (`kafbat/kafka-ui`) — профиль `debug`;
   - у всех: `restart: unless-stopped`, `depends_on` с `condition: service_healthy`, `mem_limit`. Цель — вся система ≤ 4 ГБ (проверять `docker stats`).
8. **Заглушки** (CONTRACTS, раздел 14):
   - образцы `ml/data/*.csv.gz` (~200 строк каждый, правильный формат);
   - тестовая `models/v1` (3 класса, обучена на образце) + `meta.json`;
   - API-заглушка в `services/inference/` (`/health`, `/predict`, `/feedback`, `/model` по контракту, с регистрацией v1);
   - пустые worker / simulator / ui;
   - DAG-заглушки `retrain_model` и `daily_metrics`.
9. **Проверка:** `docker compose down -v && docker compose up --build` — всё зелёное, `/docs` открывается, `POST /predict` пишет в БД, оба DAG видны в Airflow, Grafana открывается без логина.
10. **Создать публичный репозиторий на GitHub**, запушить снимок v1.
11. **Рассылка:** zip снимка + ссылка на `docs/team/`. Раздать треки по выбору (у B, C, D должно хватать RAM: см. PLAN).

## Пока треки работают (10–13 дек)

- Отвечать на вопросы; если меняется контракт — новая версия и сообщение в чат.
- 11 дек — собрать статусы, помочь застрявшим.
- **README.md** (на русском):
  1. Бизнес-задача и ценность — коротко, в начале;
  2. Архитектурная схема (draw.io → `docs/architecture.png`, исходник `docs/architecture.drawio`);
  3. Запуск одной командой, что где открывается (таблица портов и логинов);
  4. Сценарий демонстрации за 5 минут (отправить письмо → исправить → запустить переобучение → увидеть новую версию и аннотацию в Grafana);
  5. Данные и модель (таблица метрик от B);
  6. Мониторинг и логи;
  7. Покрытие критериев оценивания (таблица ниже);
  8. Ограничения: английский текст писем, смоделированный дрейф, демо-пароли.
- **Smoke-тест** `scripts/smoke_test.py` как сервис `smoke` с профилем `test` (Python в контейнере, чтобы работало и на Windows): health всех сервисов → `/predict` → письмо в БД → `/feedback` → письма симулятора появляются в `predictions`.
- **Черновик one-pager** (`docs/onepager.md` → PDF): бизнес-задача, данные, архитектура (уменьшенная схема), стек, метрики модели, пропускная способность (от C).

## Интеграция (14–15 дек)

Для каждого архива:
1. Распаковать поверх главной копии, только папки этого трека.
2. Применить запросы на изменение общих файлов из HANDOFF.
3. `docker compose down -v && docker compose up --build` → smoke-тест.
4. Записать найденные проблемы в список правок по треку.

Порядок: C (без него нет потока) → B → D. После всех — полный прогон сценария демонстрации: дождаться, пока бот наберёт feedback, запустить переобучение, увидеть рост пойманного фишинга в Grafana. Затем снимок v2 + списки правок → команде.

## Финал (16–17 дек)

- [ ] Заморозка 16 дек вечером
- [ ] Чистый `git clone` + `docker compose up` на чужом компьютере (желательно Windows / 8 ГБ)
- [ ] README сверен с критериями, one-pager в PDF в репозитории
- [ ] `docs/team/` — оставить или удалить (решить)
- [ ] Репозиторий публичный, ссылка сдана

## Покрытие критериев (для README и самопроверки)

| Критерий | Где реализовано |
|---|---|
| Бизнес-ценность в README + one-pager | README, `docs/onepager.pdf` |
| docker-compose одной командой, README, requirements | корень репозитория |
| ML-сервис с инференсом | `services/inference` (api, worker) |
| База данных | Postgres: письма, предсказания, feedback, версии моделей, витрина |
| Шедулер с ETL | Airflow: `daily_metrics`, `retrain_model` |
| Брокер сообщений | Kafka: `emails.incoming`, `emails.scored` |
| Простой UI | Streamlit: проверка, история |
| Мониторинг | Grafana: технический дашборд |
| **Доп. 1** Расширенный мониторинг и логирование | Grafana «Бизнес» (FPR, пойманный фишинг, качество онлайн), логи JSON в `logs/` |
| **Доп. 2** Переобучение без остановки | `retrain_model` + горячая замена в api/worker |
| **Доп. 3** Продвинутый UI + Swagger | Streamlit «Аналитика» / «Модели», `/docs` по ссылке из UI |
| **Доп. 4** Инференс в связке с брокером | worker ← Kafka → Kafka |
| **Доп. 5** БД + ETL по расписанию | `daily_metrics` каждые 10 мин |
