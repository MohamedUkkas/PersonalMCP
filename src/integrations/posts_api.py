"""Posts / UGC API integration for LinkedIn v2."""

from __future__ import annotations

import re
import urllib.parse
from typing import Any, Optional

from integrations.linkedin_client import LinkedInAPIError, LinkedInClient

POST_URN_RE = re.compile(r"^urn:li:(share|ugcPost):\d+$")
ANY_POST_URN_RE = re.compile(r"^urn:li:(activity|share|ugcPost):\d+$")
_POST_LINK_RE = re.compile(r"(activity|share|ugcPost)[:-](\d{10,})")
_RESERVED_RE = re.compile(r"[\\|{}@\[\]()<>*_~]|#(?!\w)")


def post_urn_from(value: str) -> Optional[str]:
    """Return the URN of a post from its URN or its LinkedIn link."""
    value = urllib.parse.unquote((value or "").strip())
    if ANY_POST_URN_RE.match(value):
        return value
    parts = urllib.parse.urlsplit(value)
    host = (parts.hostname or "").lower()
    if host != "linkedin.com" and not host.endswith(".linkedin.com"):
        return None
    match = _POST_LINK_RE.search(parts.path)
    return f"urn:li:{match.group(1)}:{match.group(2)}" if match else None


def escape_commentary(text: str) -> str:
    """Escape LinkedIn's "little" text format so the text shows as written.

    /rest/posts treats these characters as markup. Unescaped, LinkedIn can cut
    the text off. A "#" followed by a word stays, so hashtags keep working.
    """
    return _RESERVED_RE.sub(lambda m: "\\" + m.group(0), text)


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

    def update_post(self, post_urn: str, text: str) -> int:
        """Replace the text of an existing post (requires w_member_social)."""
        if not POST_URN_RE.match(post_urn):
            raise LinkedInAPIError(f"'{post_urn}' is not a LinkedIn post URN.")
        encoded = urllib.parse.quote(post_urn, safe="")
        return self.client.partial_update(
            f"/posts/{encoded}", {"commentary": escape_commentary(text)}
        )

    # LinkedIn's newer /rest endpoints for these two need a partner permission.
    # The older ones accept w_member_social, which every app can get.
    def create_comment(self, actor_urn: str, post_urn: str, text: str) -> dict[str, Any]:
        """Comment on a post as the member."""
        path = f"/socialActions/{urllib.parse.quote(post_urn, safe='')}/comments"
        return self.client.post(
            path, {"actor": actor_urn, "object": post_urn, "message": {"text": text}}
        )

    def create_like(self, actor_urn: str, post_urn: str) -> dict[str, Any]:
        """Like a post as the member."""
        path = f"/socialActions/{urllib.parse.quote(post_urn, safe='')}/likes"
        return self.client.post(path, {"actor": actor_urn, "object": post_urn})

    def create_share(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Legacy share endpoint wrapper."""
        return self.client.post("/shares", payload)
