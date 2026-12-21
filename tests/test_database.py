"""Tests for the SQLite Database layer."""

import pytest

from database import Database


def test_initialize_creates_tables(db):
    tables = {
        "job_applications",
        "saved_jobs",
        "connection_notes",
        "content_drafts",
        "audit_logs",
        "scheduled_tasks",
    }
    cur = db.connection.cursor()
    cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    )
    created = {row[0] for row in cur.fetchall()}
    assert tables.issubset(created)


def test_save_and_get_application(db):
    app_id = db.save_application(
        {
            "job_title": "Software Engineer",
            "company": "Acme Corp",
            "job_url": "https://linkedin.com/jobs/123",
            "application_date": "2026-01-01",
            "status": "applied",
            "contact_name": "Jane Doe",
            "contact_email": "jane@example.com",
            "notes": "Great chat",
        }
    )
    assert isinstance(app_id, int)
    app = db.get_application(app_id)
    assert app is not None
    assert app["job_title"] == "Software Engineer"
    assert app["company"] == "Acme Corp"
    assert app["status"] == "applied"


def test_list_applications_ordering(db):
    db.save_application({"job_title": "A", "company": "X"})
    db.save_application({"job_title": "B", "company": "Y"})
    apps = db.list_applications()
    assert len(apps) == 2
    assert apps[0]["job_title"] == "B"


def test_update_application_status(db):
    app_id = db.save_application(
        {"job_title": "Engineer", "company": "Acme", "status": "saved"}
    )
    updated = db.update_application_status(app_id, "interviewing")
    assert updated is not None
    assert updated["status"] == "interviewing"
    assert db.update_application_status(99999, "interviewing") is None


def test_delete_application(db):
    app_id = db.save_application({"job_title": "Engineer", "company": "Acme"})
    assert db.delete_application(app_id) is True
    assert db.get_application(app_id) is None
    assert db.delete_application(99999) is False


def test_save_and_list_saved_jobs(db):
    job_id = db.save_job(
        {
            "job_title": "Data Scientist",
            "company": "DataCo",
            "location": "Remote",
            "job_urn": "urn:job:1",
            "description": "Build models",
            "experience_level": "Mid-Senior",
            "salary_min": 100000,
            "salary_max": 150000,
            "is_remote": True,
        }
    )
    assert isinstance(job_id, int)
    jobs = db.list_saved_jobs()
    assert len(jobs) == 1
    assert jobs[0]["job_title"] == "Data Scientist"
    assert jobs[0]["is_remote"] == 1


def test_delete_saved_job(db):
    job_id = db.save_job({"job_title": "X", "company": "Y"})
    assert db.delete_saved_job(job_id) is True
    assert db.delete_saved_job(99999) is False


def test_connection_notes(db):
    note_id = db.save_connection_note(
        {
            "profile_urn": "urn:li:person:1",
            "name": "Alex Rivera",
            "headline": "Engineer",
            "connection_status": "pending",
            "notes": "Met at conference",
        }
    )
    assert isinstance(note_id, int)
    notes = db.list_connection_notes()
    assert len(notes) == 1
    assert notes[0]["name"] == "Alex Rivera"


def test_content_drafts(db):
    draft_id = db.save_content_draft(
        {"title": "My post", "content_type": "post", "content": "Hello world"}
    )
    assert isinstance(draft_id, int)
    drafts = db.list_content_drafts()
    assert len(drafts) == 1
    assert drafts[0]["content_type"] == "post"
    assert db.mark_content_published(draft_id) is True
    assert db.mark_content_published(99999) is False


def test_audit_logs(db):
    db._audit("application_saved", "user", {"id": 1})
    logs = db.list_audit_logs(limit=10)
    assert len(logs) == 1
    assert logs[0]["event_type"] == "application_saved"
    assert logs[0]["actor"] == "user"


def test_scheduled_tasks(db):
    task_id = db.save_scheduled_task(
        {
            "task_name": "daily-check",
            "cron_expression": "0 9 * * *",
            "next_run": "2026-01-02T09:00:00",
            "payload": {"key": "value"},
            "enabled": True,
        }
    )
    assert isinstance(task_id, int)
    tasks = db.list_scheduled_tasks()
    assert len(tasks) == 1
    assert tasks[0]["task_name"] == "daily-check"


def test_custom_db_path(tmp_path):
    db = Database(db_path=tmp_path / "custom.db")
    db.initialize()
    db.save_application({"job_title": "T", "company": "C"})
    assert (tmp_path / "custom.db").exists()
    db.close()


def test_database_close_twice(db):
    db.close()
    db.close()  # should not raise
