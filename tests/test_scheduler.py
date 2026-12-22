"""Routine scheduling."""

from __future__ import annotations

import threading
from datetime import datetime, timezone

import pytest

from automation.scheduler import TaskScheduler, next_cron_run

# Tuesday 22 December 2026, 12:00 in India.
NOW = datetime(2026, 12, 22, 6, 30, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "cron, expected",
    [
        ("0 9 * * *", "2026-12-23T03:30:00+00:00"),
        ("0 9 * * 1", "2026-12-28T03:30:00+00:00"),  # Monday
        ("0 9 * * 0", "2026-12-27T03:30:00+00:00"),  # Sunday
        ("0 9 * * 7", "2026-12-27T03:30:00+00:00"),
        ("0 9 * * 1-5", "2026-12-23T03:30:00+00:00"),
        ("0 9 * * 0-1", "2026-12-27T03:30:00+00:00"),
        ("0 9 * * mon,thu", "2026-12-24T03:30:00+00:00"),
        ("0 9 1 * *", "2027-01-01T03:30:00+00:00"),
    ],
)
def test_next_run(cron, expected):
    assert next_cron_run(cron, NOW) == expected


def test_next_run_is_later_than_the_current_one():
    assert next_cron_run("0 12 * * *", NOW) == "2026-12-23T06:30:00+00:00"


@pytest.mark.parametrize("cron", ["", "daily", "0 9 * *", "99 9 * * *"])
def test_bad_cron_is_refused(db, cron):
    res = TaskScheduler(db).schedule_routine("health_check", cron)
    assert res["success"] is False and res["error"]


def test_routine_runs_once_then_waits(db):
    sched = TaskScheduler(db)
    sched.schedule_routine("monthly_profile_audit", "0 9 1 * *")
    assert sched.run_due_routines()["executed_count"] == 1
    assert sched.run_due_routines()["executed_count"] == 0
    assert datetime.fromisoformat(db.list_scheduled_tasks()[0]["next_run"]) > datetime.now(timezone.utc)


def test_disabled_routine_stops(db):
    sched = TaskScheduler(db)
    task_id = sched.schedule_routine("monthly_profile_audit", "0 9 1 * *")["task_id"]
    assert sched.set_enabled(task_id, False) is True
    assert len(db.list_scheduled_tasks()) == 1
    assert sched.run_due_routines()["executed_count"] == 0
    assert sched.set_enabled(999, True) is False


def test_restart_adds_nothing_and_keeps_choices(db):
    sched = TaskScheduler(db)
    sched.ensure_defaults()
    task = next(t for t in db.list_scheduled_tasks() if t["task_name"] == "health_check")
    sched.set_enabled(task["id"], False)
    sched.ensure_defaults()
    tasks = {t["task_name"]: t for t in db.list_scheduled_tasks()}
    assert len(db.list_scheduled_tasks()) == 3
    assert not tasks["health_check"]["enabled"]


def test_duplicates_from_older_versions_are_removed(db):
    row = {"cron_expression": "0 9 * * *", "next_run": NOW.isoformat(), "enabled": True}
    for name, enabled in [
        ("daily_job_discovery", True), ("daily_job_discovery", False),
        ("daily_job_discovery", True), ("health_check", True), ("health_check", True),
    ]:
        db.save_scheduled_task({**row, "task_name": name, "enabled": enabled})
    TaskScheduler(db).ensure_defaults()
    tasks = {t["task_name"]: bool(t["enabled"]) for t in db.list_scheduled_tasks()}
    assert len(db.list_scheduled_tasks()) == 3
    assert tasks == {"daily_job_discovery": False, "health_check": True, "weekly_career_report": True}


def test_one_failure_does_not_stop_the_rest(db):
    class Broken:
        def discover_jobs(self, **_):
            raise RuntimeError("no network")

    sched = TaskScheduler(db)
    sched.schedule_routine("daily_job_discovery", "0 9 * * *")
    sched.schedule_routine("monthly_profile_audit", "0 9 1 * *")
    done = sched.run_due_routines(discovery_service=Broken())["executed"]
    assert sorted(e["status"] for e in done) == ["completed", "failed"]
    failed = next(t for t in db.list_scheduled_tasks() if t["task_name"] == "daily_job_discovery")
    wait = datetime.fromisoformat(failed["next_run"]) - datetime.now(timezone.utc)
    assert wait.total_seconds() <= 1800


def test_two_processes_run_a_routine_once(db):
    sched = TaskScheduler(db)
    sched.schedule_routine("monthly_profile_audit", "0 9 1 * *")
    start, counts = threading.Barrier(6), []

    def go():
        start.wait()
        counts.append(sched.run_due_routines()["executed_count"])

    threads = [threading.Thread(target=go) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sum(counts) == 1
