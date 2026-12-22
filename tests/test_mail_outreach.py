"""Emails with automatic follow-ups, replies, and LinkedIn activity from the mailbox."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest

from automation.approvals import ApprovalManager
from config import settings
from integrations.email_account import EmailLoginError
from services.company_contact import find_company_contact
from services.email_outreach_service import EmailOutreachService
from services.mailbox_service import without_quoted
from tests.conftest import TEST_PIN
from tests.mail_servers import ADDRESS, PASSWORD, LocalAccount, LocalMail

NOW = datetime.now(timezone.utc)
HR = "careers@acme.com"


@pytest.fixture
def mail():
    server = LocalMail()
    yield server
    server.stop()


@pytest.fixture
def account(mail, tmp_path):
    acc = LocalAccount(tmp_path / "email.enc")
    acc.mail = mail
    acc.save(ADDRESS, PASSWORD, "imap", "smtp")
    return acc


@pytest.fixture
def emails(db, authority, account):
    return EmailOutreachService(db, ApprovalManager(db=db, authority=authority), account)


@pytest.fixture
def uploads(tmp_path, monkeypatch):
    folder = tmp_path / "uploads"
    folder.mkdir()
    monkeypatch.setattr(settings, "UPLOADS_DIR", folder)
    return folder


def ask(emails, approve=True, **extra):
    options = {"to": HR, "subject": "AI internship", "body": "Hello", **extra}
    result = emails.request(options.pop("to"), options.pop("subject"), options.pop("body"), **options)
    assert result["success"], result
    action = result["approval"]["action_id"]
    if approve:
        emails.approvals.approve(action, TEST_PIN)
    return action


def answer(mail, text="Yes, let us talk.", sender=HR, extra="", when=None):
    mail.receive(
        f"From: Asha <{sender}>\nTo: {ADDRESS}\nSubject: Re: AI internship\n"
        f"Message-ID: <r{len(mail.imap.mails)}@acme>\n"
        f"Date: {format_datetime(when or datetime.now(timezone.utc))}\n{extra}\n{text}\n"
    )


FOLLOW_UPS = [{"after_days": 4, "body": "Second"}, {"after_days": 5, "body": "Third"}]


def test_nothing_is_sent_without_the_pin(emails, mail):
    action = ask(emails, approve=False)
    assert emails.send_due(action)["status"] == "awaiting_approval" and emails.run_due() == []
    emails.db.transition_approval(action, {"awaiting_approval"}, "approved", {"signature": "made-up"})
    assert not emails.send_due(action)["success"]
    assert mail.smtp.sent == [] and emails.db.list_email_sends() == []


def test_follow_ups_go_out_by_themselves_in_one_thread(emails, mail):
    action = ask(emails, follow_ups=FOLLOW_UPS)
    assert emails.send_due(action)["status"] == "sent"
    assert emails.send_due(action)["status"] == "scheduled"
    assert emails.send_due(action, NOW + timedelta(days=5))["status"] == "sent"
    # Step times are stored as real time, so the third is 5 days after "now".
    assert emails.send_due(action, NOW + timedelta(days=6))["status"] == "sent"
    first, second, third = mail.smtp.sent
    assert second["In-Reply-To"] == first["Message-ID"] and first["Message-ID"] in third["References"]
    assert second["Subject"] == "Re: AI internship" and "Second" in second.get_content()
    assert emails.approvals.get_pending(action)["status"] == "completed"
    assert emails.send_due(action, NOW + timedelta(days=99))["status"] == "completed"
    assert len(mail.smtp.sent) == 3


def test_a_reply_stops_the_follow_ups(emails, mail):
    action = ask(emails, follow_ups=FOLLOW_UPS)
    emails.send_due(action)
    answer(mail, "I am away", extra="Auto-Submitted: auto-replied\n")
    answer(mail, "Old mail", when=NOW - timedelta(hours=9))
    answer(mail, "Not them", sender="x" + HR)
    answer(mail, "Yes, let us talk.\n\nOn Tue, 22 Dec 2026 at 10:00, Me <me@example.com> wrote:\n> Hello")
    result = emails.send_due(action, NOW + timedelta(days=5))
    assert result["status"] == "completed" and "replied" in result["message"]
    assert len(mail.smtp.sent) == 1
    replies = emails.db.list_inbox_events(source="email")
    assert sorted(r["kind"] for r in replies) == ["email_auto_reply", "email_reply"]
    reply = next(r for r in replies if r["kind"] == "email_reply")
    assert reply["body"] == "Yes, let us talk."
    assert emails.results() == {
        "people_emailed": 1, "bounced": 0, "replied": 1, "reply_rate_percent": 100
    }
    # Answer in the same thread.
    follow = emails.request(None, None, "Great!", reply_to_event=reply["id"])
    emails.approvals.approve(follow["approval"]["action_id"], TEST_PIN)
    emails.send_due(follow["approval"]["action_id"])
    assert mail.smtp.sent[-1]["In-Reply-To"] == reply["message_id"] and mail.smtp.sent[-1]["To"] == HR


def test_a_bounce_stops_the_follow_ups(emails, mail):
    action = ask(emails, follow_ups=FOLLOW_UPS)
    emails.send_due(action)
    answer(mail, f"Failed: {mail.smtp.sent[0]['Message-ID']}", sender="mailer-daemon@google.com")
    assert "does not work" in emails.send_due(action, NOW + timedelta(days=5))["message"]


def test_no_follow_up_when_replies_cannot_be_checked(emails, account, mail):
    action = ask(emails, follow_ups=FOLLOW_UPS)
    emails.send_due(action)
    account.offline = True
    assert emails.send_due(action, NOW + timedelta(days=5))["status"] == "waiting"
    account.offline = False
    assert emails.send_due(action, NOW + timedelta(days=5))["status"] == "sent"


def test_offline_is_tried_again_and_refused_is_not(emails, account, mail):
    action = ask(emails)
    account.offline = True
    assert emails.send_due(action)["status"] == "waiting"
    account.offline = False
    assert emails.send_due(action)["status"] == "sent"
    bad = ask(emails, to="nobody@acme.com")
    assert emails.send_due(bad)["status"] == "failed" and emails.send_due(bad)["status"] == "failed"
    mail.smtp.answer = "451 try later"
    later = ask(emails, to="b@acme.com")
    assert emails.send_due(later)["status"] == "waiting"


def test_unclear_result_is_never_repeated(emails, account, mail):
    action = ask(emails)
    real = account._smtp

    def breaks(host):
        server = real(host)
        server.send_message = lambda *a, **k: (_ for _ in ()).throw(TimeoutError())
        return server

    account._smtp = breaks
    assert emails.send_due(action)["status"] == "unknown"
    account._smtp = real
    assert emails.send_due(action)["status"] == "unknown" and mail.smtp.sent == []


def test_cancel_and_limits(emails, mail, monkeypatch):
    action = ask(emails, follow_ups=FOLLOW_UPS)
    assert len(emails.run_due()) == 1
    ask(emails, to="b@acme.com")
    assert emails.run_due() == []  # One minute between emails.
    assert len(emails.run_due(NOW + timedelta(minutes=5))) == 1
    emails.approvals.reject(action)
    assert emails.send_due(action, NOW + timedelta(days=5))["status"] == "rejected"
    monkeypatch.setattr(settings, "EMAIL_DAILY_LIMIT", 2)
    assert emails.send_due(ask(emails, to="c@acme.com"))["status"] == "waiting"
    assert len(mail.smtp.sent) == 2


def test_attachment_must_be_the_approved_file(emails, mail, uploads):
    (uploads / "cv.pdf").write_bytes(b"%PDF one")
    (uploads.parent / "secret.pdf").write_bytes(b"x")
    assert not emails.request(HR, "s", "b", attachment="../secret.pdf")["success"]
    emails.send_due(ask(emails, attachment="cv.pdf"))
    assert next(mail.smtp.sent[0].iter_attachments()).get_content() == b"%PDF one"
    action = ask(emails, to="b@acme.com", attachment="cv.pdf")
    (uploads / "cv.pdf").write_bytes(b"%PDF two")
    assert "changed after you approved" in emails.send_due(action)["message"]


@pytest.mark.parametrize(
    "bad",
    [
        {"to": "a@b.com, c@d.com"}, {"to": "a@b.com\nBcc: x@y.com"}, {"subject": "a\nBcc: x@y.com"},
        {"body": " "}, {"follow_ups": [{"after_days": 0, "body": "x"}]},
        {"follow_ups": [{"body": "x"}]}, {"follow_ups": FOLLOW_UPS * 2},
    ],
)
def test_bad_emails_are_refused(emails, bad):
    options = {"to": HR, "subject": "s", "body": "b", **bad}
    assert not emails.request(options.pop("to"), options.pop("subject"), options.pop("body"), **options)["success"]


def test_one_open_email_per_person(emails):
    ask(emails)
    assert not emails.request(HR.upper(), "again", "b")["success"]


# -- LinkedIn activity ---------------------------------------------------------
GOOD = (
    "Authentication-Results: mx.google.com; dkim=pass header.i=@linkedin.com; "
    "dmarc=pass header.from=linkedin.com\n"
)


def linkedin_mail(mail, sender, subject, body="", name="LinkedIn", auth=GOOD):
    mail.receive(
        f"{auth}From: {name} <{sender}>\nTo: {ADDRESS}\nSubject: {subject}\n"
        f"Message-ID: <m{len(mail.imap.mails)}@linkedin.com>\n"
        f"Date: {format_datetime(datetime.now(timezone.utc))}\nMIME-Version: 1.0\n"
        f"Content-Type: text/html; charset=utf-8\n\n{body}\n"
    )


def link(template, path):
    return (
        f'<a href="https://www.linkedin.com/comm{path}?lipi=urn%3Ali%3Apage%3Aemail_{template}%3Babc'
        '&amp;midToken=SECRET&amp;otpToken=SECRET">Open</a>'
    )


def test_linkedin_activity(emails, mail, db):
    linkedin_mail(
        mail, "messages-noreply@linkedin.com", "Asha Rao just messaged you",
        "<p>Hi, are you free?</p>" + link("member_message_v2", "/messaging/thread/2-abc/"),
    )
    linkedin_mail(
        mail, "invitations@linkedin.com", "I'd like to join your network",
        link("invite_01", "/in/ravi-k/"), name="Ravi K",
    )
    linkedin_mail(
        mail, "notifications-noreply@linkedin.com", "3 personas vieron tu perfil",
        link("wvmp_v2", "/me/profile-views/"),
    )
    linkedin_mail(mail, "security-noreply@linkedin.com", "Here's your verification code 123456")
    linkedin_mail(mail, "messages-noreply@linkedin.com", "Your PIN is 998877")
    linkedin_mail(mail, "messages-noreply@linkedin.com", "Boss messaged you", auth="")
    linkedin_mail(
        mail, "messages-noreply@linkedin.com", "Boss messaged you",
        auth="Authentication-Results: mx.google.com; dmarc=fail\nAuthentication-Results: evil; dmarc=pass\n",
    )
    linkedin_mail(mail, "messages-noreply@linkedin.com.evil.io", "Boss messaged you")
    result = emails.mailbox.check()
    assert result["new_linkedin_events"] == 3 and result["skipped_unverified"] == 3
    events = {e["kind"]: e for e in db.list_inbox_events(source="linkedin")}
    assert set(events) == {"message", "invitation", "profile_view"}
    assert events["message"]["person"] == "Asha Rao" and "are you free" in events["message"]["body"]
    assert events["message"]["link"] == "https://www.linkedin.com/messaging/thread/2-abc/"
    assert events["invitation"]["person"] == "Ravi K"
    assert "SECRET" not in str(events)
    assert emails.mailbox.check()["new_linkedin_events"] == 0
    assert emails.mailbox.check_if_due() is None
    # The mailbox is only read, never changed.
    assert all("PEEK" in c for c in mail.imap.commands if "FETCH" in c)
    assert not any(c.upper().startswith(("SELECT", "UID STORE", "UID COPY")) for c in mail.imap.commands)


def test_mailbox_problem_is_reported_once(emails, account, db):
    account.save(ADDRESS, "wrong", "imap", "smtp")
    with pytest.raises(EmailLoginError):
        account.check()
    assert "app password" in emails.mailbox.check()["message"]
    emails.mailbox.check()
    assert sum(n["title"] == "Mailbox problem" for n in db.list_notifications()) == 1


def test_login_is_stored_encrypted(account):
    assert PASSWORD.encode() not in account.path.read_bytes() and account.load()["password"] == PASSWORD


def test_without_quoted():
    assert without_quoted("Hi\nOn Monday I can call.\n> old") == "Hi\nOn Monday I can call."


def test_company_contact_leaves_out_people(monkeypatch):
    import httpx

    import services.company_contact as module
    from services.discovery_service import DiscoveryService

    def site(request):
        if request.url.path == "/careers":
            return httpx.Response(200, text="careers@acme.com asha.rao@acme.com hr@other.com")
        if request.url.path == "/contact":
            return httpx.Response(302, headers={"location": "http://127.0.0.1/admin"})
        return httpx.Response(200 if request.url.path == "/" else 404, text='<a href="mailto:info@acme.com">')

    monkeypatch.setattr(module, "why_blocked", lambda url: "no" if "127.0.0.1" in url else None)
    discovery = DiscoveryService()
    monkeypatch.setattr(discovery, "_client", lambda: httpx.Client(transport=httpx.MockTransport(site)))
    result = find_company_contact("https://www.acme.com/", discovery)
    assert [c["email"] for c in result["contacts"]] == ["careers@acme.com", "info@acme.com"]
