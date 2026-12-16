import os

DB_DSN = os.environ["APP_DB_DSN"]
MODELS_DIR = os.getenv("MODELS_DIR", "/models")
MODEL_POLL_SEC = int(os.getenv("MODEL_POLL_SEC", "30"))
LOG_DIR = os.getenv("LOG_DIR", "/logs")
SERVICE_NAME = os.getenv("SERVICE_NAME", "api")

KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "kafka:9092")
TOPIC_INCOMING = os.getenv("TOPIC_INCOMING", "emails.incoming")
TOPIC_SCORED = os.getenv("TOPIC_SCORED", "emails.scored")
