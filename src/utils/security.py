"""Security utilities for the LinkedIn MCP Server.

Centralizes security-relevant helpers: token redaction so access tokens are
never logged or exposed to the LLM, URL validation for redirect URIs, and
safe error message formatting.
"""

from __future__ import annotations

import re
from typing import Optional

from utils.validators import validate_url


# Matches common access-token-like values so they can be redacted from logs.
TOKEN_REDACTION_PATTERNS = [
    re.compile(r"access[_-]?token['\"]?\s*[:=]\s*['\"]([^'\"]+)['\"]", re.IGNORECASE),
    re.compile(r"Bearer\s+([A-Za-z0-9\-_.]+)"),
    re.compile(r"(?i)linkedin[_-]?access[_-]?token['\"]?\s*[:=]\s*['\"]([^'\"]+)['\"]"),
]


def redact_tokens(text: str) -> str:
    """Return *text* with any embedded access tokens replaced by [REDACTED]."""
    result = text
    for pattern in TOKEN_REDACTION_PATTERNS:
        result = pattern.sub("[REDACTED]", result)
    return result


def redact_token_in_headers(headers: dict[str, str]) -> dict[str, str]:
    """Return a copy of *headers* with Authorization values redacted."""
    redacted: dict[str, str] = {}
    for key, value in headers.items():
        if key.lower() == "authorization":
            redacted[key] = "Bearer [REDACTED]"
        else:
            redacted[key] = value
    return redacted


def is_safe_redirect_uri(uri: Optional[str]) -> bool:
    """Return True if *uri* is an allowed redirect target (http/https only)."""
    if not uri:
        return False
    try:
        validate_url(uri)
    except ValueError:
        return False
    return uri.lower().startswith(("http://", "https://"))


def mask_token(token: Optional[str]) -> str:
    """Return a short, safe mask of *token* for diagnostic messages."""
    if not token:
        return "<none>"
    if len(token) <= 8:
        return "[REDACTED]"
    return f"{token[:4]}...{token[-4:]} ({len(token)} chars)"

