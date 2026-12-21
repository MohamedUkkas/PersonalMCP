"""Core LinkedIn REST API client.

Shared low-level client used by all integration modules. Handles Bearer
token auth (from TokenManager) and the X-Restli-Protocol-Version header
required by LinkedIn v2 APIs.
"""

from __future__ import annotations

from typing import Any, Optional

import httpx

from auth.token_manager import TokenManager
from logger import logger


class LinkedInAPIError(RuntimeError):
    """Raised when a LinkedIn API call fails."""


class LinkedInClient:
    """Thin client over LinkedIn's REST API v2."""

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
        try:
            response = self.client.get(
                f"{self.BASE_URL}{path}", headers=self._headers(), params=params
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            logger.error("LinkedIn API error %s: %s", exc.response.status_code, exc.response.text)
            raise LinkedInAPIError(f"LinkedIn API returned {exc.response.status_code}") from exc
        except httpx.HTTPError as exc:
            logger.error("LinkedIn API request failed: %s", exc)
            raise LinkedInAPIError("LinkedIn API request failed.") from exc

    def post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            response = self.client.post(
                f"{self.BASE_URL}{path}", headers=self._headers(), json=payload
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            logger.error("LinkedIn API error %s: %s", exc.response.status_code, exc.response.text)
            raise LinkedInAPIError(f"LinkedIn API returned {exc.response.status_code}") from exc
        except httpx.HTTPError as exc:
            logger.error("LinkedIn API request failed: %s", exc)
            raise LinkedInAPIError("LinkedIn API request failed.") from exc

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
