# Образ Airflow с теми же версиями ML-библиотек, что и в сервисе инференса
# (CONTRACTS.md, раздел 8 и 11). Владелец: A.
FROM apache/airflow:2.10.5-python3.11

COPY requirements/ml.txt /tmp/requirements/ml.txt
RUN pip install --no-cache-dir "apache-airflow==2.10.5" -r /tmp/requirements/ml.txt
