import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator

from . import db
from .logs import get_logger, log_event
from .model_store import ModelStore

Label = Literal["legit", "spam", "phishing"]

logger = get_logger("api")
store = ModelStore(logger)


@asynccontextmanager
async def lifespan(_: FastAPI):
    log_event(logger, "startup")
    with store.running():
        yield


app = FastAPI(
    title="MailGuard API",
    description="Классификация писем: обычное / спам / фишинг. Обратная связь для переобучения модели.",
    version="1.0.0",
    lifespan=lifespan,
)


class PredictRequest(BaseModel):
    @field_validator("subject", "body", "sender")
    @classmethod
    def valid_text(cls, value):
        if value and "\x00" in value:
            raise ValueError("Недопустимый нулевой символ")
        return value

    subject: str | None = Field(None, description="Тема письма", examples=["Your account has been limited"])
    body: str = Field(..., description="Текст письма (обязательно)", examples=["Dear customer, please verify your account..."])
    sender: str | None = Field(None, description="Адрес отправителя", examples=["alerts@paypa1-security.com"])
    source: Literal["ui", "api"] = Field("api", description="Откуда пришёл запрос")

    @field_validator("body")
    @classmethod
    def body_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Текст письма не может быть пустым")
        return value


class PredictResponse(BaseModel):
    email_id: uuid.UUID
    predicted_label: Label
    scores: dict[str, float] = Field(examples=[{"legit": 0.05, "spam": 0.85, "phishing": 0.1}])
    model_version: int
    latency_ms: float


class FeedbackRequest(BaseModel):
    email_id: uuid.UUID = Field(description="Идентификатор из ответа /predict", examples=["8f6c1c1e-2b7a-4c1e-9d55-0a7f2e1b9c11"])
    correct_label: Label = Field(..., examples=["spam"], description="Правильный класс письма")
    source: Literal["user", "simulated"] = Field("user", description="user — человек, simulated — бот симулятора")


class FeedbackResponse(BaseModel):
    feedback_id: int


class ModelInfo(BaseModel):
    version: int
    path: str
    activated_at: datetime | None
    metrics: dict | None


class Health(BaseModel):
    status: str
    model_version: int | None


@app.get("/health", response_model=Health, summary="Проверка работоспособности")
def health() -> Health:
    return Health(status="ok", model_version=store.version)


@app.post("/predict", response_model=PredictResponse, summary="Классифицировать письмо",
          description="Введите английский текст. Письмо и вероятности трёх классов сохраняются в базе.")
def predict(req: PredictRequest) -> PredictResponse:
    email_id = uuid.uuid4()
    result = store.predict(req.subject, req.body)
    with db.connect() as conn:
        db.save(conn, email_id, req, result)
    log_event(logger, "prediction_made", email_id=email_id, source=req.source,
              predicted_label=result["predicted_label"], model_version=result["model_version"])
    return PredictResponse(email_id=email_id, **result)


@app.post("/feedback", response_model=FeedbackResponse, status_code=201,
          responses={404: {"description": "Письмо не найдено"}}, summary="Сообщить правильный класс письма")
def feedback(req: FeedbackRequest) -> FeedbackResponse:
    with db.connect() as conn:
        if not conn.execute("SELECT 1 FROM emails WHERE email_id = %s", (req.email_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Письмо не найдено")
        row = conn.execute(
            "INSERT INTO feedback (email_id, correct_label, source) VALUES (%s, %s, %s) RETURNING feedback_id",
            (req.email_id, req.correct_label, req.source),
        ).fetchone()
    log_event(logger, "feedback_received", email_id=req.email_id, correct_label=req.correct_label, source=req.source)
    return FeedbackResponse(feedback_id=row["feedback_id"])


@app.get("/model", response_model=ModelInfo, summary="Загруженная модель", description="Версия, которую API фактически использует для классификации.")
def model_info() -> ModelInfo:
    return ModelInfo(**store.info)


@app.post("/model/reload", response_model=ModelInfo, summary="Немедленно проверить и загрузить активную модель")
def model_reload() -> ModelInfo:
    store.refresh()
    return ModelInfo(**store.info)
