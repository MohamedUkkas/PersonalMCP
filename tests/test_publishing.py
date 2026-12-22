"""Approval, publishing, editing, and post scheduling."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from automation.approval_auth import ApprovalAuthError, ApprovalAuthority
from automation.approvals import ApprovalManager
from tests.conftest import TEST_PIN
from integrations.linkedin_client import LinkedInClient
from integrations.posts_api import PostsAPI, escape_commentary
from services.publishing_service import PublishingService, parse_user_time
from tests.test_autonomous_os import _FakeMCP
from tools.approvals import register as register_approvals

URN = "urn:li:share:123"


class FakeToken:
    def get_token(self):
        return "secret-token"


class LinkedIn:
    """Stands in for LinkedIn's servers and records what was sent."""

    def __init__(self):
        self.requests: list[httpx.Request] = []
        self.answer = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v2/userinfo":
            return httpx.Response(200, json={"sub": "abc"})
        self.requests.append(request)
        if self.answer is not None:
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer
        if request.url.path == "/v2/ugcPosts":
            return httpx.Response(201, headers={"x-restli-id": URN})
        return httpx.Response(204)


@pytest.fixture
def linkedin():
    return LinkedIn()


@pytest.fixture
def pub(db, authority, linkedin):
    client = LinkedInClient(token_manager=FakeToken())
    client._client = httpx.Client(transport=httpx.MockTransport(linkedin))
    return PublishingService(
        posts_api=PostsAPI(client), db=db, approvals=ApprovalManager(db=db, authority=authority)
    )


def _id(result):
    assert result["status"] == "awaiting_approval", result
    return result["approval"]["action_id"]


def _soon(**delta):
    return (datetime.now(timezone.utc) + timedelta(**delta)).isoformat()


# --- approval -------------------------------------------------------------


def test_no_mcp_tool_can_approve(db):
    mcp = _FakeMCP()
    register_approvals(mcp, db)
    assert not [name for name in mcp.tools if name.startswith("approve_")]


def test_wrong_pin_and_missing_pin(pub, tmp_path):
    action = _id(pub.request_publish_approval("Hello"))
    with pytest.raises(ApprovalAuthError, match="Wrong PIN"):
        pub.approvals.approve(action, "not-the-pin")
    pub.approvals.authority = ApprovalAuthority(tmp_path / "none.json")
    with pytest.raises(ApprovalAuthError, match="set-pin"):
        pub.approvals.approve(action, TEST_PIN)


def test_pin_change_needs_the_old_pin_and_keeps_approvals(pub, authority):
    action = _id(pub.request_publish_approval("Hello"))
    pub.approvals.approve(action, TEST_PIN)
    with pytest.raises(ApprovalAuthError):
        authority.set_pin("another-pin")
    with pytest.raises(ApprovalAuthError, match="Wrong PIN"):
        authority.set_pin("another-pin", "bad")
    authority.set_pin("another-pin", TEST_PIN)
    assert pub.execute(action)["success"] is True


def test_status_alone_is_not_an_approval(pub, db, linkedin):
    """Covers approvals that Claude made itself with the older version."""
    action = _id(pub.request_publish_approval("Hello"))
    db.transition_approval(action, {"awaiting_approval"}, "approved")
    result = pub.execute(action)
    assert result["success"] is False and "PIN" in result["message"]
    assert linkedin.requests == []
    assert pub.approvals.get_pending(action)["status"] == "awaiting_approval"


def test_signature_does_not_fit_another_action(pub, db, linkedin):
    first = _id(pub.request_publish_approval("Hello"))
    second = _id(pub.request_publish_approval("Something else"))
    signed = pub.approvals.approve(first, TEST_PIN)
    db.transition_approval(
        second, {"awaiting_approval"}, "approved",
        {"signature": signed["signature"], "decided_at": signed["decided_at"]},
    )
    assert pub.execute(second)["success"] is False
    assert linkedin.requests == []


def test_approving_content_that_changed_on_screen_fails(pub):
    action = _id(pub.request_publish_approval("Hello"))
    seen = pub.approvals.get_pending(action)["content_hash"]
    pub.approvals.edit_content(action, {"content": "Other", "visibility": "PUBLIC"})
    with pytest.raises(ApprovalAuthError, match="changed"):
        pub.approvals.approve(action, TEST_PIN, expected_hash=seen)


# --- publishing -----------------------------------------------------------


