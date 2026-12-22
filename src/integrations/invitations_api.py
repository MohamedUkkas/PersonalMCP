"""Invitations API integration for LinkedIn v2.

LinkedIn's public REST API does not expose connection invitations for
individual members. This module declares the surface and gracefully reports
the limitation.
"""

from __future__ import annotations

from typing import Any, Optional

from integrations.linkedin_client import LinkedInClient


class InvitationsAPI:
    """LinkedIn invitation endpoints (not available via public API)."""

    def __init__(self, client: Optional[LinkedInClient] = None) -> None:
        self.client = client or LinkedInClient()

    def send_invitation(self, profile_urn: str, message: str) -> dict[str, Any]:
        return {
            "status": "not_available_via_public_api",
            "message": "LinkedIn invitations are not exposed by the public REST API.",
            "profile_urn": profile_urn,
            "draft_message": message,
        }
