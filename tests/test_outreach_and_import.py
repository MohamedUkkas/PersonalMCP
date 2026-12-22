"""Outreach queue, LinkedIn archive import, and people search."""

from __future__ import annotations

import zipfile

import pytest

from services.linkedin_import import LinkedInImportService
from services.outreach_service import OutreachService, normalize_profile_url
from tests.test_networking_crm import _make_tools

NOTES = 'Notes:\n"When exporting your connection data, some emails are missing."\n\n'
OLD = NOTES + (
    "First Name,Last Name,URL,Email Address,Company,Position,Connected On\n"
    "Priya,Nair,https://www.linkedin.com/in/priya-nair,p@x.com,Zoho,Recruiter,14 Mar 2024\n"
    ",,,,,,01 Jan 2020\n"
)
NEW = NOTES + (
    "First Name,Last Name,URL,Connected On\n"
    "Priya,Nair,https://www.linkedin.com/in/priya-nair,14 Mar 2024\n"
    "Ravi,K,https://www.linkedin.com/in/ravi-k,20 Dec 2026\n"
)
ME, PRIYA, RAVI = (f"https://www.linkedin.com/in/{n}" for n in ("me", "priya-nair", "ravi-k"))
MESSAGES = (
    "CONVERSATION ID,CONVERSATION TITLE,FROM,SENDER PROFILE URL,TO,RECIPIENT PROFILE URLS,"
    "DATE,SUBJECT,CONTENT,FOLDER\n"
    f'c1,,Priya Nair,{PRIYA},Me,{ME},2026-12-10 10:00:00 UTC,,"<p>Hi, are you\nfree?</p>",INBOX\n'
    f"c1,,Me,{ME},Priya Nair,{PRIYA},2026-12-09 10:00:00 UTC,,Hello,INBOX\n"
    f"c2,,Me,{ME},Ravi K,{RAVI},2026-12-11 10:00:00 UTC,,Thanks!,INBOX\n"
)


@pytest.mark.parametrize(
    "url, expected",
    [
        ("linkedin.com/in/Priya-Nair/", PRIYA),
        ("https://in.linkedin.com/in/priya-nair?trk=x", PRIYA),
        ("https://linkedin.com.evil.com/in/priya", None),
        ("https://evil.com/linkedin.com/in/priya", None),
        ("javascript:alert(1)//linkedin.com/in/x", None),
        ("https://www.linkedin.com/company/zoho", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize_profile_url(url, expected):
    assert normalize_profile_url(url) == expected


def _contact(db, **extra):
    return db.add_network_contact({"name": "Priya Nair", "company": "Zoho", **extra})


def test_queue_draft_and_mark_sent(db):
    tools = _make_tools(db)
    contact = _contact(db, linkedin_url=PRIYA)
    plan = tools["draft_relationship_plan"](contact_id=contact)["plan"]
    draft = plan[0]["touchpoint_id"]
    assert tools["queue_outreach"](touchpoint_id=draft)["success"] is True
    assert tools["queue_outreach"](touchpoint_id=draft)["success"] is False
    (item,) = tools["list_outreach_queue"]()["items"]
    assert item["open_url"] == PRIYA and item["kind"] == "invitation"
    out = OutreachService(db)
    assert out.mark_sent(draft) is True
    assert out.mark_sent(draft) is False
    assert db.get_network_contact(contact)["stage"] == "connect_sent"
    assert out.list_queue() == []


def test_queue_checks_length_and_contact(db):
    out, contact = OutreachService(db), _contact(db)
    assert out.queue(contact_id=contact, message="x" * 301, kind="invitation")["success"] is False
    assert "warning" in out.queue(contact_id=contact, message="x" * 250, kind="invitation")
    assert out.queue(contact_id=999, message="Hi")["success"] is False
    assert out.list_queue()[0]["open_url"].startswith("https://www.linkedin.com/search/")


def test_import_without_company_keeps_the_known_company(db, tmp_path):
    contact = _contact(db, linkedin_url=PRIYA + "/", stage="connect_sent")
    service, file = LinkedInImportService(db), tmp_path / "Connections.csv"
    file.write_text(OLD, encoding="utf-8")
    first = service.import_archive(file)["connections"]
    assert (first["total"], first["new"], first["skipped_without_name_or_link"]) == (1, 1, 1)
    assert first["contacts_now_connected"] == ["Priya Nair"]
    assert db.get_network_contact(contact)["stage"] == "connected"

    file.write_text(NEW, encoding="utf-8")
    second = service.import_archive(file)["connections"]
    assert second["new"] == 1 and "20 December 2026" in second["note"]
    (priya,) = db.search_linkedin_connections("Priya")
    assert priya["company"] == "Zoho"
    assert "p@x.com" not in str(priya)


def test_import_zip_and_inbox(db, tmp_path):
    file = tmp_path / "archive.zip"
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("Export/Connections.csv", NEW)
        archive.writestr("Export/messages.csv", MESSAGES)
    tools = _make_tools(db)
    contact = _contact(db, linkedin_url=PRIYA)
    assert tools["import_linkedin_archive"](path=str(file))["messages"]["new"] == 3
    assert tools["import_linkedin_archive"](path=str(file))["messages"]["new"] == 0
    assert [c["with"] for c in tools["list_inbox"]()["conversations"]] == ["Ravi K", "Priya Nair"]
    (waiting,) = tools["list_inbox"](needs_reply_only=True)["conversations"]
    assert waiting["contact_id"] == contact
    assert waiting["last_message"] == "Hi, are you\nfree?"
    talk = tools["get_conversation"](conversation_id="c1")["messages"]
    assert [m["from_me"] for m in talk] == [True, False]


@pytest.mark.parametrize("name, data", [("x.zip", b"junk"), ("Connections.csv", b"a,b\n1,2\n"), ("other.txt", b"")])
def test_import_bad_file(db, tmp_path, name, data):
    (tmp_path / name).write_bytes(data)
    res = LinkedInImportService(db).import_archive(tmp_path / name)
    assert res["success"] is False and res["message"]


def test_search_never_invents_people(db):
    tools = _make_tools(db)
    empty = tools["search_professionals"](keywords="machine learning")
    assert empty["count"] == 0 and "discover_recruiters" in empty["note"]
    _contact(db)
    assert tools["identify_relevant_connections"](keywords="zoho")["connections"][0]["name"] == "Priya Nair"
    known = tools["analyze_professional_profiles"](profile_urns=["urn:li:member:123"])
    assert known["analyses"][0]["known"] is False


def test_job_search_never_invents_jobs(monkeypatch):
    from services.discovery_service import DiscoveryService
    from tests.test_autonomous_os import _FakeMCP
    from tools.jobs import register

    def offline(*_):
        raise OSError("offline")

    monkeypatch.setattr(DiscoveryService, "_fetch_remotive", offline)
    monkeypatch.setattr(DiscoveryService, "_fetch_arbeitnow", offline)
    mcp = _FakeMCP()
    register(mcp)
    for name in ("search_jobs", "find_ai_internships", "find_data_science_jobs", "find_remote_jobs"):
        res = mcp.tools[name]()
        assert res["jobs"] == [] and res["success"] is False and res["error"]
