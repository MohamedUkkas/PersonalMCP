"""Posts / UGC API integration for LinkedIn v2."""

from __future__ import annotations

from typing import Any, Optional

from integrations.linkedin_client import LinkedInAPIError, LinkedInClient


class PostsAPI:
    """LinkedIn post publishing endpoints (requires w_member_social)."""

    def __init__(self, client: Optional[LinkedInClient] = None) -> None:
        self.client = client or LinkedInClient()

    def get_member_urn(self) -> Optional[str]:
        """Resolve authenticated member URN via OpenID Connect /v2/userinfo."""
        info = self.client.get("/userinfo")
        sub = info.get("sub")
        return f"urn:li:person:{sub}" if sub else None

    def create_ugc_post(self, author_urn: str, text: str, visibility: str = "PUBLIC") -> dict[str, Any]:
        """Publish a text post via LinkedIn /v2/ugcPosts (requires w_member_social)."""
        payload = {
            "author": author_urn,
            "lifecycleState": "PUBLISHED",
            "specificContent": {
                "com.linkedin.ugc.ShareContent": {
                    "shareCommentary": {"text": text},
                    "shareMediaCategory": "NONE",
                }
            },
            "visibility": {"com.linkedin.ugc.MemberNetworkVisibility": visibility},
        }
        return self.client.post("/ugcPosts", payload)

    def create_share(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Legacy share endpoint wrapper."""
        return self.client.post("/shares", payload)
