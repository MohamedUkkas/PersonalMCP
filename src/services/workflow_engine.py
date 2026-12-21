"""Local workflow/automation engine.

Supports scheduled tasks, reminders, and duplicate detection using SQLite.
Runs entirely locally — no external automation, no mass messaging, no
scraping.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from database import Database
from logger import logger


class WorkflowEngine:
    """Manages scheduled workflow tasks and reminders."""

    def __init__(self, db: Optional[Database] = None) -> None:
        self.db = db or Database()

    def schedule_task(
        self,
        task_name: str,
        cron_expression: Optional[str] = None,
        payload: Optional[dict[str, Any]] = None,
        enabled: bool = True,
    ) -> int:
        """Record a scheduled task in the database."""
        next_run = self._compute_next_run(cron_expression) if cron_expression else None
        return self.db.save_scheduled_task(
            {
                "task_name": task_name,
                "cron_expression": cron_expression,
                "next_run": next_run,
                "payload": payload,
                "enabled": enabled,
            }
        )

    def list_tasks(self) -> list[dict[str, Any]]:
        return self.db.list_scheduled_tasks()

    def check_duplicate_application(self, job_title: str, company: str) -> bool:
        """Return True if an application for the same job/company already exists."""
        applications = self.db.list_applications()
        for app in applications:
            if (
                app.get("job_title", "").lower() == job_title.lower()
                and app.get("company", "").lower() == company.lower()
            ):
                return True
        return False

    def check_duplicate_saved_job(self, job_title: str, company: str) -> bool:
        """Return True if the job is already saved."""
        jobs = self.db.list_saved_jobs()
        for job in jobs:
            if (
                job.get("job_title", "").lower() == job_title.lower()
                and job.get("company", "").lower() == company.lower()
            ):
                return True
        return False

    def get_due_tasks(self) -> list[dict[str, Any]]:
        """Return scheduled tasks whose next_run is in the past (or unset)."""
        now = datetime.utcnow().isoformat()
        tasks = self.db.list_scheduled_tasks()
        due = []
        for task in tasks:
            if not task.get("enabled"):
                continue
            next_run = task.get("next_run")
            if not next_run or next_run <= now:
                due.append(task)
        return due

    def _compute_next_run(self, cron_expression: str) -> Optional[str]:
        """Best-effort next-run computation.

        For an MVP we store the cron expression and leave execution to an
        external scheduler (cron/systemd) or a simple loop. A full cron
        iterator is intentionally out of scope to avoid heavy deps.
        """
        # Placeholder: return None so the task runs on next tick.
        return None
