"""SQLite-backed scheduler for safe routines (no automated LinkedIn messaging)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from config import settings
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

RETRY_AFTER = timedelta(minutes=30)

_WEEKDAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _parse_cron(expression: str) -> CronTrigger:
    """Build a trigger from a standard 5-field cron expression in the user's timezone.

    APScheduler counts weekdays from Monday=0 but cron counts from Sunday=0, so
    "0 9 * * 1" would run on Tuesday. Numbers are changed to names to avoid that.
    """
    fields = (expression or "").split()
    if len(fields) != 5:
        raise ValueError("A schedule needs 5 fields, for example '0 9 * * *' for every day at 09:00.")
    days = []
    for part in fields[4].lower().split(","):
        base, slash, step = part.partition("/")
        if base != "*":
            base = "-".join(
                _WEEKDAYS[int(d)] if d.isdigit() and int(d) <= 7 else d for d in base.split("-")
            )
        if base.startswith("sun-") and base != "sun-sun":
            # Sunday is the last day for APScheduler, so a range cannot start there.
            days.extend(["sun", "mon-" + base.split("-")[1] + slash + step])
        else:
            days.append(base + slash + step)
    fields[4] = ",".join(days)
    return CronTrigger.from_crontab(" ".join(fields), timezone=ZoneInfo(settings.USER_TIMEZONE))


def next_cron_run(expression: str, after: Optional[datetime] = None) -> str:
    """Return the next run after ``after`` as a UTC ISO string."""
    after = after or datetime.now(timezone.utc)
    trigger = _parse_cron(expression)
    # Passing the previous fire time makes the result strictly later than it.
    upcoming = trigger.get_next_fire_time(after, after)
    if upcoming is None:
        raise ValueError(f"The schedule '{expression}' never runs.")
    return upcoming.astimezone(timezone.utc).isoformat()


def _to_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo(settings.USER_TIMEZONE))
    return parsed.astimezone(timezone.utc)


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

    def _find(self, name: str) -> Optional[dict[str, Any]]:
        return next(
            (t for t in self.db.list_scheduled_tasks() if t["task_name"].strip().lower() == name), None
        )

    def schedule_routine(
        self,
        task_name: str,
        cron_expression: str,
        next_run: Optional[str] = None,
        payload: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Create a routine, or change it if one with this name exists.

        Without ``next_run`` the first run is right away, then on schedule.
        """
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
        if name not in ALLOWED_SCHEDULED_TASKS:
            return {
                "success": False,
                "status": "failed",
                "error": (
                    f"Unknown routine '{task_name}'. Available: {sorted(ALLOWED_SCHEDULED_TASKS)}. "
                    "To schedule a post use schedule_post."
                ),
            }
        try:
            next_cron_run(cron_expression)
            first_run = (_to_utc(next_run) if next_run else datetime.now(timezone.utc)).isoformat()
        except ValueError as exc:
            return {"success": False, "status": "failed", "error": str(exc)}

        data = {
            "cron_expression": cron_expression,
            "next_run": first_run,
            "payload": payload or {},
            "enabled": True,
        }
        existing = self._find(name)
        if existing:
            task_id = int(existing["id"])
            self.db.update_scheduled_task(task_id, data)
        else:
            task_id = self.db.save_scheduled_task({"task_name": name, **data})
        return {
            "success": True,
            "status": "completed",
            "task_id": task_id,
            "task_name": name,
            "cron_expression": cron_expression,
            "timezone": settings.USER_TIMEZONE,
            "next_run": first_run,
            "updated_existing": bool(existing),
        }

    def ensure_defaults(self) -> None:
        """Remove duplicates left by older versions and add missing default routines.

        Existing routines keep the user's schedule and on/off choice.
        """
        self._remove_duplicates()
        defaults: list[tuple[str, str, dict[str, Any]]] = [
            (
                "daily_job_discovery",
                "0 9 * * *",
                {
                    "keywords": ["ai", "machine learning", "data science", "python", "intern"],
                    "locations": ["remote", "india", "bangalore", "chennai", "germany", "uae"],
                    "limit": 15,
                },
            ),
            ("weekly_career_report", "0 9 * * 1", {"period": "weekly"}),
            ("health_check", "0 */6 * * *", {}),
        ]
        for name, cron, payload in defaults:
            if self._find(name) is None:
                self.schedule_routine(name, cron, payload=payload)

    def _remove_duplicates(self) -> None:
        """Older versions added a new row on every start and every on/off change."""
        groups: dict[str, list[dict[str, Any]]] = {}
        for task in self.db.list_scheduled_tasks():
            groups.setdefault(task["task_name"].strip().lower(), []).append(task)
        for name, tasks in groups.items():
            if name not in ALLOWED_SCHEDULED_TASKS or len(tasks) < 2:
                continue
            tasks.sort(key=lambda t: t["id"])
            keep = tasks[-1]
            for task in tasks[:-1]:
                self.db.delete_scheduled_task(task["id"])
            # Turning a routine off did not work before, so honour that choice now.
            if any(not t["enabled"] for t in tasks) and keep["enabled"]:
                self.db.update_scheduled_task(keep["id"], {"enabled": False})
                self.db.add_notification(
                    "scheduler",
                    f"Routine {name} is off",
                    "You turned it off earlier but it kept running. Ask Claude to enable it if you want it.",
                )
            logger.info("Removed %d duplicate rows of routine %s", len(tasks) - 1, name)

    def set_enabled(self, task_id: int, enabled: bool) -> bool:
        task = next((t for t in self.db.list_scheduled_tasks() if t["id"] == int(task_id)), None)
        if not task:
            return False
        updates: dict[str, Any] = {"enabled": enabled}
        if enabled and not task["enabled"]:
            try:  # Continue with the next regular run, not with the missed ones.
                updates["next_run"] = next_cron_run(task["cron_expression"])
            except ValueError:
                pass
        return self.db.update_scheduled_task(int(task_id), updates)

    def list_routines(self) -> list[dict[str, Any]]:
        return self.db.list_scheduled_tasks()

    def run_due_routines(self, discovery_service=None, monitoring_service=None) -> dict[str, Any]:
        """Run enabled routines that are due, once each, and set their next run."""
        now = datetime.now(timezone.utc)
        executed = []
        for task in self.db.list_scheduled_tasks():
            if not task.get("enabled"):
                continue
            name = task["task_name"].strip().lower()
            try:
                if task.get("next_run") and _to_utc(task["next_run"]) > now:
                    continue
                upcoming = next_cron_run(task["cron_expression"], now)
            except ValueError as exc:
                self.db.update_scheduled_task(task["id"], {"enabled": False})
                message = f"Turned off because its schedule is not valid: {exc}"
                self.db.add_notification("scheduler", f"Routine {name} is off", message, "error")
                executed.append({"task_id": task["id"], "task_name": name, "status": "failed", "result": {"error": message}})
                continue
            # The server and the runner both check. Only one of them gets the run.
            if not self.db.claim_scheduled_task(task["id"], task.get("next_run"), upcoming):
                continue
            try:
                payload = json.loads(task["payload"]) if task.get("payload") else {}
                status, result = self._run(name, payload, discovery_service, monitoring_service)
            except Exception as exc:
                logger.exception("Routine %s failed", name)
                status, result = "failed", {"error": str(exc)}
                self.db.add_notification("scheduler", f"Routine {name} failed", str(exc), "error")
            if status == "failed":  # For example no internet yet after waking up.
                retry = min(upcoming, (now + RETRY_AFTER).isoformat())
                if self.db.claim_scheduled_task(task["id"], upcoming, retry):
                    upcoming = retry
            executed.append(
                {"task_id": task["id"], "task_name": name, "status": status, "result": result, "next_run": upcoming}
            )
        return {
            "success": True,
            "checked_at": now.isoformat(),
            "executed_count": len(executed),
            "executed": executed,
        }

    def _run(self, name: str, payload: dict[str, Any], discovery, monitoring) -> tuple[str, dict[str, Any]]:
        if name == "daily_job_discovery" and discovery is not None:
            res = discovery.discover_jobs(
                keywords=payload.get("keywords"),
                locations=payload.get("locations"),
                limit=int(payload.get("limit", 15)),
            )
            errors = res.get("source_errors") or []
            if res["new_saved"]:
                top = "; ".join(f"{j['title']} at {j['company']}" for j in res["jobs"] if j.get("is_new"))
                self.db.add_notification("jobs", f"{res['new_saved']} new job(s) found", top[:500])
            if errors:
                failed = ", ".join(e["source"] for e in errors)
                self.db.add_notification("jobs", "Some job boards could not be reached", failed, "warning")
            return ("failed" if errors and not res["total_fetched"] else "completed"), {
                "qualified_count": res["qualified_count"],
                "new_saved": res["new_saved"],
                "source_errors": errors,
            }
        if name == "weekly_career_report" and monitoring is not None:
            res = monitoring.generate_career_report(period="weekly")
            self.db.add_notification(
                "report",
                "Weekly career report",
                f"{res['jobs_qualified']} matching jobs, {res['applications_total']} applications, "
                f"{res['network_contacts_total']} contacts, {res['due_followups_today']} follow-ups due.",
            )
            return "completed", {
                "jobs_discovered_total": res["jobs_discovered_total"],
                "applications_total": res["applications_total"],
            }
        if name == "followup_reminder_check":
            due = self.db.list_due_network_followups(
                datetime.now(ZoneInfo(settings.USER_TIMEZONE)).date().isoformat()
            )
            if due:
                names = ", ".join(c["name"] for c in due[:10])
                self.db.add_notification("networking", f"{len(due)} follow-up(s) due", names)
            return "completed", {"due_followups": len(due)}
        if name == "health_check" and monitoring is not None:
            res = monitoring.health_report()
            return "completed", {
                "alerts": len(res["alerts"]),
                "due_followups": res["counts"]["due_followups"],
            }
        if name == "monthly_profile_audit":
            self.db.add_notification(
                "profile",
                "Time for your monthly profile check",
                "Paste your headline and About section to Claude and ask for a review. "
                "LinkedIn does not let the server read them.",
            )
            return "completed", {"note": "Reminder added."}
        return "manual_action_required", {"note": "No automated handler registered for this routine."}
