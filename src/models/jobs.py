"""Pydantic models for job data."""

from __future__ import annotations

from datetime import date
from typing import Any, Optional

from pydantic import BaseModel, Field


class JobBase(BaseModel):
    """Shared job fields."""

    title: Optional[str] = None
    company: Optional[str] = None
    location: Optional[str] = None
    description: Optional[str] = None
    experience_level: Optional[str] = None
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    salary_currency: Optional[str] = "USD"
    is_remote: Optional[bool] = None
    job_url: Optional[str] = None
    job_urn: Optional[str] = None


class JobListing(JobBase):
    """A job posting as returned by discovery tools."""

    source: str = "linkedin"
    posted_date: Optional[date] = None
    application_deadline: Optional[date] = None


class JobSearchFilters(BaseModel):
    """Filters for job search."""

    location: Optional[str] = None
    experience_level: Optional[str] = None
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    remote_only: Optional[bool] = None
    keywords: Optional[str] = None


class JobMatchResult(BaseModel):
    """Result of matching a resume with a job description."""

    match_score: Optional[int] = Field(default=None, ge=0, le=100)
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    summary: str = Field(default_factory=str)


class JobAnalysis(BaseModel):
    """Result of analyzing a job description."""

    key_requirements: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    experience_level: Optional[str] = None
    responsibilities: list[str] = Field(default_factory=list)
    company_culture_indicators: list[str] = Field(default_factory=list)


def validate_job_urn(value: Any) -> str:
    """Validate a LinkedIn job URN."""
    from utils.validators import validate_linkedin_urn

    return validate_linkedin_urn(value, "job_urn")


def validate_date(value: Any) -> str:
    """Validate a date string."""
    from utils.validators import validate_date

    return validate_date(value, "date")
