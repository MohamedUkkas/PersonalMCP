"""Input validation helpers for MCP tool arguments."""

from __future__ import annotations

import re
from typing import Any, Optional


# LinkedIn URNs look like urn:li:member:123456789 or urn:li:organization:123456789
URN_PATTERN = re.compile(r"^urn:li:(member|organization|jobPosting):\d+$")
# Basic URL validation
URL_PATTERN = re.compile(r"^https?://[^\s/$.?#].[^\s]*$")
# ISO date strings YYYY-MM-DD
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def validate_linkedin_urn(value: Any, field_name: str = "urn") -> str:
    """Validate that the value is a LinkedIn URN."""
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    if not URN_PATTERN.match(value):
        raise ValueError(
            f"{field_name} must be a valid LinkedIn URN "
            "(e.g. urn:li:member:123456789)"
        )
    return value


def validate_url(value: Any, field_name: str = "url") -> str:
    """Validate that the value is an HTTP/HTTPS URL."""
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    if not URL_PATTERN.match(value):
        raise ValueError(f"{field_name} must be a valid HTTP or HTTPS URL")
    return value


def validate_date(value: Any, field_name: str = "date") -> str:
    """Validate that the value is a YYYY-MM-DD date string."""
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    if not DATE_PATTERN.match(value):
        raise ValueError(f"{field_name} must be in YYYY-MM-DD format")
    return value


def validate_optional_str(value: Any, field_name: str = "value") -> Optional[str]:
    """Return None if value is None/empty, otherwise return the string."""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    return value


def validate_positive_int(value: Any, field_name: str = "value") -> int:
    """Validate a positive integer."""
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{field_name} must be an integer")
    if value <= 0:
        raise ValueError(f"{field_name} must be greater than 0")
    return value


def validate_non_negative_int(value: Any, field_name: str = "value") -> int:
    """Validate a non-negative integer."""
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{field_name} must be an integer")
    if value < 0:
        raise ValueError(f"{field_name} must be greater than or equal to 0")
    return value


def validate_non_empty_string(value: Any, field_name: str = "value") -> str:
    """Validate that the value is a non-empty string."""
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    if not value.strip():
        raise ValueError(f"{field_name} must not be empty")
    return value
