"""Logging setup with automatic secret redaction.

A logging Filter scrubs anything that looks like an API key or bearer token
before it is written, so a careless `logger.info(headers)` can't leak secrets.
"""
import logging
import re

_SECRET_PATTERNS = [
    # key=value / key: value style (api_key, api-key, token, secret, password)
    re.compile(r"(?i)((?:api[_-]?key|token|secret|password)\s*[=:]\s*)['\"]?[^\s'\",]+"),
    # Authorization: Bearer xxx
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+"),
    # OpenAI style keys
    re.compile(r"(sk-)[A-Za-z0-9]{8,}"),
]


class RedactSecretsFilter(logging.Filter):
    def __init__(self, extra_secrets: list[str] | None = None) -> None:
        super().__init__()
        # Exact secret values (e.g. the configured Azure key) are also masked.
        self._extra = [s for s in (extra_secrets or []) if s and len(s) >= 6]

    def _redact(self, text: str) -> str:
        for secret in self._extra:
            text = text.replace(secret, "***REDACTED***")
        for pattern in _SECRET_PATTERNS:
            text = pattern.sub(r"\1***REDACTED***", text)
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self._redact(record.getMessage())
        record.args = None
        # logger.exception(...) adds a traceback, which could quote a secret too.
        # Formatting it here (and caching it in exc_text) lets us clean it before output.
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = self._redact(record.exc_text)
        return True


def setup_logging(level: str = "INFO", secrets: list[str] | None = None) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)-8s | %(name)s | %(message)s")
    )
    handler.addFilter(RedactSecretsFilter(secrets))

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)

    # Keep noisy third-party loggers quiet and never log raw HTTP payloads.
    for noisy in ("httpx", "httpx2", "httpcore", "openai", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
