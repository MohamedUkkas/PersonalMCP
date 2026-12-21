"""Profile API integration for LinkedIn v2."""

from __future__ import annotations

from typing import Any, Optional

from integrations.linkedin_client import LinkedInClient, LinkedInAPIError
from utils.validators import validate_linkedin_urn


class ProfileAPI:
    """LinkedIn profile endpoints (r_liteprofile / r_emailaddress)."""

    def __init__(self, client: Optional[LinkedInClient] = None) -> None:
        self.client = client or LinkedInClient()

    def get_my_profile(self) -> dict[str, Any]:
        """Fetch the authenticated member's basic profile."""
        return self.client.get(
            "/me?projection=(id,firstName,lastName,headline,location,industry,summary,profilePicture,publicProfileUrl)"
        )

    def get_profile(self, urn: str) -> dict[str, Any]:
        """Fetch a public profile by URN."""
        validate_linkedin_urn(urn)
        return self.client.get(f"/{urn}")
