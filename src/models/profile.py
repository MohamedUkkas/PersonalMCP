"""Pydantic models for LinkedIn profile data."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class ProfileBase(BaseModel):
    """Shared profile fields."""

    first_name: Optional[str] = None
    last_name: Optional[str] = None
    headline: Optional[str] = None
    location: Optional[str] = None
    industry: Optional[str] = None
    summary: Optional[str] = None
    picture_url: Optional[str] = None
    public_profile_url: Optional[str] = None


class ProfileInfo(ProfileBase):
    """Full profile information returned by get_profile_information."""

    urn: str = Field(..., description="LinkedIn member URN")
    connections_count: Optional[int] = None
    followers_count: Optional[int] = None


class ProfileAnalysis(BaseModel):
    """Result of analyze_linkedin_profile."""

    overall_score: int = Field(..., ge=0, le=100)
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
    keyword_suggestions: list[str] = Field(default_factory=list)


class ProfessionalHeadline(BaseModel):
    """Generated professional headline options."""

    headlines: list[str] = Field(default_factory=list)


class AboutSection(BaseModel):
    """Generated about section."""

    about_section: str = Field(default_factory=str)


class ProfileImprovements(BaseModel):
    """Suggested profile improvements."""

    improvements: list[str] = Field(default_factory=list)


class ProfileKeywords(BaseModel):
    """Suggested profile keywords."""

    keywords: list[str] = Field(default_factory=list)


class ProfileUpdate(BaseModel):
    """Request to update profile information (officially supported fields only)."""

    headline: Optional[str] = None
    summary: Optional[str] = None
    location: Optional[str] = None
    industry: Optional[str] = None


class ProfileUpdateResult(BaseModel):
    """Result of a profile update attempt."""

    success: bool
    message: str
    updated_fields: list[str] = Field(default_factory=list)


def profile_urn(value: Any) -> str:
    """Validate and coerce a LinkedIn profile URN."""
    from utils.validators import validate_linkedin_urn

    return validate_linkedin_urn(value, "profile_urn")
