"""Core LinkedIn REST API client.

Shared low-level client used by all integration modules. Handles Bearer
token auth (from TokenManager) and the X-Restli-Protocol-Version header
required by LinkedIn v2 APIs.
"""

from __future__ import annotations

from typing import Any, Optional

import httpx

from auth.token_manager import TokenManager
from config import settings
from logger import logger


class LinkedInAPIError(RuntimeError):
    """Raised when a LinkedIn API call fails."""


class LinkedInOfflineError(LinkedInAPIError):
    """LinkedIn could not be reached and nothing was sent. Trying again is safe."""


class LinkedInUncertainError(LinkedInAPIError):
    """The request was sent but the outcome is unknown (timeout, 5xx).

    LinkedIn may have carried it out, so it must not be repeated automatically.
    """


class LinkedInClient:
    """Thin client over LinkedIn's REST API v2."""

    BASE_URL = "https://api.linkedin.com/v2"
    REST_BASE_URL = "https://api.linkedin.com/rest"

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

    def _send(self, url: str, headers: dict[str, str], payload: dict[str, Any]) -> httpx.Response:
        try:
            response = self.client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            return response
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            logger.error("LinkedIn API error %s: %s", code, exc.response.text)
            if code >= 500:
                raise LinkedInUncertainError(f"LinkedIn API returned {code}") from exc
            raise LinkedInAPIError(f"LinkedIn API returned {code}") from exc
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            logger.error("Could not connect to LinkedIn: %s", exc)
            raise LinkedInOfflineError("Could not connect to LinkedIn. Nothing was sent.") from exc
        except httpx.HTTPError as exc:
            logger.error("LinkedIn API request failed: %s", exc)
            raise LinkedInUncertainError("The connection to LinkedIn broke during the request.") from exc

    def post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = self._send(f"{self.BASE_URL}{path}", self._headers(), payload)
        try:
            data = response.json() if response.content else {}
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            data = {"data": data}
        # LinkedIn returns the new id in this header, and not always in the body.
        header_id = response.headers.get("x-restli-id")
        if header_id and not data.get("id"):
            data["id"] = header_id
        return data

    def partial_update(self, path: str, changes: dict[str, Any]) -> int:
        """Change fields of an existing entity through the versioned REST API."""
        headers = {
            **self._headers(),
            "X-RestLi-Method": "PARTIAL_UPDATE",
            "Linkedin-Version": settings.LINKEDIN_API_VERSION,
        }
        response = self._send(
            f"{self.REST_BASE_URL}{path}", headers, {"patch": {"$set": changes}}
        )
        return response.status_code

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
