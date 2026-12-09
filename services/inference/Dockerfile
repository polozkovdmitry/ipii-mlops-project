# Один образ для api и worker (CONTRACTS.md, раздел 9). Владелец: трек C.
# Контекст сборки — корень репозитория (нужен requirements/ml.txt).
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build
COPY requirements/ml.txt requirements/ml.txt
COPY services/inference/requirements.txt services/inference/requirements.txt
RUN pip install --no-cache-dir -r services/inference/requirements.txt

WORKDIR /app
COPY services/inference/ /app/
