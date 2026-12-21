"""Tests for the relationship-first Networking CRM tools and database layer."""

from __future__ import annotations

from datetime import date
from unittest.mock import patch

from tools.networking import register as register_networking


class _FakeMCP:
    """Minimal FastMCP stand-in that captures registered tool callables."""

    def __init__(self) -> None:
        self.tools: dict[str, object] = {}

    def tool(self, name: str, description: str = ""):
        def decorator(fn):
            self.tools[name] = fn
            return fn

        return decorator


def _make_tools(db):
    mcp = _FakeMCP()
    register_networking(mcp, db)
    return mcp.tools


def test_add_and_dedupe_network_contact(db):
    tools = _make_tools(db)
    r1 = tools["add_network_contact"](
        name="Priya Nair",
        company="Zoho",
        city="Chennai",
        role="Talent Acquisition Partner",
        shared_context="her post on early-career AI talent",
    )
    assert r1["success"] is True
    assert r1["created"] is True
    assert r1["contact"]["stage"] == "researched"

    r2 = tools["add_network_contact"](name="priya nair", company="zoho", city="Chennai")
    assert r2["success"] is True
    assert r2["created"] is False
    assert r2["contact"]["id"] == r1["contact"]["id"]


def test_batch_add_ten_bangalore_hr_contacts(db):
    tools = _make_tools(db)
    sample = [
        {"name": f"HR Lead {i}", "company": f"TechCo {i}", "role": "HR Partner"}
        for i in range(1, 11)
    ]
    sample.append({"name": "HR Lead 1", "company": "TechCo 1"})  # duplicate
    sample.append({"name": "", "company": "NoName"})  # invalid

    res = tools["batch_add_network_contacts"](contacts=sample, default_city="Bangalore")
    assert res["added_count"] == 10
    assert res["skipped_count"] == 2

    listed = tools["list_network_contacts"](city="Bangalore")
    assert listed["count"] == 10
    assert listed["stage_counts"] == {"researched": 10}


def test_draft_relationship_plan_no_pitch_and_char_limit(db):
    tools = _make_tools(db)
    added = tools["add_network_contact"](
        name="Ananya Rao",
        company="Freshworks",
        city="Bangalore",
        role="Senior Technical Recruiter",
        shared_context="your post on developer culture and AI adoption in SaaS teams",
    )
    cid = added["contact"]["id"]

    res = tools["draft_relationship_plan"](
        contact_id=cid,
        my_focus="AI and Python engineering",
        my_project="a private FastMCP LinkedIn assistant",
    )
    assert res["success"] is True
    assert res["requires_approval"] is True
    assert len(res["plan"]) == 4

    connect_note = res["plan"][0]["message"]
    assert len(connect_note) <= 300
    assert "intern" not in connect_note.lower()
    assert res["contact"]["stage"] == "connect_drafted"

    # Touchpoints should be persisted in SQLite.
    tps = db.list_network_touchpoints(cid)
    assert len(tps) == 4
    assert all(t["status"] == "draft" for t in tps)


def test_update_stage_and_daily_queue(db):
    tools = _make_tools(db)
    added = tools["add_network_contact"](
        name="Karthik S",
        company="Swiggy",
        city="Bangalore",
        role="Tech Talent Acquisition",
    )
    cid = added["contact"]["id"]

    bad = tools["update_network_contact_stage"](contact_id=cid, stage="bogus")
    assert bad["success"] is False

    upd = tools["update_network_contact_stage"](
        contact_id=cid,
        stage="connected",
        notes="Accepted request today",
        next_followup_date=date.today().isoformat(),
    )
    assert upd["success"] is True
    assert upd["contact"]["relationship_score"] >= 45
    assert "Accepted request today" in upd["contact"]["notes"]

    queue = tools["get_daily_networking_queue"](city="Bangalore", limit=10)
    assert queue["count"] == 1
    assert queue["queue"][0]["contact_id"] == cid


def test_log_and_draft_reply_updates_stage_and_score(db):
    tools = _make_tools(db)
    added = tools["add_network_contact"](
        name="Meera Krishnan",
        company="Razorpay",
        city="Bangalore",
        role="University Recruiting Lead",
    )
    cid = added["contact"]["id"]

    with patch(
        "services.ai_service.AIService.generate",
        return_value="Thanks so much, Meera! Really appreciate the insight.",
    ):
        res = tools["log_and_draft_reply"](
            contact_id=cid,
            their_message="Great to connect! Happy to share how our team grows early talent.",
        )

    assert res["success"] is True
    assert res["requires_approval"] is True
    assert "Meera" in res["reply_draft"]
    assert res["contact"]["stage"] == "warm_chat"
    assert res["contact"]["relationship_score"] >= 65

    tps = db.list_network_touchpoints(cid)
    assert [t["direction"] for t in tps] == ["inbound", "outbound"]


def test_organize_connection_notes_no_shadowing_error(db):
    tools = _make_tools(db)
    res = tools["organize_connection_notes"](
        profile_urn="urn:li:member:123456789",
        name="Test Person",
        headline="Recruiter",
        notes="Met online",
    )
    assert res["success"] is True
    assert res["profile_urn"] == "urn:li:member:123456789"
