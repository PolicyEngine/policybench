"""Redact credential-shaped text before it enters diagnostics or provenance."""

import re
from typing import Any

_MASK = "[REDACTED]"
_PRIVATE_KEY = re.compile(
    r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----.*?"
    r"(?:-----END (?:[A-Z0-9]+ )*PRIVATE KEY-----|\Z)",
    re.DOTALL,
)
# Only match userinfo in the authority. Keep revisions such as /repo@main.
_USERINFO = re.compile(r"(://)[^/?#\s]+@")
_BEARER = re.compile(r"(\bBearer\s+)[a-z0-9._~+/%=-]+", re.IGNORECASE)
_KEY = re.compile(
    r"\b(?:sk-|xai-|hf_|gsk_|AIza|gh[pousr]_|github_pat_)[a-zA-Z0-9_-]{8,}"
    r"|\beyJ[\w-]+\.[\w-]+\.[\w-]+"
)
# Also cover opaque values identified by a header, query parameter or field.
_FIELD = (
    r"(?:[\w-]+[_-])?"
    r"(?:api[-_]?key|token|secret|password|signature|credential)"
)
_ASSIGNMENT = re.compile(
    rf"""((?<![\w-]){_FIELD}['"]?\s*[:=]\s*['"]?|[?&]key=)[^\s'"&,;}}\[\]]+""",
    re.IGNORECASE,
)


def redact(value: Any) -> Any:
    """Return a sanitized copy of a string or JSON value, preserving structure."""
    if isinstance(value, dict):
        return {
            redact(name): _MASK
            if isinstance(item, str) and re.fullmatch(_FIELD, name, re.IGNORECASE)
            else redact(item)
            for name, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    if not isinstance(value, str):
        return value

    text = _PRIVATE_KEY.sub(_MASK, value)
    text = _USERINFO.sub(r"\1" + _MASK + "@", text)
    text = _BEARER.sub(r"\1" + _MASK, text)
    text = _ASSIGNMENT.sub(r"\1" + _MASK, text)
    return _KEY.sub(_MASK, text)
