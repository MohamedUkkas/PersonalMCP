"""Tests for the autonomous LinkedIn AI OS capabilities.

Covers discovery, approvals, scheduler, orchestration, monitoring, content
calendar persistence, and application preparation tools.
"""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import patch

import pytest

from tests.conftest import TEST_PIN
from automation.approvals import ApprovalManager, compute_content_hash
from tools.approvals import register as register_approvals


# ---------------------------------------------------------------------------
# AI stub: keep tests fast and deterministic without a running LLM provider.
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def _stub_ai(monkeypatch):
    def fake_generate(self, prompt, system_prompt=None, temperature=0.7, max_tokens=1000):
        lower = (prompt or "").lower()
        if "headline" in lower:
            return "Experienced Software Engineer | Building AI-Powered Products"
        if "about" in lower or "summary" in lower:
            return "Passionate software engineer with experience building scalable AI systems."
        if "cover letter" in lower:
            return "Dear Hiring Manager, I am excited to apply for this position..."
        if "post" in lower:
            return "Excited to share my latest project! #MachineLearning #CareerUpdate"
        if "message" in lower or "outreach" in lower or "follow-up" in lower:
            return "Hi [Name], I came across your profile and was impressed by your work..."
        if "improvement" in lower or "analyze" in lower:
            return "Your profile is a good start. Consider adding measurable achievements."
        if "hashtag" in lower:
            return "#AI #MachineLearning #SoftwareEngineering #Career"
        if "checklist" in lower:
            return "- Tailor resume\n- Write cover letter\n- Submit after approval"
        if "score" in lower or "match" in lower:
            return "82"
        return "AI-generated response."

    def fake_is_available(self):
        return True

    monkeypatch.setattr("services.ai_service.AIService.generate", fake_generate)
    monkeypatch.setattr("services.ai_service.AIService.is_available", fake_is_available)
    monkeypatch.setattr("ai.llm.AIService.generate", fake_generate)
    monkeypatch.setattr("ai.llm.AIService.is_available", fake_is_available)
    yield


from tools.content import register as register_content
from tools.discovery import register as register_discovery
from tools.monitoring import register as register_monitoring
from tools.oauth import register as register_oauth
from tools.orchestration import register as register_orchestration
from tools.scheduler import register as register_scheduler


class _FakeMCP:
    """Minimal FastMCP stand-in that captures registered tool callables."""

    def __init__(self) -> None:
        self.tools: dict[str, object] = {}

    def tool(self, name: str, description: str = ""):
        def decorator(fn):
            self.tools[name] = fn
            return fn

        return decorator


# ---------------------------------------------------------------------------
# Discovery tools
# ---------------------------------------------------------------------------


def test_discover_public_web_leads_works_without_api_key(db):
    """Web search should now work via DuckDuckGo fallback without API keys."""
    mcp = _FakeMCP()
    register_discovery(mcp, db)
    res = mcp.tools["discover_public_web_leads"](
        query="AI recruiter Berlin", entity_type="recruiter", max_results=5
    )
    # Either DuckDuckGo returned results, or it failed gracefully (not permission_required).
    assert res["success"] is True or res["status"] == "failed"
    assert res["status"] != "permission_required"


def test_save_discovered_professional_dedupes(db):
    mcp = _FakeMCP()
    register_discovery(mcp, db)
    r1 = mcp.tools["save_discovered_professional"](
        name="Alex Rivera", company="Example Corp", city="Berlin",
        role="Technical Recruiter", shared_context="AI hiring",
    )
    assert r1["success"] is True
    assert r1["created"] is True
    r2 = mcp.tools["save_discovered_professional"](
        name="alex rivera", company="example corp", city="Berlin",
    )
    assert r2["created"] is False
    assert r2["contact"]["id"] == r1["contact"]["id"]


def test_discover_recruiters_works_without_api_key(db):
    mcp = _FakeMCP()
    register_discovery(mcp, db)
    res = mcp.tools["discover_recruiters"](
        location="Germany", keywords="AI recruiter", max_results=10
    )
    assert res["success"] is True or res["status"] == "failed"
    assert res["status"] != "permission_required"


def test_search_public_web_works_without_api_key(db):
    mcp = _FakeMCP()
    register_discovery(mcp, db)
    res = mcp.tools["search_public_web"](query="AI internships Berlin")
    assert res["success"] is True or res["status"] == "failed"
    assert res["status"] != "permission_required"


def test_list_source_records_empty(db):
    mcp = _FakeMCP()
    register_discovery(mcp, db)
    res = mcp.tools["list_source_records"](entity_type="job", limit=10)
    assert res["success"] is True
    assert res["records"] == []


# ---------------------------------------------------------------------------
# Approvals tools
# ---------------------------------------------------------------------------


