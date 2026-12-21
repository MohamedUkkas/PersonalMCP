"""Encrypted storage for LinkedIn OAuth access tokens.

Tokens are encrypted at rest using Fernet (symmetric encryption) with a
key derived from a passphrase or stored in an environment variable.
Tokens are never exposed to the LLM.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from typing import Any, Optional

from cryptography.fernet import Fernet

from config import settings
from logger import logger


class TokenManager:
    """Encrypt/decrypt and persist LinkedIn OAuth tokens."""

    def __init__(self, storage_path: Optional[str | Path] = None) -> None:
        self.storage_path = Path(storage_path or settings.TOKEN_STORAGE_PATH)
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        self._fernet: Optional[Fernet] = None

    @property
    def fernet(self) -> Fernet:
        if self._fernet is None:
            key = self._load_or_create_key()
            self._fernet = Fernet(key)
        return self._fernet

    def _load_or_create_key(self) -> bytes:
        """Load an existing encryption key or create a new one.

        The key can be provided via LINKEDIN_TOKEN_ENCRYPTION_KEY env var
        (base64-encoded 32 bytes). Otherwise a key file is generated next
        to the token store.
        """
        env_key = os.environ.get("LINKEDIN_TOKEN_ENCRYPTION_KEY")
        if env_key:
            return env_key.encode("utf-8")

        key_path = self.storage_path.with_suffix(".key")
        if key_path.exists():
            return key_path.read_bytes()

        key = Fernet.generate_key()
        key_path.write_bytes(key)
        # Restrict permissions on the key file (Unix only; no-op on Windows).
        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass
        logger.info("Generated new encryption key at %s", key_path)
        return key

    def store_token(self, access_token: str, token_data: dict) -> None:
        """Store the encrypted token payload to disk."""
        payload = {
            "access_token": access_token,
            "token_type": token_data.get("token_type", "Bearer"),
            "expires_in": token_data.get("expires_in"),
            "scope": token_data.get("scope"),
            "obtained_at": datetime.now(timezone.utc).isoformat(),
        }
        encrypted = self.fernet.encrypt(json.dumps(payload).encode("utf-8"))
        self.storage_path.write_bytes(encrypted)
        logger.info("Encrypted token stored at %s", self.storage_path)

    def _read_payload(self) -> Optional[dict[str, Any]]:
        if not self.storage_path.exists():
            return None
        try:
            encrypted = self.storage_path.read_bytes()
            decrypted = self.fernet.decrypt(encrypted)
            return json.loads(decrypted.decode("utf-8"))
        except Exception as exc:  # pragma: no cover - defensive
            logger.error("Failed to decrypt stored token: %s", exc)
            return None

    def get_token(self) -> Optional[str]:
        """Retrieve and decrypt the stored access token.

        Returns None if no token is stored. The token is returned to the
        caller (internal service layer) but never to the LLM.
        """
        payload = self._read_payload()
        return payload.get("access_token") if payload else None

    def get_token_metadata(self) -> dict[str, Any]:
        """Return non-secret token health metadata (never returns access_token)."""
        payload = self._read_payload()
        if not payload or not payload.get("access_token"):
            return {
                "has_token": False,
                "token_type": None,
                "obtained_at": None,
                "expires_in": None,
                "expires_at": None,
                "is_expired": None,
                "days_remaining": None,
                "scope": None,
            }
        obtained_raw = payload.get("obtained_at")
        expires_in = payload.get("expires_in")
        expires_at = None
        is_expired = None
        days_remaining = None
        if obtained_raw and isinstance(expires_in, (int, float)):
            try:
                obtained_dt = datetime.fromisoformat(obtained_raw)
                if obtained_dt.tzinfo is None:
                    obtained_dt = obtained_dt.replace(tzinfo=timezone.utc)
                exp_dt = obtained_dt + timedelta(seconds=float(expires_in))
                expires_at = exp_dt.isoformat()
                remaining = (exp_dt - datetime.now(timezone.utc)).total_seconds()
                is_expired = remaining <= 0
                days_remaining = round(remaining / 86400.0, 2)
            except ValueError:
                pass
        return {
            "has_token": True,
            "token_type": payload.get("token_type", "Bearer"),
            "obtained_at": obtained_raw,
            "expires_in": expires_in,
            "expires_at": expires_at,
            "is_expired": is_expired,
            "days_remaining": days_remaining,
            "scope": payload.get("scope"),
        }

    def delete_token(self) -> bool:
        """Delete the stored token file."""
        if self.storage_path.exists():
            self.storage_path.unlink()
            return True
        return False

    def is_authenticated(self) -> bool:
        """Return True if a valid token is currently stored."""
        return self.get_token() is not None
