"""Autonomous scheduler MCP tools.

Wraps APScheduler + SQLite persistence for safe autonomous routines. Restricted
LinkedIn actions (messaging, invitations, scraping) can never be scheduled.

Tools:
  - schedule_routine
  - list_routines
  - run_due_routines
  - enable_routine
  - disable_routine
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from automation.scheduler import TaskScheduler, ALLOWED_SCHEDULED_TASKS

SCHEDULER = TaskScheduler()


def register(mcp, db=None, discovery_service=None, monitoring_service=None) -> None:
    """Register all scheduler tools with the FastMCP server."""
    sched = TaskScheduler(db=db) if db is not None else SCHEDULER

    @mcp.tool(
        name="schedule_routine",
        description="Persist an autonomous safe routine (daily job discovery, "
        "weekly career report, monthly profile audit, follow-up reminder check, "
        "health check). Refuses to schedule restricted LinkedIn actions.",
    )
    def schedule_routine(
        task_name: str,
        cron_expression: str,
        next_run: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return sched.schedule_routine(
            task_name=task_name,
            cron_expression=cron_expression,
            next_run=next_run,
            payload=payload or {},
        )

    @mcp.tool(
        name="list_routines",
        description="List all persisted scheduled routines with their cron "
        "expressions, next run times, and enabled status.",
    )
    def list_routines() -> dict[str, Any]:
        routines = sched.list_routines()
        return {
            "success": True,
            "status": "completed",
            "count": len(routines),
            "routines": routines,
        }

    @mcp.tool(
        name="run_due_routines",
        description="Execute all enabled routines whose next_run is due (<= now UTC). "
        "Supports daily_job_discovery, weekly_career_report, health_check, and "
        "followup_reminder_check when services are wired.",
    )
    def run_due_routines() -> dict[str, Any]:
        return sched.run_due_routines(
            discovery_service=discovery_service,
            monitoring_service=monitoring_service,
        )

    @mcp.tool(
        name="enable_routine",
        description="Enable a scheduled routine by id.",
    )
    def enable_routine(task_id: int) -> dict[str, Any]:
        routines = sched.list_routines()
        for r in routines:
            if int(r["id"]) == int(task_id):
                r["enabled"] = True
                sched.db.save_scheduled_task(
                    {
                        "task_name": r["task_name"],
                        "cron_expression": r.get("cron_expression"),
                        "next_run": r.get("next_run"),
                        "payload": r.get("payload"),
                        "enabled": True,
                    }
                )
                return {
                    "success": True,
                    "status": "completed",
                    "task_id": task_id,
                    "message": "Routine enabled.",
                }
        return {
            "success": False,
            "status": "failed",
            "message": f"Routine {task_id} not found.",
        }

    @mcp.tool(
        name="disable_routine",
        description="Disable a scheduled routine by id.",
    )
    def disable_routine(task_id: int) -> dict[str, Any]:
        routines = sched.list_routines()
        for r in routines:
            if int(r["id"]) == int(task_id):
                r["enabled"] = False
                sched.db.save_scheduled_task(
                    {
                        "task_name": r["task_name"],
                        "cron_expression": r.get("cron_expression"),
                        "next_run": r.get("next_run"),
                        "payload": r.get("payload"),
                        "enabled": False,
                    }
                )
                return {
                    "success": True,
                    "status": "completed",
                    "task_id": task_id,
                    "message": "Routine disabled.",
                }
        return {
            "success": False,
            "status": "failed",
            "message": f"Routine {task_id} not found.",
        }

    @mcp.tool(
        name="allowed_routines",
        description="Return the list of routine names that are safe to schedule "
        "(excludes restricted LinkedIn actions).",
    )
    def allowed_routines() -> dict[str, Any]:
        return {
            "success": True,
            "status": "completed",
            "allowed_routines": sorted(ALLOWED_SCHEDULED_TASKS),
        }
