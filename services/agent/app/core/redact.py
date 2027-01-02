"""Keep API keys out of everything Scout records (TECH_SPEC §11.3): logs, error text, events, the database.

Two layers:
1. **Exact:** every own key in use is registered while its run is in memory, and replaced wherever it appears.
2. **Shapes:** anything that looks like a provider key (Gemini, OpenAI, Anthropic, Groq, Tavily) is replaced
   too, as a safety net for keys we never registered, such as the server's own.

Error messages are the usual way keys leak: some SDKs echo the key, or a URL that contains it, in an exception.
So every place that turns an exception into text goes through error_text().
"""
import logging
import re
import threading
from typing import Any

REDACTED = "[redacted]"
KEY_SHAPES = re.compile(r"AIza[0-9A-Za-z_\-]{30,}|sk-ant-[0-9A-Za-z_\-]{16,}|sk-[0-9A-Za-z_\-]{16,}"
                        r"|gsk_[0-9A-Za-z]{16,}|tvly-[0-9A-Za-z_\-]{12,}")

_secrets: set[str] = set()
_lock = threading.Lock()


def register(secret: str | None) -> None:
    if secret and len(secret) >= 8:                  # a very short "key" would redact ordinary words
        with _lock:
            _secrets.add(secret)


def unregister(secret: str | None) -> None:
    with _lock:
        _secrets.discard(secret)


def redact(text: str) -> str:
    with _lock:
        secrets = sorted(_secrets, key=len, reverse=True)
    for secret in secrets:
        if secret in text:
            text = text.replace(secret, REDACTED)
    return KEY_SHAPES.sub(REDACTED, text)


def redact_obj(value: Any) -> Any:
    """Redact every string inside dicts, lists and tuples (event payloads, error records)."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: redact_obj(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return type(value)(redact_obj(v) for v in value)
    return value


def error_text(error: BaseException, limit: int = 300) -> str:
    """An exception as text that's safe to store: type, then the redacted message, cut to `limit`."""
    return f"{type(error).__name__}: {redact(str(error))[:limit]}"


# ── Logging ──────────────────────────────────────────────────────────────────────────────────────────────────
_formatter = logging.Formatter()
_installed = False


def install_log_redaction() -> None:
    """Redact every log record when it's created, whatever logger or handler it goes to.

    A logging.Filter on the root logger would miss records from child loggers (filters don't propagate), so
    this wraps the record factory instead. The traceback is formatted and redacted here too, because
    handlers format it later from exc_info.
    """
    global _installed
    if _installed:
        return
    previous = logging.getLogRecordFactory()

    def factory(*args, **kwargs) -> logging.LogRecord:
        record = previous(*args, **kwargs)
        try:
            record.msg, record.args = redact(record.getMessage()), ()
        except Exception:                            # a bad format string: keep the record, redact the raw message
            record.msg, record.args = redact(str(record.msg)), ()
        if record.exc_info and record.exc_info[0] is not None:
            record.exc_text = redact(_formatter.formatException(record.exc_info))
            record.exc_info = None
        return record

    logging.setLogRecordFactory(factory)
    _installed = True
