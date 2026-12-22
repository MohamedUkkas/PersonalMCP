"""Configuration handling using pydantic-settings.

Loads environment variables from a .env file and provides typed settings
accessible throughout the project.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from pydantic import ConfigDict, Field, model_validator
from pydantic_settings import BaseSettings


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = ConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )
    # Application metadata
    APP_NAME: str = "linkedin-mcp-server"
    APP_VERSION: str = "0.1.0"

    # OAuth credentials (required for real LinkedIn integration)
    LINKEDIN_CLIENT_ID: Optional[str] = None
    LINKEDIN_CLIENT_SECRET: Optional[str] = None
    LINKEDIN_REDIRECT_URI: str = "http://localhost:8080/callback"

    # Token storage configuration
    TOKEN_STORAGE_PATH: Path = Field(
        default=Path("./data/tokens.enc"),
        validation_alias="LINKEDIN_TOKEN_STORAGE_PATH",
    )

    # AI configuration
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3"
    OPENAI_API_KEY: Optional[str] = None
    OPENAI_BASE_URL: Optional[str] = None
    OPENAI_MODEL: str = "gpt-4o"

    # Optional permitted web-search API keys for autonomous discovery
    TAVILY_API_KEY: Optional[str] = None
    BRAVE_SEARCH_API_KEY: Optional[str] = None

    # Database & backups
    DATABASE_URL: str = "./data/linkedin_mcp.db"
    BACKUP_DIR: Path = Path("./data/backups")
    USER_TIMEZONE: str = "Asia/Kolkata"

    # Local approval page (served by runner.py, reachable from this computer only)
    APPROVAL_KEY_PATH: Path = Path("./data/approval_key.json")
    APPROVAL_PORT: int = 8787

    # Your mailbox (python runner.py connect-email). Used to send approved emails and
    # to read LinkedIn's notification emails and replies.
    EMAIL_ACCOUNT_PATH: Path = Path("./data/email_account.enc")
    EMAIL_DAILY_LIMIT: int = 20
    # Only files in this folder can be attached to emails or uploaded in the browser.
    UPLOADS_DIR: Path = Path("./data/uploads")
    BROWSER_PROFILE_DIR: Path = Path("./data/browser_profile")

    # A scheduled post that is later than this (computer was off) is not published.
    SCHEDULED_POST_MAX_DELAY_MINUTES: int = 120

    # Version header for LinkedIn's /rest APIs (YYYYMM). LinkedIn retires each
    # version after about a year and then answers HTTP 426.
    LINKEDIN_API_VERSION: str = "202611"

    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_FILE: Path = Path("./data/server.log")

    # Rate limiting
    LINKEDIN_RATE_LIMIT: int = 60  # requests per minute

    @model_validator(mode="after")
    def ensure_token_path_exists(self) -> "Settings":
        # Resolve relative paths against PROJECT_ROOT so launching from any
        # working directory (e.g. Claude Desktop MSIX) still uses the repo.
        if not self.TOKEN_STORAGE_PATH.is_absolute():
            self.TOKEN_STORAGE_PATH = (PROJECT_ROOT / self.TOKEN_STORAGE_PATH).resolve()
        if not self.LOG_FILE.is_absolute():
            self.LOG_FILE = (PROJECT_ROOT / self.LOG_FILE).resolve()
        if not self.BACKUP_DIR.is_absolute():
            self.BACKUP_DIR = (PROJECT_ROOT / self.BACKUP_DIR).resolve()
        if not self.APPROVAL_KEY_PATH.is_absolute():
            self.APPROVAL_KEY_PATH = (PROJECT_ROOT / self.APPROVAL_KEY_PATH).resolve()
        for name in ("EMAIL_ACCOUNT_PATH", "UPLOADS_DIR", "BROWSER_PROFILE_DIR"):
            path = getattr(self, name)
            if not path.is_absolute():
                setattr(self, name, (PROJECT_ROOT / path).resolve())
        if self.DATABASE_URL != ":memory:" and not Path(self.DATABASE_URL).is_absolute():
            self.DATABASE_URL = str((PROJECT_ROOT / self.DATABASE_URL).resolve())
        # Ensure the parent directory exists for token storage.
        self.TOKEN_STORAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
        return self

    @property
    def approval_url(self) -> str:
        return f"http://127.0.0.1:{self.APPROVAL_PORT}/"


# Export a singleton for easy import elsewhere.
settings = Settings()
