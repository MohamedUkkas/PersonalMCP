"""PIN-protected signing of approvals.

An approval only counts if it carries an Ed25519 signature made with a private
key that is encrypted under the user's PIN. The MCP server holds the public key
only, so it can check approvals but cannot create them. The PIN is typed into
the local approval page (``runner.py``) and is never sent through MCP.

This protects against anything acting through this server's tools. It does not
protect against a program with write access to this folder.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from config import settings

MIN_PIN_LENGTH = 6
_SCRYPT = {"n": 2**15, "r": 8, "p": 1}


class ApprovalAuthError(RuntimeError):
    """Raised when an approval cannot be authorised."""


def _message(action_id: str, content_hash: str, decided_at: str) -> bytes:
    return json.dumps(
        {
            "decision": "approved",
            "action_id": action_id,
            "content_hash": content_hash,
            "decided_at": decided_at,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _cipher(pin: str, salt: bytes) -> Fernet:
    key = Scrypt(salt=salt, length=32, **_SCRYPT).derive(pin.encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(key))


class ApprovalAuthority:
    """Creates and checks approval signatures."""

    def __init__(self, key_path: Optional[str | Path] = None) -> None:
        self.key_path = Path(key_path or settings.APPROVAL_KEY_PATH)

    def is_configured(self) -> bool:
        return self.key_path.exists()

    def _load(self) -> dict[str, Any]:
        if not self.is_configured():
            raise ApprovalAuthError("No approval PIN is set. Run: python runner.py set-pin")
        try:
            return json.loads(self.key_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ApprovalAuthError(f"Cannot read the approval key file: {exc}") from exc

    def _private_key(self, pin: str) -> Ed25519PrivateKey:
        data = self._load()
        try:
            raw = _cipher(pin, base64.b64decode(data["salt"])).decrypt(
                data["private_key"].encode("ascii")
            )
        except InvalidToken as exc:
            raise ApprovalAuthError("Wrong PIN.") from exc
        return Ed25519PrivateKey.from_private_bytes(raw)

    def set_pin(self, new_pin: str, current_pin: Optional[str] = None) -> None:
        """Create the signing key, or re-encrypt it under a new PIN."""
        if len(new_pin) < MIN_PIN_LENGTH:
            raise ApprovalAuthError(f"The PIN must have at least {MIN_PIN_LENGTH} characters.")
        if self.is_configured():
            if current_pin is None:
                raise ApprovalAuthError("A PIN is already set. The current PIN is needed to change it.")
            key = self._private_key(current_pin)
        else:
            key = Ed25519PrivateKey.generate()

        salt = os.urandom(16)
        raw_private = key.private_bytes(
            serialization.Encoding.Raw,
            serialization.PrivateFormat.Raw,
            serialization.NoEncryption(),
        )
        raw_public = key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        data = {
            "salt": base64.b64encode(salt).decode("ascii"),
            "private_key": _cipher(new_pin, salt).encrypt(raw_private).decode("ascii"),
            "public_key": base64.b64encode(raw_public).decode("ascii"),
        }
        self.key_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.key_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)  # No-op on Windows.
        except OSError:
            pass
        os.replace(tmp, self.key_path)

    def sign(self, pin: str, action_id: str, content_hash: str, decided_at: str) -> str:
        signature = self._private_key(pin).sign(_message(action_id, content_hash, decided_at))
        return base64.b64encode(signature).decode("ascii")

    def verify(
        self, signature: Optional[str], action_id: str, content_hash: str, decided_at: Optional[str]
    ) -> bool:
        if not signature or not decided_at or not self.is_configured():
            return False
        try:
            public = Ed25519PublicKey.from_public_bytes(base64.b64decode(self._load()["public_key"]))
            public.verify(
                base64.b64decode(signature), _message(action_id, content_hash, decided_at)
            )
            return True
        except (InvalidSignature, ApprovalAuthError, KeyError, ValueError):
            return False
