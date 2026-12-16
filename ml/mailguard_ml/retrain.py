import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd

from . import db
from .text import fingerprint
from .train import evaluate, load_data, metadata, save_model, train_model

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
FEEDBACK_WEIGHT = 3.0
TEST_F1_TOLERANCE = 0.01
TEXT_COLUMNS = ["subject", "body", "label"]


def models_dir() -> Path:
    return Path(os.getenv("MODELS_DIR", "/models"))


def run_dir(run_id: str) -> Path:
    return models_dir() / ".retrain" / hashlib.sha256(run_id.encode()).hexdigest()


def log_event(event: str, **fields) -> None:
    row = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "level": "INFO",
        "service": "retrain_model",
        "event": event,
        **fields,
    }
    line = json.dumps(row, ensure_ascii=False)
    print(line, flush=True)
    directory = Path(os.getenv("LOG_DIR", "/logs"))
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "retrain_model.log").open("a", encoding="utf-8", newline="\n") as output:
        output.write(line + "\n")


def check_feedback(run_id: str, trigger: str) -> bool:
    threshold = int(os.getenv("RETRAIN_MIN_NEW_FEEDBACK", "50"))
    with db.connect() as cursor:
        db.register_baseline(cursor, models_dir())
        count = db.count_new_feedback(cursor)
    proceed = trigger == "manual" or count >= threshold
    log_event("retrain_started" if proceed else "retrain_skipped", run_id=run_id,
              trigger=trigger, new_feedback=count, minimum=threshold)
    return proceed


def fingerprints(frame: pd.DataFrame) -> set[str]:
    return {fingerprint(subject, body) for subject, body in frame[["subject", "body"]].itertuples(index=False, name=None)}


def build_dataset(run_id: str, trigger: str) -> dict:
    with db.connect() as cursor:
        watermark, feedback = db.feedback_snapshot(cursor)
    test_ids = fingerprints(load_data(DATA_DIR / "test.csv.gz"))
    train_ids = fingerprints(load_data(DATA_DIR / "train.csv.gz"))
    fit_feedback = []
    holdout = []
    holdout_ids = set()
    for row in feedback:
        key = fingerprint(row["subject"], row["body"])
        if key in test_ids:
            continue
        email_hash = hashlib.sha256(str(row["email_id"]).encode("ascii")).digest()
        if int.from_bytes(email_hash[:8], "big") % 5:
            fit_feedback.append((key, row))
        elif key not in train_ids:
            holdout.append(row)
            holdout_ids.add(key)
    training = [row for key, row in fit_feedback if key not in holdout_ids]
    directory = run_dir(run_id)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    for filename, rows in (("feedback_train", training), ("feedback_holdout", holdout)):
        pd.DataFrame.from_records(rows, columns=TEXT_COLUMNS).to_csv(
            directory / f"{filename}.csv.gz", index=False, lineterminator="\n",
        )
    return {"run_id": run_id, "trigger": trigger, "watermark": watermark.isoformat()}


def train_candidate(state: dict) -> int:
    run_id = state["run_id"]
    directory = run_dir(run_id)
    base = load_data(DATA_DIR / "train.csv.gz")
    feedback = load_data(directory / "feedback_train.csv.gz")
    train = pd.concat([base, feedback], ignore_index=True)
    weights = [1.0] * len(base) + [FEEDBACK_WEIGHT] * len(feedback)
    with db.connect() as cursor:
        version = db.next_version(cursor)
    model = train_model(train, weights)
    meta = metadata(model, version, len(train), len(feedback), state["trigger"])
    meta["airflow_run_id"] = run_id
    save_model(model, version, meta, directory)
    log_event("candidate_trained", run_id=run_id, model_version=version, train_rows=len(train),
              feedback_rows=len(feedback))
    return version


def evaluate_and_promote(state: dict, version: int) -> str:
    root = models_dir()
    run_id = state["run_id"]
    directory = run_dir(run_id)
    with db.connect() as cursor:
        # Serialize publication, including the comparison to the current active version.
        cursor.execute("LOCK TABLE model_versions IN SHARE ROW EXCLUSIVE MODE")
        cursor.execute("SELECT path, status, metrics FROM model_versions WHERE version = %s", (version,))
        existing = cursor.fetchone()
        if existing:
            saved = json.loads((root / existing["path"]).with_name("meta.json").read_text(encoding="utf-8"))
            if saved.get("airflow_run_id") != run_id:
                raise RuntimeError(f"Версия v{version} уже занята другим запуском")
            promoted = existing["status"] in ("active", "archived")
            if not directory.exists():
                return "active" if promoted else "rejected"
            metrics = existing["metrics"]
        else:
            promoted, metrics = publish_candidate(cursor, root, directory, version, state["watermark"])
    status = "active" if promoted else "rejected"
    log_event("model_promoted" if promoted else "model_rejected", run_id=run_id,
              model_version=version, metrics=metrics)
    if directory.exists():
        shutil.rmtree(directory)
    return status


def publish_candidate(cursor, root: Path, directory: Path, version: int, watermark: str) -> tuple[bool, dict]:
    cursor.execute("SELECT path FROM model_versions WHERE status = 'active'")
    active = cursor.fetchone()
    if active is None:
        raise RuntimeError("В model_versions нет активной модели")
    staged = directory / f"v{version}"
    meta = json.loads((staged / "meta.json").read_text(encoding="utf-8"))
    candidate = joblib.load(staged / "model.joblib")
    incumbent = joblib.load(root / active["path"])
    test = load_data(DATA_DIR / "test.csv.gz")
    holdout = load_data(directory / "feedback_holdout.csv.gz")
    test_metrics = evaluate(candidate, test)
    active_test = evaluate(incumbent, test)
    holdout_metrics = evaluate(candidate, holdout) if len(holdout) else None
    active_holdout = evaluate(incumbent, holdout) if len(holdout) else None
    meets_test = test_metrics["macro_f1"] >= active_test["macro_f1"] - TEST_F1_TOLERANCE
    meets_feedback = holdout_metrics is not None and holdout_metrics["macro_f1"] >= active_holdout["macro_f1"]
    promoted = meets_test and meets_feedback
    meta["metrics"] = {"test": test_metrics, "feedback_holdout": holdout_metrics}
    meta["comparison"] = {"test": active_test, "feedback_holdout": active_holdout, "feedback_holdout_rows": len(holdout)}
    reasons = []
    if not meets_test:
        reasons.append("снижение macro-F1 на test больше 0.01")
    if not meets_feedback:
        reasons.append("feedback_holdout пуст" if holdout.empty else "снижение macro-F1 на feedback_holdout")
    note = "Пройдены обе проверки качества" if promoted else ", ".join(reasons)
    save_model(candidate, version, meta, root)
    db.register_candidate(cursor, meta, watermark, promoted, note)
    return promoted, meta["metrics"]
