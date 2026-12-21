"""Application logging configuration."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from config import settings


def setup_logging() -> logging.Logger:
    """Configure logging and return the root logger for the application."""
    log_level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)

    log_path: Path = settings.LOG_FILE
    log_path.parent.mkdir(parents=True, exist_ok=True)

    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(log_path, encoding="utf-8"),
            logging.StreamHandler(sys.stderr),
        ],
    )

    logger = logging.getLogger("linkedin_mcp")
    logger.setLevel(log_level)
    return logger


# Initialize on import so all modules can use logging.getLogger(__name__).
logger = setup_logging()
