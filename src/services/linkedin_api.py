"""LinkedIn API client wrapper.

Provides typed methods for calling LinkedIn's public REST APIs. All
requests require a valid OAuth access token stored via TokenManager.
Tokens are never exposed to the LLM; only this service layer reads them.

If LinkedIn credentials are not configured, methods raise a clear error
so callers can degrade gracefully to mock/demo behavior.
"""

from __future__ import annotations

from typing import Any, Optional

import httpx

from auth.token_manager import TokenManager
from config import settings
from logger import logger


class LinkedInAPIError(RuntimeError):
    """Raised when a LinkedIn API call fails."""


class LinkedInAPIClient:
    """Thin client over LinkedIn's REST API."""

    BASE_URL = "https://api.linkedin.com/v2"

    def __init__(self, token_manager: Optional[TokenManager] = None) -> None:
        self.token_manager = token_manager or TokenManager()
        self._client: Optional[httpx.Client] = None

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=30.0)
        return self._client

    def _headers(self) -> dict[str, str]:
        token = self.token_manager.get_token()
        if not token:
            raise LinkedInAPIError(
                "No LinkedIn access token stored. Complete OAuth flow first."
            )
        return {
            "Authorization": f"Bearer {token}",
            "X-Restli-Protocol-Version": "2.0.0",
            "Content-Type": "application/json",
        }

    def get(self, path: str, params: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """Perform a GET request to the LinkedIn API."""
        try:
            response = self.client.get(
                f"{self.BASE_URL}{path}",
                headers=self._headers(),
                params=params,
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            logger.error("LinkedIn API error %s: %s", exc.response.status_code, exc.response.text)
            raise LinkedInAPIError(
                f"LinkedIn API returned {exc.response.status_code}"
            ) from exc
        except httpx.HTTPError as exc:
            logger.error("LinkedIn API request failed: %s", exc)
            raise LinkedInAPIError("LinkedIn API request failed.") from exc

    def post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Perform a POST request to the LinkedIn API."""
        try:
            response = self.client.post(
                f"{self.BASE_URL}{path}",
                headers=self._headers(),
                json=payload,
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            logger.error("LinkedIn API error %s: %s", exc.response.status_code, exc.response.text)
            raise LinkedInAPIError(
                f"LinkedIn API returned {exc.response.status_code}"
            ) from exc
        except httpx.HTTPError as exc:
            logger.error("LinkedIn API request failed: %s", exc)
            raise LinkedInAPIError("LinkedIn API request failed.") from exc

    # ---------------------------------------------------------------
    # Profile endpoints
    # ---------------------------------------------------------------
    def get_my_profile(self) -> dict[str, Any]:
        """Fetch the authenticated member's profile.

        Prefers LinkedIn's OpenID Connect ``/userinfo`` endpoint (supported by
        standard apps with ``openid profile email`` scopes) and falls back to
        the legacy ``/me`` endpoint if ``/userinfo`` is unavailable.
        """
        try:
            return self.get("/userinfo")
        except LinkedInAPIError as exc:
            if "403" in str(exc) or "404" in str(exc):
                logger.info("Falling back from /userinfo to legacy /me endpoint.")
                return self.get(
                    "/me?projection=(id,firstName,lastName,headline,location,"
                    "industry,summary,profilePicture,publicProfileUrl)"
                )
            raise

    def get_profile(self, urn: str) -> dict[str, Any]:
        """Fetch a public profile by URN."""
        return self.get(f"/{urn}")

    # ---------------------------------------------------------------
    # Job endpoints (note: these require specific LinkedIn product access)
    # ---------------------------------------------------------------
    def search_jobs(self, params: dict[str, Any]) -> dict[str, Any]:
        """Search jobs using LinkedIn's job search API."""
        return self.get("/jobSearch", params=params)

    # ---------------------------------------------------------------
    # Share / content endpoints
    # ---------------------------------------------------------------
    def create_share(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Create a LinkedIn share (post). Requires w_member_social."""
        return self.post("/shares", payload)

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
