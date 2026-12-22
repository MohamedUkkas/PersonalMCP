"""The local approval page, over real HTTP."""

from __future__ import annotations

import plistlib
import re
import threading

import httpx
import pytest

import runner
from automation.approval_page import ApprovalPageServer
from tests.conftest import TEST_PIN
from services.outreach_service import OutreachService
from tests.test_publishing import _id, _soon, linkedin, pub  # noqa: F401


@pytest.fixture
def page(db, pub):  # noqa: F811
    server = ApprovalPageServer(0, db, pub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    with httpx.Client(base_url=base, headers={"Origin": base}, follow_redirects=True) as client:
        client.app = server
        yield client
    server.shutdown()
    server.server_close()


def _hash(html):
    return re.search(r'name="hash" value="(\w+)"', html).group(1)


def test_approve_publishes(page, pub, linkedin):  # noqa: F811
    action = _id(pub.request_publish_approval("Hello <script>alert(1)</script>"))
    html = page.get("/").text
    assert "Hello &lt;script&gt;" in html and "<script>alert" not in html
    form = {"id": action, "hash": _hash(html)}
    assert "Wrong PIN" in page.post("/approve", data={**form, "pin": "nope"}).text
    assert linkedin.requests == []
    assert "Published on LinkedIn" in page.post("/approve", data={**form, "pin": TEST_PIN}).text
    assert len(linkedin.requests) == 1


def test_schedule_then_cancel(page, pub, linkedin):  # noqa: F811
    action = _id(pub.request_schedule_approval(_soon(hours=3), content="Later"))
    form = {"id": action, "hash": _hash(page.get("/").text), "pin": TEST_PIN}
    assert "It goes out on" in page.post("/approve", data=form).text
    assert "Stopped" in page.post("/reject", data={"id": action}).text
    assert linkedin.requests == []


def test_pin_guessing_is_locked(page, pub):  # noqa: F811
    action = _id(pub.request_publish_approval("Hello"))
    form = {"id": action, "hash": _hash(page.get("/").text)}
    for _ in range(5):
        page.post("/approve", data={**form, "pin": "guess"})
    assert "Too many wrong PINs" in page.post("/approve", data={**form, "pin": TEST_PIN}).text


@pytest.mark.parametrize(
    "headers", [{"Origin": "https://evil.com"}, {"Origin": "null"}, {"Host": "evil.com"}]
)
def test_other_websites_cannot_press_buttons(page, pub, headers):  # noqa: F811
    action = _id(pub.request_publish_approval("Hello"))
    assert page.post("/reject", data={"id": action}, headers=headers).status_code == 403
    assert pub.approvals.get_pending(action)["status"] == "awaiting_approval"


def test_send_by_hand(page, db):
    contact = db.add_network_contact({"name": "Priya", "company": "Zoho", "linkedin_url": "linkedin.com/in/p"})
    item = OutreachService(db).queue(contact_id=contact, message="Hi Priya")["item"]
    assert 'data-open="https://www.linkedin.com/in/p"' in page.get("/").text
    assert "Recorded as sent" in page.post("/sent", data={"id": item["touchpoint_id"]}).text
    assert "No messages are ready" in page.get("/").text


def test_listens_on_this_computer_only(page):
    assert page.app.server_address[0] == "127.0.0.1"


def test_startup_files():
    path, data = runner.startup_file("win32")
    assert path.suffix == ".vbs" and 'runner.py"" run", 0, False' in data.decode("utf-16")
    path, data = runner.startup_file("darwin")
    assert plistlib.loads(data)["ProgramArguments"][-1] == "run"
    path, data = runner.startup_file("linux")
    assert b"ExecStart=" in data and path.suffix == ".service"


def test_approve_all_emails_with_one_pin(page, db, monkeypatch):
    service = page.app.emails
    sent = []
    monkeypatch.setattr(service, "send_due", lambda action, now=None: sent.append(action) or {"message": "Sent."})
    for name in ("a", "b"):
        assert service.request(
            f"{name}@acme.com", "Hi <b>", "Body", follow_ups=[{"after_days": 3, "body": "Again"}]
        )["success"]
    text = page.get("/").text
    assert "Approve all 2 emails" in text and "Hi &lt;b&gt;" in text and "after 3 more days" in text
    items = re.search(r'name="items" value="([^"]+)"', text).group(1)
    assert "Wrong PIN" in page.post("/approve-emails", data={"items": items, "pin": "nope-nope"}).text
    assert "2 emails approved" in page.post("/approve-emails", data={"items": items, "pin": TEST_PIN}).text
    assert sent == [] and all(r["status"] == "approved" for r in service.approvals.list_all())
    assert "0 of 2 sent" in page.get("/").text
