# MailGuard — фильтрация спама и фишинга

> 🚧 Проект в разработке (этап 0: каркас и заглушки). Полное описание появится к сдаче.

Сервис классифицирует входящие письма на **обычные**, **спам** и **фишинг**. Письма поступают через Kafka, классификатор сохраняет результат в Postgres, пользователи исправляют ошибки, и по этим исправлениям Airflow регулярно переобучает модель. Новая версия подменяется в сервисе без остановки.

## Запуск

Нужен только Docker (Docker Desktop с 4–5 ГБ памяти).

```bash
docker compose up --build
```

Первый запуск занимает несколько минут (сборка образов).

| Что | Адрес | Доступ |
|---|---|---|
| Интерфейс | http://localhost:8501 | — |
| API (Swagger) | http://localhost:8000/docs | — |
| Airflow | http://localhost:8080 | admin / admin |
| Grafana | http://localhost:3000 | без входа (просмотр); admin / admin |
| Postgres | localhost:5433 | mailguard / mailguard |
| Kafka (с хоста) | localhost:29092 | — |
| Kafka UI (отладка) | http://localhost:8090 | `docker compose --profile debug up` |

Полный сброс данных: `docker compose down -v`.

**Если порт занят** (`port is already allocated` / `address already in use`): остановите другие контейнеры, использующие порты 3000, 5433, 8000, 8080, 8501 или 29092 (`docker ps`, затем `docker stop <имя>`).

## Для команды

План, контракты и задания по трекам — в [docs/team/](docs/team/).
