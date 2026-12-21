"""Monitoring and notifications MCP tools.

Tools:
  - health_report
  - capability_matrix
  - list_notifications
  - generate_career_report
  - backup_database
"""

from __future__ import annotations

from typing import Any

from auth.token_manager import TokenManager
from database import Database
from permissions import PermissionRegistry
from services.monitoring_service import MonitoringService

MONITORING = MonitoringService(db=Database())  # fallback; overridden in register


def register(mcp, db=None, token_manager=None) -> None:
    """Register all monitoring tools with the FastMCP server."""
    dbh = db if db is not None else Database()
    tm = token_manager or TokenManager()
    mon = MonitoringService(db=dbh, token_manager=tm)
    reg = PermissionRegistry(token_manager=tm)

    @mcp.tool(
        name="health_report",
        description="Return live system health: auth/token status, pending approvals, "
        "due follow-ups, discovered jobs, workflow status, alerts, counts, and "
        "capability matrix. Never exposes secrets or invents unavailable metrics.",
    )
    def health_report() -> dict[str, Any]:
        return mon.health_report()

    @mcp.tool(
        name="capability_matrix",
        description="Return the live capability matrix distinguishing real, optional, "
        "and restricted API integrations (OAuth, publishing, job boards, web search, "
        "messaging, invitations, analytics). Persisted to integration_permissions.",
    )
    def capability_matrix() -> dict[str, Any]:
        matrix = reg.get_capability_matrix(db=dbh)
        return {
            "success": True,
            "status": "completed",
            "count": len(matrix),
            "capabilities": matrix,
        }

    @mcp.tool(
        name="list_notifications",
        description="List system notifications (health alerts, approval requests, "
        "publishing failures, workflow errors). Optionally unread only.",
    )
    def list_notifications(unread_only: bool = False, limit: int = 50) -> dict[str, Any]:
        notifications = dbh.list_notifications(unread_only=unread_only, limit=limit)
        return {
            "success": True,
            "status": "completed",
            "count": len(notifications),
            "notifications": notifications,
        }

    @mcp.tool(
        name="generate_career_report",
        description="Generate an honest daily/weekly/monthly career report from real "
        "SQLite data (jobs discovered, applications, network contacts, drafts, "
        "approvals). Flags external metrics that are unavailable via public API.",
    )
    def generate_career_report(period: str = "weekly") -> dict[str, Any]:
        return mon.generate_career_report(period=period)

    @mcp.tool(
        name="backup_database",
        description="Create an atomic SQLite backup of the local database to the "
        "configured backup directory. Returns the backup file path.",
    )
    def backup_database() -> dict[str, Any]:
        try:
            dest = dbh.backup_database()
            return {
                "success": True,
                "status": "completed",
                "backup_path": dest,
                "message": "Database backed up successfully.",
            }
        except Exception as exc:  # pragma: no cover - defensive
            return {
                "success": False,
                "status": "failed",
                "message": f"Backup failed: {exc}",
            }