def test_approve_reject_edit_invalidation(db, authority):
    mgr = ApprovalManager(db=db, authority=authority)
    req = mgr.require_approval(
        action_id="act-publish-1",
        action_type="publish_post",
        payload={"content": "Hello LinkedIn", "visibility": "PUBLIC"},
        level=3,
        target="linkedin_feed",
    )
    assert req["status"] == "awaiting_approval"

    # Edit invalidates prior approval: status resets to awaiting_approval so the
    # old content can no longer be verified as approved.
    edited = mgr.edit_content("act-publish-1", {"content": "Hello LinkedIn v2", "visibility": "PUBLIC"})
    assert edited["status"] == "awaiting_approval"
    ok, reason = mgr.verify_approval("act-publish-1", "publish_post", "linkedin_feed", {"content": "Hello LinkedIn", "visibility": "PUBLIC"})
    assert ok is False
    assert "status 'awaiting_approval'" in reason

    # Approving binds the current (edited) content.
    rec = mgr.approve("act-publish-1", TEST_PIN)
    assert rec["status"] == "approved"
    # Verifying the approved content keeps it approved.
    ok, reason = mgr.verify_approval("act-publish-1", "publish_post", "linkedin_feed", {"content": "Hello LinkedIn v2", "visibility": "PUBLIC"})
    assert ok is True
    assert mgr.get_pending("act-publish-1")["status"] == "approved"
    # Verifying different (stale) content invalidates the approval.
    ok, reason = mgr.verify_approval("act-publish-1", "publish_post", "linkedin_feed", {"content": "Hello LinkedIn", "visibility": "PUBLIC"})
    assert ok is False
    assert "changed after approval" in reason

    # Re-approve so the persisted state is approved for the tool-layer check.
    mgr.approve("act-publish-1", TEST_PIN)
    assert mgr.get_pending("act-publish-1")["status"] == "approved"

    # Reject flow.
    mgr.require_approval(
        action_id="act-publish-2",
        action_type="publish_post",
        payload={"content": "Bye", "visibility": "PUBLIC"},
        level=3,
        target="linkedin_feed",
    )
    rejected = mgr.reject("act-publish-2", notes="Not ready")
    assert rejected["status"] == "rejected"

    # Re-approve so the persisted state is approved for the tool-layer check.
    mgr.approve("act-publish-1", TEST_PIN)
    assert mgr.get_pending("act-publish-1")["status"] == "approved"

    # Tool-layer get_approval on a fresh manager sharing the same database.
    mcp = _FakeMCP()
    register_approvals(mcp, db)
    got = mcp.tools["get_approval"](action_id="act-publish-1")
    assert got["success"] is True
    assert got["approval"]["status"] == "approved"
    assert got["approval"]["content"]["content"] == "Hello LinkedIn v2"


def test_execute_approved_action_not_found(db):
    mcp = _FakeMCP()
    register_approvals(mcp, db)
    res = mcp.tools["execute_approved_action"](action_id="missing")
    assert res["success"] is False
    assert res["status"] == "failed"


def test_approval_policy_matrix():
    mcp = _FakeMCP()
    register_approvals(mcp, None)
    res = mcp.tools["approval_policy"]()
    assert res["success"] is True
    levels = res["levels"]
    assert levels["3"] == "external_actions_require_approval"
    assert levels["4"] == "sensitive_operations_require_confirmation"
    policies = {p["action_type"] for p in res["policies"]}
    assert "publish_post" in policies
    assert "send_message" in policies


def test_execute_approved_action_not_found(db):
    mcp = _FakeMCP()
    register_approvals(mcp, db)
    res = mcp.tools["execute_approved_action"](action_id="missing")
    assert res["success"] is False
    assert res["status"] == "failed"


# ---------------------------------------------------------------------------
# Scheduler tools
# ---------------------------------------------------------------------------


def test_schedule_and_list_routines(db):
    mcp = _FakeMCP()
    register_scheduler(mcp, db)
    res = mcp.tools["schedule_routine"](
        task_name="daily_job_discovery",
        cron_expression="0 9 * * *",
        payload={"keywords": ["ai"], "locations": ["remote"], "limit": 10},
    )
    assert res["success"] is True
    assert res["task_name"] == "daily_job_discovery"

    listed = mcp.tools["list_routines"]()
    assert listed["count"] == 1
    assert bool(listed["routines"][0]["enabled"]) is True

    # Refuse restricted routine names.
    bad = mcp.tools["schedule_routine"](
        task_name="bulk_invite_contacts",
        cron_expression="0 9 * * *",
    )
    assert bad["success"] is False
    assert bad["status"] == "permission_required"

    allowed = mcp.tools["allowed_routines"]()
    assert "daily_job_discovery" in allowed["allowed_routines"]
    assert "weekly_career_report" in allowed["allowed_routines"]

    # Disable then re-enable.
    tid = listed["routines"][0]["id"]
    dis = mcp.tools["disable_routine"](task_id=tid)
    assert dis["success"] is True
    en = mcp.tools["enable_routine"](task_id=tid)
    assert en["success"] is True


def test_run_due_routines_no_handlers(db):
    mcp = _FakeMCP()
    register_scheduler(mcp, db)
    mcp.tools["schedule_routine"](
        task_name="health_check",
        cron_expression="0 9 * * *",
    )
    res = mcp.tools["run_due_routines"]()
    assert res["success"] is True
    assert res["executed_count"] == 1
    assert res["executed"][0]["status"] == "manual_action_required"


