"""Обучить и сохранить v1, вывести метрики на test и stream."""

import argparse
import json
import sys
from pathlib import Path

ML_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML_DIR))
from mailguard_ml.train import evaluate, load_data, metadata, save_model, train_model


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ML_DIR / "data")
    parser.add_argument("--models-dir", type=Path, default=ML_DIR.parent / "models")
    args = parser.parse_args()
    train = load_data(args.data_dir / "train.csv.gz")
    model = train_model(train)
    meta = metadata(model, 1, len(train), 0, "baseline")
    meta["metrics"]["test"] = evaluate(model, load_data(args.data_dir / "test.csv.gz"))
    stream_metrics = evaluate(model, load_data(args.data_dir / "stream.csv.gz"))
    save_model(model, 1, meta, args.models_dir)
    report = {"test": meta["metrics"]["test"], "stream": stream_metrics}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
