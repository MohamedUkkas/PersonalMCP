"""Tests for the WorkflowEngine automation engine."""

from services.workflow_engine import WorkflowEngine


def test_schedule_and_list_tasks(db):
    engine = WorkflowEngine(db=db)
    task_id = engine.schedule_task(
        "daily-check", "0 9 * * *", payload={"k": "v"}, enabled=True
    )
    assert isinstance(task_id, int)
    tasks = engine.list_tasks()
    assert len(tasks) == 1
    assert tasks[0]["task_name"] == "daily-check"


def test_check_duplicate_application(db):
    engine = WorkflowEngine(db=db)
    db.save_application({"job_title": "Engineer", "company": "Acme"})
    assert engine.check_duplicate_application("Engineer", "Acme") is True
    assert engine.check_duplicate_application("engineer", "acme") is True  # case-insensitive
    assert engine.check_duplicate_application("Other", "Acme") is False


def test_check_duplicate_saved_job(db):
    engine = WorkflowEngine(db=db)
    db.save_job({"job_title": "Engineer", "company": "Acme"})
    assert engine.check_duplicate_saved_job("Engineer", "Acme") is True
    assert engine.check_duplicate_saved_job("Other", "Acme") is False
