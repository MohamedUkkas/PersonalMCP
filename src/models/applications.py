"""Pydantic models for job application data."""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field


class ApplicationBase(BaseModel):
    """Shared application fields."""

    job_title: str = Field(..., description="Title of the job applied for")
    company: str = Field(..., description="Company name")
    job_url: Optional[str] = None
    application_date: Optional[date] = None
    status: str = Field(default="saved")
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None
    notes: Optional[str] = None


class ApplicationCreate(ApplicationBase):
    """Fields needed to create a new application record."""


class ApplicationRecord(ApplicationBase):
    """Stored application record with database identifiers."""

    id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ApplicationStatusUpdate(BaseModel):
    """Request to update application status."""

    status: str = Field(
        ...,
        description="New status (e.g. saved, applied, interviewing, offer, rejected)",
    )


class CoverLetter(BaseModel):
    """Generated cover letter content."""

    cover_letter: str = Field(default_factory=str)


class JobSpecificResume(BaseModel):
    """Generated resume tailored to a specific job."""

    resume_content: str = Field(default_factory=str)


class ApplicationChecklist(BaseModel):
    """Generated checklist for an application."""

    checklist: list[str] = Field(default_factory=list)


class ApplicationFollowup(BaseModel):
    """Generated follow-up message."""

    followup_message: str = Field(default_factory=str)


class ApplicationUpdateResult(BaseModel):
    """Result of an application status update."""

    success: bool
    message: str
    application_id: int


def validate_application_id(value: int) -> int:
    """Validate an application id."""
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError("application_id must be an integer")
    if value <= 0:
        raise ValueError("application_id must be greater than 0")
    return value


def validate_status(value: str) -> str:
    """Validate an application status string."""
    allowed = {
        "saved",
        "applied",
        "interviewing",
        "offer",
        "rejected",
        "withdrawn",
    }
    if value.lower() not in allowed:
        raise ValueError(
            f"status must be one of: {', '.join(sorted(allowed))}"
        )
    return value.lower()
