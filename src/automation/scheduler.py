"""Safe SQLite-backed autonomous task scheduler (no ToS-violating LinkedIn actions)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, Optional

from apscheduler.schedulers.background import BackgroundScheduler

from database import Database
from logger import logger
from permissions import RESTRICTED_LINKEDIN_ACTIONS

ALLOWED_SCHEDULED_TASKS = {
    "daily_job_discovery",
    "weekly_career_report",
    "monthly_profile_audit",
    "followup_reminder_check",
    "health_check",
}


class TaskScheduler:
    """Wraps APScheduler and SQLite persistence for safe autonomous routines."""

    def __init__(self, db: Optional[Database] = None) -> None:
        self.db = db or Database()
        self.scheduler = BackgroundScheduler()

    def start(self) -> None:
        if not self.scheduler.running:
            self.scheduler.start()
            logger.info("TaskScheduler started.")

    def shutdown(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
            logger.info("TaskScheduler shut down.")

    def add_job(self, func: Callable[..., Any], trigger: str, **kwargs: Any) -> str:
        job = self.scheduler.add_job(func, trigger, **kwargs)
        logger.info("Scheduled background job: %s", job.id)
        return job.id

    def schedule_routine(
        self,
        task_name: str,
        cron_expression: str,
        next_run: Optional[str] = None,
        payload: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Persist an autonomous safe routine (blocks restricted LinkedIn actions)."""
        name = task_name.strip().lower()
        if name in RESTRICTED_LINKEDIN_ACTIONS or any(
            bad in name for bad in ("send_dm", "auto_message", "bulk_invite", "scrape")
        ):
            return {
                "success": False,
                "status": "permission_required",
                "error": (
                    f"Refusing to schedule '{task_name}'. Automated scheduling may not "
                    "bypass LinkedIn restrictions on messaging, invitations, or scraping."
                ),
            }
        task_id = self.db.save_scheduled_task(
            {
                "task_name": task_name,
                "cron_expression": cron_expression,
                "next_run": next_run or datetime.now(timezone.utc).isoformat(),
                "payload": payload or {},
                "enabled": True,
            }
        )
        return {
            "success": True,
            "status": "completed",
            "task_id": task_id,
            "task_name": task_name,
            "cron_expression": cron_expression,
        }

    def list_routines(self) -> list[dict[str, Any]]:
        return self.db.list_scheduled_tasks()

    def run_due_routines(self, discovery_service=None, monitoring_service=None) -> dict[str, Any]:
        """Execute enabled due routines whose next_run <= now (UTC)."""
        import json as _json

        now_iso = datetime.now(timezone.utc).isoformat()
        executed = []
        for task in self.db.list_scheduled_tasks():
            if not task.get("enabled"):
                continue
            next_run = task.get("next_run")
            if next_run and next_run > now_iso:
                continue
            name = task["task_name"].strip().lower()
            payload = _json.loads(task["payload"]) if task.get("payload") else {}
            if name == "daily_job_discovery" and discovery_service is not None:
                res = discovery_service.discover_jobs(
                    keywords=payload.get("keywords"),
                    locations=payload.get("locations"),
                    limit=int(payload.get("limit", 15)),
                )
                executed.append({"task_id": task["id"], "task_name": name, "status": "completed", "result": {"qualified_count": res["qualified_count"], "new_saved": res["new_saved"]}})
            elif name == "weekly_career_report" and monitoring_service is not None:
                res = monitoring_service.generate_career_report(period="weekly")
                executed.append({"task_id": task["id"], "task_name": name, "status": "completed", "result": {"jobs_discovered_total": res["jobs_discovered_total"], "applications_total": res["applications_total"]}})
            elif name in {"health_check", "followup_reminder_check"} and monitoring_service is not None:
                res = monitoring_service.health_report()
                executed.append({"task_id": task["id"], "task_name": name, "status": "completed", "result": {"alerts": len(res["alerts"]), "due_followups": res["counts"]["due_followups"]}})
            else:
                executed.append({"task_id": task["id"], "task_name": name, "status": "manual_action_required", "result": {"note": "No automated handler registered for this routine."}})
        return {"success": True, "checked_at": now_iso, "executed_count": len(executed), "executed": executed}
