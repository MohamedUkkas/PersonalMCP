"""Analytics API integration for LinkedIn v2.

LinkedIn's public REST API does not expose post/profile analytics for most
members (that data lives in LinkedIn Page Analytics / Marketing Developer
Platform, which requires paid product access). This module declares the
endpoints and gracefully surfaces the limitation.
"""

from __future__ import annotations

from typing import Any, Optional

from integrations.linkedin_client import LinkedInClient


class AnalyticsAPI:
    """LinkedIn analytics endpoints (best-effort; often unavailable via public API)."""

    def __init__(self, client: Optional[LinkedInClient] = None) -> None:
        self.client = client or LinkedInClient()

    def profile_analytics(self, urn: str) -> dict[str, Any]:
        return {
            "status": "not_available_via_public_api",
            "message": "Profile analytics are not exposed by LinkedIn's public REST API.",
        }

    def post_analytics(self, post_urn: str) -> dict[str, Any]:
        return {
            "status": "not_available_via_public_api",
            "message": "Post analytics are not exposed by LinkedIn's public REST API.",
        }
