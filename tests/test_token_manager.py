"""Tests for encrypted token storage (TokenManager)."""

import tempfile
from pathlib import Path

from auth.token_manager import TokenManager


def test_store_and_get_token(tmp_path):
    storage = tmp_path / "token.enc"
    tm = TokenManager(storage_path=str(storage))
    tm.store_token("access-token-123", {"token_type": "Bearer", "expires_in": 3600})
    assert tm.get_token() == "access-token-123"


def test_get_token_missing_returns_none(tmp_path):
    storage = tmp_path / "missing.enc"
    tm = TokenManager(storage_path=str(storage))
    assert tm.get_token() is None


def test_delete_token(tmp_path):
    storage = tmp_path / "token.enc"
    tm = TokenManager(storage_path=str(storage))
    tm.store_token("tok", {})
    assert storage.exists()
    assert tm.delete_token() is True
    assert storage.exists() is False
    assert tm.delete_token() is False


def test_token_encrypted_at_rest(tmp_path):
    storage = tmp_path / "token.enc"
    tm = TokenManager(storage_path=str(storage))
    tm.store_token("secret-token", {})
    raw = storage.read_bytes()
    assert b"secret-token" not in raw


def test_is_authenticated(tmp_path, monkeypatch):
    from auth.token_manager import TokenManager

    storage = tmp_path / "token.enc"
    tm = TokenManager(storage_path=str(storage))
    assert tm.is_authenticated() is False
    tm.store_token("tok", {})
    assert tm.is_authenticated() is True
