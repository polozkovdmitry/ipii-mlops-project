# Трек C — Поток сообщений и сервис инференса

> Перед началом прочитайте `PLAN.md` и `CONTRACTS.md` (особенно разделы 3–9 и 13).
> Если вы ИИ-агент: прочитайте оба файла целиком до написания кода. Не меняйте файлы вне своих папок. В конце заполните `HANDOFF.md` по шаблону `HANDOFF_TEMPLATE.md`.

## Ваша зона

- `services/inference/` — api + worker (сейчас там API-заглушка из этапа 0, её заменяете)
- `services/simulator/`
- `tools/loadtest/`
- блоки `api`, `worker`, `simulator`, `loadtest` в `docker-compose.yml` — менять можно только их; все изменения перечислите в HANDOFF

## Цель

Письма поступают в Kafka, классифицируются, результат сохраняется в БД и уходит дальше в Kafka. API для синхронной проверки и для обратной связи. Модель заменяется на лету. Симулятор создаёт поток писем и «жалобы пользователей». Измерения пропускной способности для one-pager.

## Задачи

### 1. Сервис инференса (`services/inference/`)

Один образ, две команды: `api` (uvicorn + FastAPI) и `worker`. Общий код — в одном пакете внутри папки.

1. **Хранилище модели** (общее для api и worker):
   - при старте: если активной модели нет — зарегистрировать `v1` (CONTRACTS, раздел 8, «Первый запуск»);
   - загрузить активную; фоновая проверка раз в `MODEL_POLL_SEC` и подмена модели на лету (потокобезопасно);
   - при ошибке загрузки — остаться на старой модели и записать `model_reload_failed`.
2. **API** — все эндпоинты из CONTRACTS, раздел 9, строго по формату:
   - описания (`summary` / `description`) и примеры в Swagger — на русском, чтобы `/docs` был понятен проверяющему;
   - `/predict` пишет `emails` + `predictions`;
   - `/feedback` проверяет, что письмо существует;
   - `/health` используется как healthcheck в compose.
3. **Worker:**
   - consumer group `inference-worker`, `auto.offset.reset=earliest`, offset коммитится **после** записи в БД (at-least-once);
   - вставки идемпотентны (`ON CONFLICT DO NOTHING`);
   - результат публикуется в `emails.scored` в формате контракта;
   - битое сообщение: записать `message_failed`, пропустить, не падать;
   - должен работать при `docker compose up --scale worker=3` (в топике 3 партиции).
4. `requirements.txt` сервиса: `-r` на `requirements/ml.txt` + fastapi, uvicorn, confluent-kafka, psycopg (v3). Версии закреплены.

### 2. Симулятор (`services/simulator/`)

1. **Отправитель:** читает `STREAM_DATA_PATH` строго по порядку, отправляет в `emails.incoming` со скоростью `SIM_RATE_PER_SEC`; дойдя до конца, начинает сначала. Каждое письмо получает новый `email_id`, `source="simulator"`, `true_label` = `label` из файла. Если `SIM_ENABLED=false` — ничего не отправляет.
2. **Бот обратной связи:** читает `emails.scored` (group `simulator-feedback`). Для писем с `source="simulator"`: если `predicted_label != true_label` и `random() < SIM_FEEDBACK_RATE` — `POST /feedback` с `correct_label=true_label`, `source="simulated"`.
3. Ждёт готовности Kafka и API с повторными попытками, а не падает при старте.

### 3. Нагрузочный тест (`tools/loadtest/`)

Скрипт, который запускается как `docker compose run --rm loadtest` (сервис с профилем `tools` — блок для compose пришлите в HANDOFF):

- **HTTP:** `/predict` с заданной параллельностью (например, 1, 4, 16) → RPS, p50 / p95 / p99 задержки;
- **Поток:** N писем в `emails.incoming` (`sender="loadtest@local"`, `source="api"`, `true_label=null`) → сколько писем в секунду обрабатывает worker (по росту числа строк в `predictions`), при 1 и 3 воркерах;
- результат — таблица в `tools/loadtest/RESULTS.md` с указанием железа, на котором меряли. Эти цифры пойдут в one-pager.

### 4. Логи

По CONTRACTS, раздел 13: JSON Lines в stdout и в `/logs/<service>.log`.

## Как работать без других треков

- Запуск: `docker compose up postgres kafka kafka-init` + свои сервисы.
- Модель — тестовая `models/v1` из этапа 0 (формат финальный, качество не важно). Данные — образец `ml/data/stream.csv.gz` из этапа 0.
- Горячую замену проверяйте так: скопируйте `models/v1` в `models/v2`, вставьте строку `v2` в `model_versions` и активируйте её SQL-запросом из контракта.
- Kafka удобно смотреть через `docker compose --profile debug up kafka-ui` → http://localhost:8090.

## Критерии готовности

- [ ] Все эндпоинты отвечают строго по контракту, Swagger на `/docs` с русскими описаниями
- [ ] Письма из симулятора появляются в `predictions` и в `emails.scored`
- [ ] Перезапуск worker не создаёт дублей и не теряет сообщения
- [ ] Активация новой версии в `model_versions` подхватывается api и worker без перезапуска (видно в логах и в `/health`)
- [ ] Бот присылает feedback только на ошибки и только для писем симулятора
- [ ] `--scale worker=3` работает
- [ ] `tools/loadtest/RESULTS.md` с цифрами
- [ ] Логи событий пишутся в файлы
- [ ] `HANDOFF.md` заполнен на русском, изменения блоков compose перечислены

## Что сдаёте

`track-C_<фамилия>_<дата>.zip`: `services/inference/`, `services/simulator/`, `tools/loadtest/`, `HANDOFF.md` (с фрагментами compose).

## Не делаем

Свою схему БД, Kafka Streams / Faust, Redis / кэш, авторизацию в API, ретраи через отдельные топики.
