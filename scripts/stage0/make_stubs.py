"""Заглушки этапа 0 (CONTRACTS.md, раздел 14): синтетические данные и тестовая модель v1.

Формат файлов и модели — финальный, качество — нет. Трек B заменяет всё реальным.
Запуск (из корня репозитория, нужен только Docker):

    docker run --rm -v "$PWD":/repo -w /repo python:3.11-slim \
        sh -c "pip install -q -r requirements/ml.txt && python scripts/stage0/make_stubs.py"
"""
import json
import random
import uuid
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, precision_recall_fscore_support
from sklearn.pipeline import Pipeline

SEED = 42
ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "ml" / "data"
MODEL_DIR = ROOT / "models" / "v1"
CLASSES = ["legit", "spam", "phishing"]

rnd = random.Random(SEED)

NAMES = ["John", "Sara", "Mike", "Linda", "Vince", "Kay", "Phillip", "Jeff", "Louise", "Mark"]
COMPANIES = ["Enron", "Dynegy", "PG&E", "El Paso", "Reliant"]
BANKS = ["PayPal", "Chase", "Wells Fargo", "Bank of America", "eBay", "Apple ID"]
PRODUCTS = ["Viagra", "Cialis", "Rolex replicas", "weight loss pills", "cheap software", "mortgage rates"]

TEMPLATES = {
    "legit": [
        ("Meeting {day}", "Hi {name},\n\nCan we move our meeting about the {company} contract to {day} at {hour}? "
                          "I will bring the updated numbers.\n\nThanks,\n{name2}"),
        ("Re: Q{q} report", "{name},\n\nAttached is the draft of the Q{q} report. Please review the gas trading "
                            "section and send comments by {day}.\n\nRegards,\n{name2}"),
        ("Conference call", "Team,\n\nReminder: conference call with {company} tomorrow at {hour}. "
                            "Dial-in details are in the calendar invite.\n\n{name2}"),
        ("Lunch?", "Hey {name}, are you free for lunch on {day}? There is a new place near the office.\n{name2}"),
        ("Updated schedule", "Please find the updated pipeline maintenance schedule for {company} below. "
                             "Let me know if {day} works for your group.\n\nBest,\n{name2}"),
    ],
    "spam": [
        ("Buy {product} now!!!", "Lowest prices on {product}! Save up to {pct}% today only. "
                                 "No prescription needed. Click here to order: http://{domain}/buy"),
        ("You are a WINNER", "Congratulations! You have won ${amount} in our international lottery. "
                             "Reply with your name and address to claim your prize."),
        ("Re: your {product} order", "Special offer: {product} at {pct}% discount. Limited stock, "
                                     "free shipping worldwide. Visit http://{domain}"),
        ("Make money from home", "Earn ${amount} per week working from home! No experience required. "
                                 "Unsubscribe at http://{domain}/remove"),
        ("Hot stock alert", "This stock is about to explode! Buy now before it goes up {pct}%. "
                            "Huge profits guaranteed. http://{domain}"),
    ],
    "phishing": [
        ("Your {bank} account has been limited", "Dear customer,\n\nWe noticed unusual activity on your {bank} "
                                                 "account. To restore access, verify your identity within 24 hours: "
                                                 "http://{domain}/verify\n\n{bank} Security Team"),
        ("Action required: confirm your password", "Your {bank} password will expire today. Confirm your current "
                                                   "password here to keep your account active: http://{domain}/login"),
        ("Invoice #{amount} payment failed", "Dear {name},\n\nYour payment for invoice #{amount} failed. Update your "
                                             "card details at http://{domain}/billing to avoid suspension."),
        ("Security alert from {bank}", "We have temporarily suspended your {bank} account. Please log in and "
                                       "confirm your billing information: http://{domain}/secure"),
        ("Urgent: verify your account", "Dear {bank} user, your account will be closed unless you verify your "
                                        "details immediately at http://{domain}/update"),
    ],
}

