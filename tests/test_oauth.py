"""Tests for LinkedIn OAuth flow."""

from unittest.mock import patch

import pytest

from auth.oauth import LinkedInOAuth
from auth.token_manager import TokenManager


def test_is_configured_when_credentials_set(env):
    oauth = LinkedInOAuth()
    assert oauth.is_configured() is True


def test_get_authorization_url(env):
    oauth = LinkedInOAuth()
    url = oauth.get_authorization_url(state="fixed-state")
    assert "https://www.linkedin.com/oauth/v2/authorization" in url
    assert "client_id=test-client-id" in url
    assert "redirect_uri=http%3A%2F%2Flocalhost%3A8765%2Fcallback" in url
    assert "state=fixed-state" in url
    assert "scope=" in url


def test_get_authorization_url_not_configured(env, monkeypatch):
    monkeypatch.setenv("LINKEDIN_CLIENT_ID", "")
    monkeypatch.setenv("LINKEDIN_CLIENT_SECRET", "")
    oauth = LinkedInOAuth()
    with pytest.raises(RuntimeError):
        oauth.get_authorization_url()


def test_exchange_code_not_configured(env, monkeypatch):
    monkeypatch.setenv("LINKEDIN_CLIENT_ID", "")
    monkeypatch.setenv("LINKEDIN_CLIENT_SECRET", "")
    oauth = LinkedInOAuth()
    with pytest.raises(RuntimeError):
        oauth.exchange_code_for_token("some-code")


@patch("auth.oauth.httpx.Client")
def test_exchange_code_stores_token(mock_client, env, tmp_path, monkeypatch):
    monkeypatch.setenv("LINKEDIN_TOKEN_STORAGE_PATH", str(tmp_path / "token.enc"))
    mock_response = mock_client.return_value.__enter__.return_value.post.return_value
    mock_response.raise_for_status.return_value = None
    mock_response.json.return_value = {
        "access_token": "linkedin-access-token",
        "token_type": "Bearer",
        "expires_in": 3600,
    }

    oauth = LinkedInOAuth()
    oauth.exchange_code_for_token("auth-code-123")

    mock_client.return_value.__enter__.return_value.post.assert_called_once()
    # Token should have been stored encrypted via TokenManager.
    from auth.token_manager import TokenManager

    tm = TokenManager(storage_path=str(tmp_path / "token.enc"))
    assert tm.get_token() == "linkedin-access-token"
