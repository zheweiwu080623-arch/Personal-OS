"""Small redaction boundary shared by Pigeon services and receipts."""
from __future__ import annotations

import re
import logging
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

REDACTED = "[REDACTED]"
LOCAL_PATH_REDACTED = "[LOCAL_PATH_REDACTED]"
SECRET_KEY_RE = re.compile(
    r"(?:api[_-]?key|access[_-]?token|refresh[_-]?token|developer[_-]?token|"
    r"user[_-]?token|token|password|passwd|authorization|session|cookie|secret|key)$",
    re.IGNORECASE,
)
PATH_KEY_RE = re.compile(r"(?:path|file|filename|attachment|outbox|directory|dir)$", re.IGNORECASE)
URL_KEY_RE = re.compile(r"(?:url|uri|endpoint|href)$", re.IGNORECASE)
SECRET_QUERY_RE = re.compile(
    r"^(?:token|access_token|refresh_token|api_key|apikey|key|secret|password|"
    r"signature|sig|auth|authorization|x-amz-signature)$", re.IGNORECASE,
)

_AUTH_HEADER = re.compile(r"(?im)\b(authorization\s*[:=]\s*)(?:bearer\s+)?[^\s,;]+")
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
_KEY_VALUE = re.compile(
    r"""(?ix)
    \b(api[_-]?key|access[_-]?token|refresh[_-]?token|developer[_-]?token|
       user[_-]?token|token|password|passwd|secret|authorization|session[_-]?cookie)
    \s*[:=]\s*(?:"[^"]*"|'[^']*'|[^\s,;&]+)
    """
)
_URL_USERINFO = re.compile(r"(?i)(\b[a-z][a-z0-9+.-]*://)([^/\s@]+)@")
_SECRET_QUERY_TEXT = re.compile(
    r"(?i)([?&](?:token|access_token|refresh_token|api_key|apikey|key|secret|password|"
    r"signature|sig|auth|authorization|x-amz-signature)=)[^&\s]+"
)
_WINDOWS_PATH = re.compile(r"(?i)\b[A-Z]:\\(?:[^\\/:*?\"<>|\r\n]+\\)*[^\\/:*?\"<>|\r\n]*")
_HOME_PATH = re.compile(r"(?i)(?:/Users/|/home/|[A-Z]:\\Users\\)[^ \t\r\n\"'<>]+")
_STACK_PATH = re.compile(r'(?i)(File\s+")[^"]+(",\s*line\s+\d+)')


def redact_url(value: str) -> str:
    raw = str(value or "")
    try:
        parts = urlsplit(raw)
        if not parts.scheme or not parts.netloc:
            return _URL_USERINFO.sub(r"\1[REDACTED]@", raw)
        host = parts.hostname or ""
        port = f":{parts.port}" if parts.port else ""
        userinfo = ""
        if parts.username is not None or parts.password is not None:
            userinfo = "[REDACTED]@"
        query = []
        for key, val in parse_qsl(parts.query, keep_blank_values=True):
            query.append((key, REDACTED if SECRET_QUERY_RE.match(key) else val))
        return urlunsplit((
            parts.scheme, userinfo + host + port, parts.path,
            urlencode(query, doseq=True), parts.fragment,
        ))
    except ValueError:
        return _URL_USERINFO.sub(r"\1[REDACTED]@", raw)


def redact_text(value) -> str:
    text = str(value if value is not None else "")
    text = _STACK_PATH.sub(r"\1[LOCAL_PATH_REDACTED]\2", text)
    text = _AUTH_HEADER.sub(r"\1" + REDACTED, text)
    text = _BEARER.sub("Bearer " + REDACTED, text)
    text = _KEY_VALUE.sub(lambda m: f"{m.group(1)}={REDACTED}", text)
    text = _URL_USERINFO.sub(r"\1[REDACTED]@", text)
    text = _SECRET_QUERY_TEXT.sub(r"\1[REDACTED]", text)
    text = _HOME_PATH.sub(LOCAL_PATH_REDACTED, text)
    text = _WINDOWS_PATH.sub(LOCAL_PATH_REDACTED, text)
    return text


def redact_headers(headers) -> dict:
    out = {}
    for key, value in dict(headers or {}).items():
        out[str(key)] = REDACTED if SECRET_KEY_RE.search(str(key)) else redact_text(value)
    return out


def redact_object(value, *, depth: int = 0, max_depth: int = 8):
    if depth >= max_depth:
        return REDACTED
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            text_key = str(key)
            if SECRET_KEY_RE.search(text_key):
                out[text_key] = REDACTED
            elif PATH_KEY_RE.search(text_key) and isinstance(item, str):
                out[text_key] = LOCAL_PATH_REDACTED
            elif URL_KEY_RE.search(text_key) and isinstance(item, str):
                out[text_key] = redact_url(item)
            else:
                out[text_key] = redact_object(item, depth=depth + 1, max_depth=max_depth)
        return out
    if isinstance(value, (list, tuple)):
        return [redact_object(item, depth=depth + 1, max_depth=max_depth) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


def redact_exception(exc: BaseException, *, limit: int = 300) -> str:
    message = f"{type(exc).__name__}: {exc}"
    return redact_text(message)[:max(40, int(limit))]


class RedactionFilter(logging.Filter):
    """Redact normal log messages while preserving level and exception type."""

    def filter(self, record):
        try:
            message = record.getMessage()
            record.msg = redact_text(message)
            record.args = ()
        except Exception:
            record.msg = REDACTED
            record.args = ()
        return True