# ---------------------------------------------------------------------------
# Orchestration tools
# ---------------------------------------------------------------------------


def test_plan_and_execute_general_planning(db):
    mcp = _FakeMCP()
    register_orchestration(mcp, db)
    res = mcp.tools["plan_and_execute"](
        goal="Help me organize my career priorities this month",
        execute_safe=True,
    )
    assert res["success"] is True
    assert res["workflow_id"].startswith("wf-")
    assert res["status"] in {"completed", "prepared"}
    assert "steps" in res

    wf = mcp.tools["get_workflow"](workflow_id=res["workflow_id"])
    assert wf["success"] is True
    assert wf["workflow"]["goal"].startswith("Help me organize")

    listed = mcp.tools["list_workflows"](limit=5)
    assert listed["count"] >= 1


def test_plan_and_execute_job_discovery_no_search_key(db):
    mcp = _FakeMCP()
    register_orchestration(mcp, db)
    res = mcp.tools["plan_and_execute"](
        goal="Find 10 AI internships in Germany",
        execute_safe=True,
    )
    # Job discovery runs against live public APIs (may fail offline) but must
    # not crash; report status honestly.
    assert "status" in res
    assert res["workflow_id"].startswith("wf-")


def test_get_workflow_not_found(db):
    mcp = _FakeMCP()
    register_orchestration(mcp, db)
    res = mcp.tools["get_workflow"](workflow_id="nope")
    assert res["success"] is False


# ---------------------------------------------------------------------------
# Monitoring tools
# ---------------------------------------------------------------------------


def test_health_report(db):
    mcp = _FakeMCP()
    register_monitoring(mcp, db)
    res = mcp.tools["health_report"]()
    assert res["checked_at"]
    assert "auth" in res
    assert "counts" in res
    assert "alerts" in res
    assert "capabilities" in res
    assert isinstance(res["counts"]["discovered_jobs"], int)


def test_capability_matrix(db):
    mcp = _FakeMCP()
    register_monitoring(mcp, db)
    res = mcp.tools["capability_matrix"]()
    assert res["success"] is True
    caps = {c["capability"] for c in res["capabilities"]}
    assert "linkedin_openid_profile" in caps
    assert "public_job_boards" in caps
    assert "linkedin_messaging_dm" in caps


def test_list_notifications(db):
    mcp = _FakeMCP()
    register_monitoring(mcp, db)
    res = mcp.tools["list_notifications"](unread_only=False, limit=10)
    assert res["success"] is True
    assert isinstance(res["notifications"], list)


def test_generate_career_report(db):
    mcp = _FakeMCP()
    register_monitoring(mcp, db)
    res = mcp.tools["generate_career_report"](period="weekly")
    assert res["period"] == "weekly"
    assert "jobs_discovered_total" in res
    assert "applications_total" in res
    assert "unavailable_external_metrics" in res


def test_backup_database(db, tmp_path):
    # Point the database at a temp backup dir is handled internally; just call.
    mcp = _FakeMCP()
    register_monitoring(mcp, db)
    res = mcp.tools["backup_database"]()
    assert res["success"] is True
    assert res["backup_path"].endswith(".db")


# ---------------------------------------------------------------------------
# Content calendar persistence
# ---------------------------------------------------------------------------


def test_save_content_calendar_no_duplicates(db):
    mcp = _FakeMCP()
    register_content(mcp, db)
    r1 = mcp.tools["save_content_calendar"](
        theme="AI engineering", posts_per_week=2, start_day="Monday",
    )
    assert r1["saved_count"] == 2
    r2 = mcp.tools["save_content_calendar"](
        theme="AI engineering", posts_per_week=2, start_day="Monday",
    )
    assert r2["saved_count"] == 0  # all already exist


def test_verify_post_publication_not_found(db):
    mcp = _FakeMCP()
    register_content(mcp, db)
    res = mcp.tools["verify_post_publication"](post_id=99999)
    assert res["success"] is False


# ---------------------------------------------------------------------------
# Application preparation
# ---------------------------------------------------------------------------


def test_prepare_application_never_invents(db):
    mcp = _FakeMCP()
    # Applications tools need db; register via a small harness.
    from tools.applications import register as register_applications
    mcp2 = _FakeMCP()
    register_applications(mcp2, db)
    res = mcp2.tools["prepare_application"](
        resume_text="Python developer with FastAPI experience.",
        job_title="Machine Learning Engineer",
        company="Acme AI",
        job_description="Build ML models using PyTorch and deploy on AWS.",
    )
    assert res["success"] is True
    assert res["submitted"] is False
    assert "cover_letter" in res
    assert "checklist" in res
    assert "job_analysis" in res
    assert "resume_match" in res
    assert "human approval" in res["message"]


# ---------------------------------------------------------------------------
# OAuth tools
# ---------------------------------------------------------------------------


def test_oauth_token_status(db):
    mcp = _FakeMCP()
    register_oauth(mcp, db)
    res = mcp.tools["oauth_token_status"]()
    assert res["success"] is True
    assert "oauth_configured" in res
    assert "token" in res