def test_publish_runs_once(pub, linkedin):
    action = _id(pub.request_publish_approval("Hello"))
    assert pub.execute(action)["success"] is False
    pub.approvals.approve(action, TEST_PIN)
    result = pub.execute(action)
    assert result["success"] is True and result["linkedin_post_urn"] == URN
    assert pub.execute(action)["success"] is False
    with pytest.raises(ApprovalAuthError):
        pub.approvals.approve(action, TEST_PIN)
    assert pub.approvals.edit_content(action, {"content": "Again"}) is None
    assert len(linkedin.requests) == 1


def test_publish_race_sends_one_post(pub, linkedin):
    action = _id(pub.request_publish_approval("Hello"))
    pub.approvals.approve(action, TEST_PIN)
    start = threading.Barrier(8)

    def go():
        start.wait()
        pub.execute(action)

    threads = [threading.Thread(target=go) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(linkedin.requests) == 1
    assert pub.approvals.get_pending(action)["status"] == "completed"


@pytest.mark.parametrize(
    "answer, status, can_approve_again",
    [
        (httpx.ReadTimeout("slow"), "unknown", False),
        (httpx.Response(502), "unknown", False),
        (httpx.ConnectError("offline"), "failed", True),
        (httpx.Response(422), "failed", True),
        (httpx.Response(401), "permission_required", True),
    ],
)
def test_failures(pub, linkedin, answer, status, can_approve_again):
    linkedin.answer = answer
    action = _id(pub.request_publish_approval("Hello"))
    pub.approvals.approve(action, TEST_PIN)
    assert pub.execute(action)["status"] == status
    again = pub.approvals.edit_content(action, {"content": "Hello", "visibility": "PUBLIC"})
    assert (again is not None) is can_approve_again


# --- editing --------------------------------------------------------------


def test_edit_sends_a_partial_update(pub, linkedin):
    action = _id(pub.request_edit_post_approval(URN, "New (text) #MCP"))
    pub.approvals.approve(action, TEST_PIN)
    assert pub.execute(action)["success"] is True
    (request,) = linkedin.requests
    assert str(request.url) == "https://api.linkedin.com/rest/posts/urn%3Ali%3Ashare%3A123"
    assert request.headers["X-RestLi-Method"] == "PARTIAL_UPDATE"
    assert len(request.headers["Linkedin-Version"]) == 6
    assert json.loads(request.content) == {"patch": {"$set": {"commentary": "New \\(text\\) #MCP"}}}


def test_old_edit_request_never_becomes_a_new_post(pub, linkedin):
    payload = {"post_urn": URN, "content": "New text", "visibility": "PUBLIC"}
    pub.approvals.require_approval("post-edit-old", "publish_post", payload, target=URN)
    pub.approvals.approve("post-edit-old", TEST_PIN)
    assert pub.execute("post-edit-old")["success"] is True
    assert [r.url.path for r in linkedin.requests] == ["/rest/posts/urn:li:share:123"]


def test_edit_rejects_something_that_is_not_a_post(pub):
    assert pub.request_edit_post_approval("urn:li:person:1", "x")["success"] is False


def test_escape_commentary():
    assert escape_commentary("a_b *c* #tag # x \\") == "a\\_b \\*c\\* #tag \\# x \\\\"


# --- scheduled posts ------------------------------------------------------


def test_naive_time_is_the_users_time():
    assert parse_user_time("2026-12-24T09:30").isoformat() == "2026-12-24T04:00:00+00:00"


def test_schedule_waits_then_publishes_once(pub, linkedin):
    result = pub.request_schedule_approval(_soon(hours=1), content="Hello")
    action = _id(result)
    later = datetime.now(timezone.utc) + timedelta(hours=1, minutes=5)
    assert pub.run_due_posts(later) == []  # Not approved.
    pub.approvals.approve(action, TEST_PIN)
    assert pub.execute(action)["status"] == "scheduled"
    assert pub.run_due_posts() == []  # Not due.
    assert linkedin.requests == []

    # Let the time arrive by signing a payload that is due.
    payload = {**result["approval"]["content"], "publish_at": _soon(minutes=-1)}
    pub.approvals.edit_content(action, payload)
    pub.approvals.approve(action, TEST_PIN)
    assert [r["status"] for r in pub.run_due_posts()] == ["completed"]
    assert pub.run_due_posts() == []
    assert len(linkedin.requests) == 1


def test_changing_the_time_needs_a_new_approval(pub, db):
    mcp = _FakeMCP()
    register_approvals(mcp, db, approvals=pub.approvals)
    made = mcp.tools["schedule_post"](publish_at=_soon(hours=1), content="Hello")
    action = _id(made)
    pub.approvals.approve(action, TEST_PIN)
    edit = mcp.tools["edit_approval_content"]
    assert edit(action_id=action, content={"publish_at": "yesterday"})["success"] is False
    changed = edit(action_id=action, content={"publish_at": _soon(hours=2)})
    assert changed["status"] == "awaiting_approval"
    assert changed["approval"]["content"]["content"] == "Hello"


@pytest.mark.parametrize("approve", [True, False])
def test_late_post_is_not_published(pub, linkedin, approve):
    action = _id(pub.request_schedule_approval(_soon(hours=1), content="Hello"))
    if approve:
        pub.approvals.approve(action, TEST_PIN)
    results = pub.run_due_posts(datetime.now(timezone.utc) + timedelta(hours=9))
    assert [r["status"] for r in results] == ["missed"]
    assert linkedin.requests == []


def test_offline_scheduled_post_is_tried_again(pub, linkedin):
    action = _id(pub.request_schedule_approval(_soon(hours=1), content="Hello"))
    due = {**pub.approvals.get_pending(action)["content"], "publish_at": _soon(minutes=-1)}
    pub.approvals.edit_content(action, due)
    pub.approvals.approve(action, TEST_PIN)
    linkedin.answer = httpx.ConnectError("offline")
    assert [r["status"] for r in pub.run_due_posts()] == ["retrying"]
    linkedin.answer = None
    assert [r["status"] for r in pub.run_due_posts()] == ["completed"]
    assert pub.run_due_posts() == []


def test_cancel(pub, linkedin):
    action = _id(pub.request_schedule_approval(_soon(hours=1), content="Hello"))
    pub.approvals.approve(action, TEST_PIN)
    assert len(pub.list_scheduled_posts()) == 1
    assert pub.cancel_scheduled_post(action)["success"] is True
    assert pub.list_scheduled_posts() == []
    assert pub.execute(action)["success"] is False
    assert linkedin.requests == []


def test_interrupted_send_is_not_repeated(pub, db, linkedin):
    action = _id(pub.request_publish_approval("Hello"))
    pub.approvals.approve(action, TEST_PIN)
    assert pub.approvals.claim_for_execution(action)[0] is True  # Then the power fails.
    assert pub.run_due_posts() == []
    results = pub.run_due_posts(datetime.now(timezone.utc) + timedelta(minutes=30))
    assert [r["status"] for r in results] == ["unknown"]
    assert linkedin.requests == []


@pytest.mark.parametrize("content", ["", "x" * 3001])
def test_bad_content(pub, content):
    assert pub.request_schedule_approval(_soon(hours=1), content=content)["success"] is False


def test_past_time(pub):
    assert pub.request_schedule_approval(_soon(hours=-1), content="Hello")["success"] is False


POST_LINK = (
    "https://www.linkedin.com/posts/asha-rao_hiring-interns-activity-7141234567890123456-AbCd"
    "?utm_source=share"
)


def test_comment_and_like_use_the_official_api(pub, linkedin):
    linkedin.answer = httpx.Response(201, json={})
    result = pub.request_interaction(POST_LINK, "Congratulations (well done)!")
    action = _id(result)
    assert not pub.execute(action)["success"] and linkedin.requests == []
    pub.approvals.approve(action, TEST_PIN)
    assert pub.execute(action)["success"]
    request = linkedin.requests[0]
    assert request.url.raw_path == (
        b"/v2/socialActions/urn%3Ali%3Aactivity%3A7141234567890123456/comments"
    )
    assert json.loads(request.content) == {
        "actor": "urn:li:person:abc",
        "object": "urn:li:activity:7141234567890123456",
        "message": {"text": "Congratulations (well done)!"},
    }
    assert not pub.request_interaction(POST_LINK, "Congratulations (well done)!")["success"]
    like = _id(pub.request_interaction(POST_LINK))
    pub.approvals.approve(like, TEST_PIN)
    assert pub.execute(like)["success"]
    assert linkedin.requests[1].url.path.endswith("/likes") and len(linkedin.requests) == 2


@pytest.mark.parametrize("post", ["https://evil.com/posts/x-activity-7141234567890123456", "hello", ""])
def test_comment_needs_a_linkedin_post(pub, post):
    assert not pub.request_interaction(post, "Hi")["success"]
