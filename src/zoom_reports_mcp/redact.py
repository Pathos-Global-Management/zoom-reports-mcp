"""Redact credentials before they can reach a log line or a printed summary."""

import logging
import re

_BEARER = re.compile(r"(?i)\bBearer\s+\S+")
_BASIC = re.compile(r"(?i)\bBasic\s+\S+")
_JWT = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")

_secrets: list[str] = []
_installed = False


def register_secret(value: str | None) -> None:
    if not value:
        return
    text = value.strip()
    if len(text) < 8 or text in _secrets:
        return
    _secrets.append(text)


def redact_text(text: str) -> str:
    redacted = text
    for secret in _secrets:
        redacted = redacted.replace(secret, "[redacted]")
    redacted = _BEARER.sub("Bearer [redacted]", redacted)
    redacted = _BASIC.sub("Basic [redacted]", redacted)
    redacted = _JWT.sub("[redacted]", redacted)
    return redacted


def redact_email(email: str) -> str:
    text = email.strip()
    if not text:
        return "(no email)"
    if "@" not in text:
        return text[:1] + "***"
    local, domain = text.split("@", 1)
    initial = local[:1] if local else ""
    return f"{initial}***@{domain}"


def redact_name(name: str) -> str:
    parts = [part for part in name.split() if part]
    if not parts:
        return "(no name)"
    return " ".join(part[:1] + "***" for part in parts)


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_text(record.getMessage())
        record.args = ()
        return True


def install_redacting_log_filter() -> None:
    global _installed
    if _installed:
        return
    redact_filter = RedactFilter()
    logging.getLogger().addFilter(redact_filter)
    for name in ("httpx", "httpcore"):
        logger = logging.getLogger(name)
        logger.addFilter(redact_filter)
        logger.setLevel(logging.WARNING)
    logging.getLogger("zoom_reports_mcp").addFilter(redact_filter)
    _installed = True
