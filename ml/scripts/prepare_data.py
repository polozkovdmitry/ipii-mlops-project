"""Подготовить train, test и поток со сдвигом распределения."""

import argparse
import csv
import gzip
import io
import mailbox
import re
import sys
import tarfile
from collections import Counter
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
from pathlib import Path
from random import Random

from download_data import ENRON, NAZARIO_DRIFT, NAZARIO_REFERENCE, RAW_DIR

ML_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML_DIR))
from mailguard_ml.text import fingerprint

SEED = 42
TEST_SHARE = 0.12
PHISHING_TRAIN_SHARE = 0.15
PHASE_SIZE = 1_000
PHISHING_SHARES = (0.05, 0.11, 0.17, 0.25, 0.40)
FIELDS = ("sample_id", "source_dataset", "sender", "subject", "body", "label")
LINKS = re.compile(r"(?:https?://|ftp://|www\.)[^\s<>]+", re.I)
EMAILS = re.compile(r"[\w.!#$%&'*+/=?^_{|}~-]+@[\w-]+(?:\.[\w-]+)+")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
HTML = re.compile(r"<(?:html|body|div|table|p|a|br)(?:\s|/?>)", re.I)
NON_TEXT_TAGS = {"script", "style", "head"}


class VisibleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden: str | None = None

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if self.hidden is None and tag in NON_TEXT_TAGS:
            self.hidden = tag

    def handle_endtag(self, tag: str) -> None:
        if tag == self.hidden:
            self.hidden = None

    def handle_data(self, data: str) -> None:
        if self.hidden is None:
            self.parts.append(data)


def clean(text: str, limit: int, *, html: bool = False) -> str:
    if html:
        parser = VisibleText()
        parser.feed(text)
        parser.close()
        text = " ".join(parser.parts)
    text = EMAILS.sub(" ", LINKS.sub(" ", text))
    return CONTROL.sub(" ", text.replace("\r\n", "\n").replace("\r", "\n")).strip()[:limit]


def decode(payload: bytes, charset: str | None = None) -> str:
    for encoding in (charset or "utf-8", "utf-8", "cp1252"):
        try:
            return payload.decode(encoding)
        except (UnicodeError, LookupError):
            continue
    return payload.decode("cp1252", errors="replace")


def enron_rows(raw_dir: Path):
    labels = {"ham": "legit", "spam": "spam"}
    for archive in ENRON:
        with tarfile.open(raw_dir / archive, mode="r|gz") as source:
            for entry in source:
                parent = Path(entry.name).parent.name
                if not entry.isfile() or not entry.name.endswith(".txt") or parent not in labels:
                    continue
                with source.extractfile(entry) as message:
                    text = decode(message.read())
                first, _, rest = text.partition("\n")
                subject, body = (first[8:], rest) if first.lower().startswith("subject:") else ("", text)
                yield "enron", "", subject, body, labels[parent], bool(HTML.search(body))


def nazario_rows(raw_dir: Path, names: tuple[str, ...]):
    parser = BytesParser(policy=policy.default)
    for name in names:
        box = mailbox.mbox(raw_dir / name, factory=parser.parse, create=False)
        try:
            for message in box.itervalues():
                part = message.get_body(preferencelist=("plain", "html"))
                if part is None:
                    continue
                payload = part.get_payload(decode=True) or b""
                text = decode(payload, part.get_content_charset())
                is_html = part.get_content_type() == "text/html" or bool(HTML.search(text))
                yield "nazario", str(message.get("From", "")), str(message.get("Subject", "")), text, "phishing", is_html
        finally:
            box.close()


def unique_pools(raw_dir: Path) -> dict[str, list[dict]]:
    sources = (
        ("enron", enron_rows(raw_dir)),
        ("reference", nazario_rows(raw_dir, NAZARIO_REFERENCE)),
        ("drift", nazario_rows(raw_dir, NAZARIO_DRIFT)),
    )
    records: dict[str, tuple[str, dict] | None] = {}
    for cohort, source in sources:
        for dataset, sender, subject, body, label, html in source:
            subject, body = clean(subject, 998), clean(body, 20_000, html=html)
            if not body:
                continue
            sample_id = fingerprint(subject, body)
            previous = records.get(sample_id)
            if sample_id in records:
                if previous is not None and previous[1]["label"] != label:
                    records[sample_id] = None
                continue
            row = dict(sample_id=sample_id, source_dataset=dataset, sender=clean(sender, 998),
                       subject=subject, body=body, label=label)
            records[sample_id] = (label if cohort == "enron" else cohort, row)
    pools = {key: [] for key in ("legit", "spam", "reference", "drift")}
    for item in records.values():
        if item is not None:
            cohort, row = item
            pools[cohort].append(row)
    return pools


def take(pool: list[dict], count: int) -> list[dict]:
    if len(pool) < count:
        raise ValueError(f"Недостаточно писем в подвыборке: нужно {count}, доступно {len(pool)}")
    rows = pool[:count]
    del pool[:count]
    return rows


def split_data(pools: dict[str, list[dict]]) -> dict[str, list[dict]]:
    rng = Random(SEED)
    for pool in pools.values():
        pool.sort(key=lambda row: row["sample_id"])
        rng.shuffle(pool)
    stream: list[dict] = []
    for share in PHISHING_SHARES:
        n_phishing = round(PHASE_SIZE * share)
        n_legit = round((PHASE_SIZE - n_phishing) * 0.7)
        phase = take(pools["drift"], n_phishing)
        phase += take(pools["legit"], n_legit)
        phase += take(pools["spam"], PHASE_SIZE - n_phishing - n_legit)
        rng.shuffle(phase)
        stream.extend(phase)
    stream_counts = Counter(row["label"] for row in stream)
    n_phishing_train = round(stream_counts["phishing"] * PHISHING_TRAIN_SHARE / (1 - PHISHING_TRAIN_SHARE))
    train_sizes = {"legit": 6_800, "spam": 3_800, "phishing": n_phishing_train}
    train: list[dict] = []
    test: list[dict] = []
    for label, n_train in train_sizes.items():
        pool = pools["reference" if label == "phishing" else label]
        n_test = round((n_train + stream_counts[label]) * TEST_SHARE / (1 - TEST_SHARE))
        test.extend(take(pool, n_test))
        train.extend(take(pool, n_train))
    rng.shuffle(train)
    rng.shuffle(test)
    return {"train": train, "test": test, "stream": stream}


def write_split(path: Path, rows: list[dict]) -> None:
    with path.open("wb") as target, gzip.GzipFile(filename="", fileobj=target, mode="wb", mtime=0) as zipped:
        with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--data-dir", type=Path, default=ML_DIR / "data")
    args = parser.parse_args()
    splits = split_data(unique_pools(args.raw_dir))
    args.data_dir.mkdir(parents=True, exist_ok=True)
    for split, rows in splits.items():
        write_split(args.data_dir / f"{split}.csv.gz", rows)
        print(split, len(rows), dict(Counter(row["label"] for row in rows)), flush=True)
    if sum((args.data_dir / f"{name}.csv.gz").stat().st_size for name in splits) > 50_000_000:
        raise ValueError("Размер подготовленных выборок превышает 50 МБ")


if __name__ == "__main__":
    main()
