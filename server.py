"""LinkedIn AI MCP Server entry point.

Registers all MCP tools and serves over STDIO transport for compatibility
with Claude Desktop and other MCP clients.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure src/ and every subpackage are importable when running server.py
# directly. Modules use bare imports (e.g. `from logger import logger`), so each
# subdirectory must be on sys.path.
_SRC_ROOT = Path(__file__).resolve().parent / "src"
_SRC_SUBDIRS = [p for p in _SRC_ROOT.iterdir() if p.is_dir()]
for _p in [_SRC_ROOT, *_SRC_SUBDIRS]:
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from fastmcp import FastMCP

from auth.oauth import LinkedInOAuth
from auth.token_manager import TokenManager
from automation.scheduler import TaskScheduler
from config import settings
from database import Database
from logger import logger
from services.discovery_service import DiscoveryService
from services.monitoring_service import MonitoringService
from tools import register_all

# Initialize core components.
db = Database()
db.initialize()

oauth = LinkedInOAuth()
token_manager = TokenManager()

# Cross-cutting autonomous services.
discovery_service = DiscoveryService(db=db)
monitoring_service = MonitoringService(db=db, token_manager=token_manager)

# Autonomous task scheduler (APScheduler + SQLite persistence).
scheduler = TaskScheduler(db=db)
scheduler.start()

# Register default safe routines (daily discovery, weekly report, health check).
scheduler.schedule_routine(
    task_name="daily_job_discovery",
    cron_expression="0 9 * * *",
    payload={"keywords": ["ai", "machine learning", "data science", "python", "intern"], "locations": ["remote", "india", "bangalore", "chennai", "germany", "uae"], "limit": 15},
)
scheduler.schedule_routine(
    task_name="weekly_career_report",
    cron_expression="0 9 * * 1",
    payload={"period": "weekly"},
)
scheduler.schedule_routine(
    task_name="health_check",
    cron_expression="0 */6 * * *",
    payload={},
)

# Run due routines every minute.
from datetime import datetime, timezone

def _tick() -> None:
    now = datetime.now(timezone.utc).isoformat()
    try:
        result = scheduler.run_due_routines(
            discovery_service=discovery_service,
            monitoring_service=monitoring_service,
        )
        if result["executed_count"] > 0:
            logger.info("Scheduler tick: %d routine(s) executed", result["executed_count"])
    except Exception as exc:  # pragma: no cover - defensive
        logger.error("Scheduler tick failed: %s", exc)

scheduler.add_job(_tick, "interval", minutes=1, id="scheduler_tick")

# Create the FastMCP server instance.
mcp = FastMCP(
    name=settings.APP_NAME,
    version=settings.APP_VERSION,
)

# Register all MCP tool modules.
register_all(
    mcp,
    db=db,
    discovery_service=discovery_service,
    monitoring_service=monitoring_service,
    token_manager=token_manager,
)

# Health-check / info tool so clients can verify the server is reachable.
@mcp.tool(name="server_info", description="Return server metadata and capability status.")
def server_info() -> dict:
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "oauth_configured": oauth.is_configured(),
        "authenticated": token_manager.is_authenticated(),
        "database": str(settings.DATABASE_URL),
        "transport": "stdio",
    }


def main() -> None:
    """Run the MCP server over STDIO transport."""
    logger.info(
        "Starting %s v%s over STDIO", settings.APP_NAME, settings.APP_VERSION
    )
    if not oauth.is_configured():
        logger.warning(
            "LinkedIn OAuth credentials not configured. Set LINKEDIN_CLIENT_ID "
            "and LINKEDIN_CLIENT_SECRET to enable real API access."
        )
    if not token_manager.is_authenticated():
        logger.warning(
            "No LinkedIn access token stored. Run the OAuth flow to enable "
            "authenticated API calls."
        )

    mcp.run(transport="stdio")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logger.info("Server stopped by user.")
        sys.exit(0)
    except Exception as exc:  # pragma: no cover - defensive
        logger.exception("Server crashed: %s", exc)
        sys.exit(1)
