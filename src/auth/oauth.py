"""LinkedIn OAuth 2.0 authorization flow.

Handles the authorization code grant flow used to obtain access tokens
from LinkedIn's OAuth 2.0 API. Access tokens are NEVER exposed to the LLM.
"""

from __future__ import annotations

import httpx
import os
import secrets
import urllib.parse
from typing import Optional

from config import Settings
from auth.token_manager import TokenManager
from logger import logger


class LinkedInOAuth:
    """Manages the OAuth 2.0 authorization code grant for LinkedIn."""

    AUTHORIZATION_BASE_URL = "https://www.linkedin.com/oauth/v2/authorization"
    TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
    DEFAULT_SCOPES = [
        "openid",
        "profile",
        "email",
        "w_member_social",
    ]

    def __init__(self) -> None:
        # Read fresh settings so live environment overrides (e.g. in tests via
        # monkeypatch) take effect rather than relying on the cached singleton.
        current = Settings()
        self.client_id = current.LINKEDIN_CLIENT_ID
        self.client_secret = current.LINKEDIN_CLIENT_SECRET
        self.redirect_uri = current.LINKEDIN_REDIRECT_URI

    def is_configured(self) -> bool:
        """Return True if OAuth client credentials are configured."""
        return bool(self.client_id and self.client_secret)

    def get_authorization_url(self, state: Optional[str] = None) -> str:
        """Build the LinkedIn authorization URL for the user to visit.

        The user must be redirected to this URL to grant permissions.
        After approval, LinkedIn redirects back to the redirect_uri with
        an authorization code.
        """
        if not self.is_configured():
            raise RuntimeError(
                "LinkedIn OAuth is not configured. Set LINKEDIN_CLIENT_ID "
                "and LINKEDIN_CLIENT_SECRET in your environment."
            )

        if state is None:
            state = secrets.token_urlsafe(32)

        params = {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "scope": " ".join(self.DEFAULT_SCOPES),
            "state": state,
        }

        query = urllib.parse.urlencode(params)
        return f"{self.AUTHORIZATION_BASE_URL}?{query}"

    def exchange_code_for_token(self, authorization_code: str) -> dict:
        """Exchange an authorization code for an access token.

        This makes a server-to-server call to LinkedIn's token endpoint.
        The returned token is stored encrypted via TokenManager and is
        never returned to the LLM directly.
        """
        if not self.is_configured():
            raise RuntimeError("LinkedIn OAuth is not configured.")

        storage_path = os.environ.get("LINKEDIN_TOKEN_STORAGE_PATH")
        token_manager = TokenManager(storage_path=storage_path)

        data = {
            "grant_type": "authorization_code",
            "code": authorization_code,
            "redirect_uri": self.redirect_uri,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        }

        try:
            with httpx.Client(timeout=30.0) as client:
                response = client.post(self.TOKEN_URL, data=data)
                response.raise_for_status()
                token_data = response.json()
        except httpx.HTTPError as exc:
            logger.error("OAuth token exchange failed: %s", exc)
            raise RuntimeError("Failed to exchange authorization code for token.") from exc

        access_token = token_data.get("access_token")
        if not access_token:
            raise RuntimeError("No access token returned from LinkedIn.")

        token_manager.store_token(access_token, token_data)
        logger.info("Access token stored successfully (token not logged).")
        return {"status": "success", "message": "Access token obtained and stored."}
