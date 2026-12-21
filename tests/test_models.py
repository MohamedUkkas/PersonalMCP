"""Tests for Pydantic data models."""

import pytest

from models.applications import validate_application_id, validate_status
from models.jobs import validate_job_urn, validate_date as validate_job_date
from models.profile import profile_urn


def test_profile_urn_validator():
    assert profile_urn("urn:li:member:123456789") == "urn:li:member:123456789"


def test_profile_urn_invalid():
    with pytest.raises(ValueError):
        profile_urn("not-a-urn")


def test_validate_job_urn_valid():
    assert validate_job_urn("urn:li:jobPosting:456") == "urn:li:jobPosting:456"


def test_validate_job_urn_invalid():
    with pytest.raises(ValueError):
        validate_job_urn("bad-urn")


def test_validate_application_id_valid():
    assert validate_application_id(1) == 1


def test_validate_application_id_invalid():
    with pytest.raises(ValueError):
        validate_application_id(0)
    with pytest.raises(ValueError):
        validate_application_id(-1)
    with pytest.raises(ValueError):
        validate_application_id("5")


def test_validate_status_valid():
    assert validate_status("applied") == "applied"
    assert validate_status("SAVED") == "saved"
    assert validate_status("Interviewing") == "interviewing"


def test_validate_status_invalid():
    with pytest.raises(ValueError):
        validate_status("not-a-status")


def test_validate_job_date_valid():
    assert validate_job_date("2026-01-01") == "2026-01-01"


def test_validate_job_date_invalid():
    with pytest.raises(ValueError):
        validate_job_date("bad-date")
