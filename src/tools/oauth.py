"""LinkedIn OAuth 2.0 MCP tools.

Tools:
  - oauth_authorize_url
  - oauth_exchange_code
  - oauth_token_status

Access tokens are encrypted at rest and never exposed to the LLM. These tools
only orchestrate the flow and report non-secret status.
"""

from __future__ import annotations

from typing import Any

from auth.oauth import LinkedInOAuth
from auth.token_manager import TokenManager


def register(mcp, db=None) -> None:
    """Register all OAuth tools with the FastMCP server."""

    @mcp.tool(
        name="oauth_authorize_url",
        description="Build the LinkedIn OAuth 2.0 authorization URL. The user visits "
        "this URL to grant permissions; after approval, LinkedIn returns an "
        "authorization code to be exchanged via oauth_exchange_code.",
    )
    def oauth_authorize_url(state: str | None = None) -> dict[str, Any]:
        oauth = LinkedInOAuth()
        if not oauth.is_configured():
            return {
                "success": False,
                "status": "permission_required",
                "message": (
                    "LinkedIn OAuth credentials not configured. Set "
                    "LINKEDIN_CLIENT_ID and LINKEDIN_CLIENT_SECRET in .env."
                ),
            }
        url = oauth.get_authorization_url(state=state)
        return {
            "success": True,
            "status": "completed",
            "authorization_url": url,
            "message": "Visit the authorization URL, then exchange the returned code with oauth_exchange_code.",
        }

    @mcp.tool(
        name="oauth_exchange_code",
        description="Exchange a LinkedIn OAuth authorization code for an access "
        "token. The token is encrypted and stored at rest; it is never returned "
        "to the LLM.",
    )
    def oauth_exchange_code(authorization_code: str) -> dict[str, Any]:
        oauth = LinkedInOAuth()
        try:
            result = oauth.exchange_code_for_token(authorization_code)
            return {
                "success": True,
                "status": "completed",
                "message": result.get("message", "Access token obtained and stored."),
            }
        except Exception as exc:  # pragma: no cover - network/auth dependent
            return {
                "success": False,
                "status": "failed",
                "message": f"Token exchange failed: {exc}",
            }

    @mcp.tool(
        name="oauth_token_status",
        description="Return non-secret OAuth token health metadata (presence, type, "
        "expiry, days remaining, scope). Never returns the access token itself.",
    )
    def oauth_token_status() -> dict[str, Any]:
        tm = TokenManager()
        meta = tm.get_token_metadata()
        return {
            "success": True,
            "status": "completed",
            "oauth_configured": LinkedInOAuth().is_configured(),
            "token": meta,
        }
