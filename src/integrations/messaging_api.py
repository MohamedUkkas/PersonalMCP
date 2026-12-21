"""Messaging API integration for LinkedIn v2.

LinkedIn's public REST API does not expose the inbox/messaging endpoints for
individual members. This module declares the surface and gracefully reports
the limitation.
"""

from __future__ import annotations

from typing import Any, Optional

from integrations.linkedin_client import LinkedInClient


class MessagingAPI:
    """LinkedIn messaging endpoints (not available via public API)."""

    def __init__(self, client: Optional[LinkedInClient] = None) -> None:
        self.client = client or LinkedInClient()

    def send_message(self, recipient_urn: str, text: str) -> dict[str, Any]:
        return {
            "status": "not_available_via_public_api",
            "message": "LinkedIn messaging is not exposed by the public REST API.",
            "recipient_urn": recipient_urn,
            "body": text,
        }
