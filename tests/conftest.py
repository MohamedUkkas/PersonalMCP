"""Pytest fixtures for the LinkedIn MCP Server test suite."""

import os
import sys
from pathlib import Path

import pytest

# Ensure src/ and every subpackage are importable for bare imports used by the
# modules (e.g. `from logger import logger`, `from config import settings`).
_SRC_ROOT = Path(__file__).resolve().parent.parent / "src"
for _p in [_SRC_ROOT, *[p for p in _SRC_ROOT.iterdir() if p.is_dir()]]:
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


# Set deterministic environment variables BEFORE any project module is imported
# so that pydantic-settings reads them when constructing the `settings`
# singleton at import time.
os.environ["LINKEDIN_TOKEN_ENCRYPTION_KEY"] = "CcQ1WEEeAGBX5eucLBNUKnZObRp8U-M9v_5duu9tvuw="
os.environ["LINKEDIN_CLIENT_ID"] = "test-client-id"
os.environ["LINKEDIN_CLIENT_SECRET"] = "test-client-secret"
os.environ["LINKEDIN_REDIRECT_URI"] = "http://localhost:8765/callback"
os.environ.pop("OPENAI_API_KEY", None)
os.environ.pop("OLLAMA_BASE_URL", None)


@pytest.fixture
def db(tmp_path):
    """Return a Database instance backed by a fresh temp SQLite file."""
    from database import Database

    db_path = tmp_path / "test.db"
    database = Database(db_path=db_path)
    database.initialize()
    yield database
    database.close()


TEST_PIN = "test-pin-1"


@pytest.fixture
def authority(tmp_path):
    """Approval signing key protected by TEST_PIN."""
    from automation.approval_auth import ApprovalAuthority

    auth = ApprovalAuthority(tmp_path / "approval_key.json")
    auth.set_pin(TEST_PIN)
    return auth


@pytest.fixture
def env(monkeypatch):
    """Ensure a clean, deterministic environment for the duration of the test."""
    monkeypatch.setenv("LINKEDIN_TOKEN_ENCRYPTION_KEY", "CcQ1WEEeAGBX5eucLBNUKnZObRp8U-M9v_5duu9tvuw=")
    monkeypatch.setenv("LINKEDIN_CLIENT_ID", "test-client-id")
    monkeypatch.setenv("LINKEDIN_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setenv("LINKEDIN_REDIRECT_URI", "http://localhost:8765/callback")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
