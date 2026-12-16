"""Скачивание исходных корпусов Enron-Spam и Jose Nazario."""

import argparse
import hashlib
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen


RAW_DIR = Path(__file__).resolve().parents[1] / "raw"
ENRON = tuple(f"enron{i}.tar.gz" for i in range(1, 7))
NAZARIO_REFERENCE = tuple(f"phishing{i}.mbox" for i in range(3))
NAZARIO_DRIFT = ("phishing-2022", "phishing-2024", "phishing-2025")
ENRON_URLS = (
    "https://www2.aueb.gr/users/ion/data/enron-spam/preprocessed/",
    "https://www.aueb.gr/users/ion/data/enron-spam/preprocessed/",
)
NAZARIO_URL = "https://www.monkey.org/~jose/phishing/"


def download(path: Path, bases: tuple[str, ...], use_curl: bool) -> None:
    if path.exists():
        return
    with NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".part", delete=False) as target:
        partial = Path(target.name)
    errors = []
    for base in bases:
        url = base + path.name
        try:
            if use_curl:
                subprocess.run(
                    ["curl", "--fail", "--silent", "--show-error", "--location", "--retry", "2",
                     "--proto", "=https", "--max-time", "600", "--output", str(partial), url],
                    check=True,
                )
            else:
                request = Request(url, headers={"User-Agent": "MailGuard dataset downloader/1.0"})
                with urlopen(request, timeout=90) as response, partial.open("wb") as target:
                    shutil.copyfileobj(response, target)
            with partial.open("rb") as source:
                magic = source.read(5)
            expected = b"\x1f\x8b" if path.name in ENRON else b"From "
            if not magic.startswith(expected):
                raise ValueError(f"Неожиданный формат файла {path.name}")
            partial.replace(path)
            return
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            errors.append(f"{url}: {error}")
        finally:
            partial.unlink(missing_ok=True)
    raise RuntimeError("\n".join(errors))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--curl", action="store_true", help="использовать системный curl для HTTPS")
    args = parser.parse_args()
    args.raw_dir.mkdir(parents=True, exist_ok=True)
    sources = {name: ENRON_URLS for name in ENRON}
    sources.update({name: (NAZARIO_URL,) for name in NAZARIO_REFERENCE + NAZARIO_DRIFT})
    with ThreadPoolExecutor(max_workers=8) as pool:
        downloads = {name: pool.submit(download, args.raw_dir / name, urls, args.curl) for name, urls in sources.items()}
        for name, result in downloads.items():
            path = args.raw_dir / name
            result.result()
            with path.open("rb") as source:
                print(f"{hashlib.file_digest(source, 'sha256').hexdigest()}  {name}", flush=True)


if __name__ == "__main__":
    main()