SENDERS = {
    "legit": lambda: f"{rnd.choice(NAMES).lower()}.{rnd.choice(NAMES).lower()}@enron.com",
    "spam": lambda: f"offers{rnd.randint(1, 999)}@{rnd.choice(['cheap-deals', 'bestprice', 'megasale'])}.biz",
    "phishing": lambda: f"security@{rnd.choice(['paypa1', 'chase-secure', 'wellsfargo-alert', 'apple-id-verify'])}.com",
}


def make_row(label: str) -> dict:
    subject_tpl, body_tpl = rnd.choice(TEMPLATES[label])
    fields = {
        "name": rnd.choice(NAMES), "name2": rnd.choice(NAMES), "company": rnd.choice(COMPANIES),
        "day": rnd.choice(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]),
        "hour": f"{rnd.randint(9, 17)}:00", "q": rnd.randint(1, 4), "product": rnd.choice(PRODUCTS),
        "pct": rnd.choice([30, 50, 70, 80, 90]), "amount": rnd.randint(1000, 99999),
        "bank": rnd.choice(BANKS), "domain": f"{rnd.choice(['secure', 'login', 'promo', 'deal'])}{rnd.randint(1, 99)}.net",
    }
    return {
        "sample_id": str(uuid.UUID(int=rnd.getrandbits(128))),
        "source_dataset": "synthetic_stage0",
        "sender": SENDERS[label](),
        "subject": subject_tpl.format(**fields),
        "body": body_tpl.format(**fields),
        "label": label,
    }


def make_split(counts: dict[str, int]) -> pd.DataFrame:
    rows = [make_row(label) for label, n in counts.items() for _ in range(n)]
    rnd.shuffle(rows)
    return pd.DataFrame(rows)


def make_stream(n: int = 200) -> pd.DataFrame:
    """Доля фишинга растёт от ~5% в начале до ~40% в конце (сценарий дрейфа)."""
    rows = []
    for i in range(n):
        p_phish = 0.05 + 0.35 * i / (n - 1)
        label = "phishing" if rnd.random() < p_phish else rnd.choice(["legit", "spam"])
        rows.append(make_row(label))
    return pd.DataFrame(rows)


def make_text(subject, body) -> str:
    return f"{subject or ''}\n\n{body or ''}"


def evaluate(model, df: pd.DataFrame) -> dict:
    y_true = df["label"].tolist()
    y_pred = model.predict([make_text(s, b) for s, b in zip(df["subject"], df["body"])])
    precision, recall, _, _ = precision_recall_fscore_support(y_true, y_pred, labels=CLASSES, zero_division=0)
    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", labels=CLASSES, zero_division=0)), 4),
        "precision": {c: round(float(p), 4) for c, p in zip(CLASSES, precision)},
        "recall": {c: round(float(r), 4) for c, r in zip(CLASSES, recall)},
    }


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    # train: мало фишинга, как в настоящем сценарии дрейфа
    train = make_split({"legit": 90, "spam": 90, "phishing": 20})
    test = make_split({"legit": 70, "spam": 70, "phishing": 60})
    stream = make_stream(200)
    for name, df in [("train", train), ("test", test), ("stream", stream)]:
        df.to_csv(DATA_DIR / f"{name}.csv.gz", index=False, compression="gzip")

    model = Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1)),
        ("clf", LogisticRegression(max_iter=1000, class_weight="balanced", random_state=SEED)),
    ])
    model.fit([make_text(s, b) for s, b in zip(train["subject"], train["body"])], train["label"])
    joblib.dump(model, MODEL_DIR / "model.joblib")

    meta = {
        "version": 1,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "classes": [str(c) for c in model.classes_],
        "sklearn_version": sklearn.__version__,
        "train_rows": len(train),
        "feedback_rows": 0,
        "trigger": "baseline",
        "metrics": {"test": evaluate(model, test), "feedback_holdout": None},
        "note": "ЗАГЛУШКА этапа 0: обучена на синтетических данных. Трек B заменяет реальной моделью.",
    }
    (MODEL_DIR / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
