import hashlib


def make_text(subject: str | None, body: str | None) -> str:
    return f"{subject or ''}\n\n{body or ''}"


def fingerprint(subject: str | None, body: str | None) -> str:
    normalized = " ".join(make_text(subject, body).lower().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
