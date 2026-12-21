"""Tests for input validators."""

import pytest

from utils.validators import (
    validate_date,
    validate_linkedin_urn,
    validate_non_empty_string,
    validate_non_negative_int,
    validate_optional_str,
    validate_positive_int,
    validate_url,
)


def test_validate_linkedin_urn_valid():
    assert validate_linkedin_urn("urn:li:member:123456789") == "urn:li:member:123456789"


def test_validate_linkedin_urn_invalid():
    with pytest.raises(ValueError):
        validate_linkedin_urn("not-a-urn")
    with pytest.raises(ValueError):
        validate_linkedin_urn("urn:li:person:abc123")  # person not allowed, must be digits
    with pytest.raises(ValueError):
        validate_linkedin_urn("")


def test_validate_url_valid():
    assert validate_url("https://linkedin.com/in/foo") == "https://linkedin.com/in/foo"


def test_validate_url_invalid():
    with pytest.raises(ValueError):
        validate_url("not-a-url")


def test_validate_date_valid():
    assert validate_date("2026-01-01") == "2026-01-01"


def test_validate_date_invalid():
    with pytest.raises(ValueError):
        validate_date("01-01-2026")
    with pytest.raises(ValueError):
        validate_date("not-a-date")


def test_validate_positive_int():
    assert validate_positive_int(5) == 5
    with pytest.raises(ValueError):
        validate_positive_int(0)
    with pytest.raises(ValueError):
        validate_positive_int(-3)
    with pytest.raises(ValueError):
        validate_positive_int("10")


def test_validate_non_negative_int():
    assert validate_non_negative_int(0) == 0
    assert validate_non_negative_int(5) == 5
    with pytest.raises(ValueError):
        validate_non_negative_int(-1)
    with pytest.raises(ValueError):
        validate_non_negative_int("5")


def test_validate_optional_str():
    assert validate_optional_str(None) is None
    assert validate_optional_str("") is None
    assert validate_optional_str("hello") == "hello"


def test_validate_non_empty_string():
    assert validate_non_empty_string("hello") == "hello"
    with pytest.raises(ValueError):
        validate_non_empty_string("")
    with pytest.raises(ValueError):
        validate_non_empty_string(None)
