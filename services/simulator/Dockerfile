# Симулятор входящей почты и бот обратной связи. Владелец: трек C.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY services/simulator/requirements.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY services/simulator/ /app/

CMD ["python", "main.py"]
