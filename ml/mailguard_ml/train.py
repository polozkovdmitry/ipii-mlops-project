import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

import joblib
import pandas as pd
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, precision_recall_fscore_support
from sklearn.pipeline import Pipeline
from threadpoolctl import threadpool_limits

from .text import make_text

LABELS = ("legit", "phishing", "spam")
SEED = 42


def load_data(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def texts(df: pd.DataFrame) -> list[str]:
    return [make_text(subject, body) for subject, body in df[["subject", "body"]].itertuples(index=False, name=None)]


def train_model(df: pd.DataFrame, sample_weight=None) -> Pipeline:
    model = Pipeline([
        ("tfidf", TfidfVectorizer(max_features=50_000, ngram_range=(1, 2), sublinear_tf=True, min_df=2)),
        ("classifier", LogisticRegression(max_iter=1_000, random_state=SEED, class_weight="balanced")),
    ])
    with threadpool_limits(limits=1):
        model.fit(texts(df), df["label"], classifier__sample_weight=sample_weight)
    return model


def evaluate(model: Pipeline, df: pd.DataFrame) -> dict:
    truth = df["label"]
    predicted = model.predict(texts(df))
    precision, recall, f1, _ = precision_recall_fscore_support(
        truth, predicted, labels=LABELS, zero_division=0,
    )
    return {
        "accuracy": float(accuracy_score(truth, predicted)),
        "macro_f1": float(f1.mean()),
        "precision": dict(zip(LABELS, map(float, precision))),
        "recall": dict(zip(LABELS, map(float, recall))),
    }


def metadata(model, version: int, train_rows: int, feedback_rows: int, trigger: str) -> dict:
    return {
        "version": version,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "classes": [str(label) for label in model.classes_],
        "sklearn_version": sklearn.__version__,
        "train_rows": train_rows,
        "feedback_rows": feedback_rows,
        "trigger": trigger,
        "metrics": {"test": None, "feedback_holdout": None},
    }


def save_model(model: Pipeline, version: int, meta: dict, models_dir: Path) -> None:
    directory = Path(models_dir) / f"v{version}"
    directory.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=directory, suffix=".joblib", delete=False) as artifact:
        temporary = Path(artifact.name)
    try:
        joblib.dump(model, temporary, compress=3)
        temporary.chmod(0o644)
        temporary.replace(directory / "model.joblib")
    finally:
        temporary.unlink(missing_ok=True)
    save_metadata(meta, directory)


def save_metadata(meta: dict, directory: Path) -> None:
    output = NamedTemporaryFile(dir=directory, mode="w", encoding="utf-8", newline="\n", delete=False)
    temporary = Path(output.name)
    try:
        with output:
            json.dump(meta, output, ensure_ascii=False, indent=2, allow_nan=False)
            output.write("\n")
        temporary.chmod(0o644)
        temporary.replace(directory / "meta.json")
    finally:
        temporary.unlink(missing_ok=True)
