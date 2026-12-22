"""Turns emails into events Claude can read.

Two kinds of email are read, and nothing else in the mailbox:
  - notifications that LinkedIn sends you (messages, invitations, profile views)
  - replies from people you emailed through this program

LinkedIn's security emails are skipped, because they can hold login codes.
"""

from __future__ import annotations

import hashlib
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import parseaddr, parsedate_to_datetime
from html import unescape
from typing import Any, Optional

from integrations.email_account import EmailAccount, EmailError, Inbox, header
from logger import logger

CHECK_EVERY = timedelta(minutes=5)
FIRST_LOOK_BACK = timedelta(days=14)
# Emails can arrive late, so each check looks a little further back than the last.
OVERLAP = timedelta(days=2)
WATCH_REPLIES_FOR = timedelta(days=60)
BODY_LIMIT = 4000

KINDS = (
    "message", "invitation", "invitation_accepted", "profile_view", "comment",
    "mention", "reaction", "post_stats", "job", "other",
)
_IMPORTANT = {
    "message": "New LinkedIn message",
    "invitation": "New LinkedIn invitation",
    "invitation_accepted": "Invitation accepted",
}
_SECRET_RE = re.compile(
    r"\b(pin|passcode|password|verification|verify|security|sign[- ]?in|log[- ]?in|one[- ]?time|code)\b", re.I
)
# LinkedIn names its email template in every link. That works in all languages.
_TEMPLATE_RE = re.compile(r"(?:lipi=urn(?:%3A|:)li(?:%3A|:)page(?:%3A|:)|trk=eml-)([A-Za-z0-9_\-]+)")
_TEMPLATE_KINDS = (
    ("message", r"member_message|messaging|inmail"),
    ("invitation_accepted", r"accept"),
    ("invitation", r"invit"),
    ("profile_view", r"wvmp|profile_view|viewed"),
    ("mention", r"mention"),
    ("comment", r"comment"),
    ("reaction", r"react|like"),
    ("post_stats", r"analytics"),
    ("job", r"job|hiring|career"),
)
_SUBJECT_KINDS = (
    ("invitation_accepted", r"accepted your invitation|is now a connection|new connection"),
    ("message", r"\bmessaged you|sent you a message|new messages?\b|inmail"),
    ("invitation", r"invitation|wants to connect|like to connect|join your network"),
    ("profile_view", r"viewed your profile|profile views?|looking at your profile"),
    ("mention", r"mentioned you"),
    ("comment", r"commented|replied to your"),
    ("reaction", r"reacted|liked your"),
    ("post_stats", r"impressions"),
    ("job", r"\bjobs?\b|hiring|your application"),
)


def _part_text(message: EmailMessage, kind: str) -> str:
    try:
        part = message.get_body(preferencelist=(kind,))
        return str(part.get_content()) if part else ""
    except Exception:  # Unknown charset or broken structure from the outside.
        return ""


def _html_to_text(html: str) -> str:
    html = re.sub(r"(?is)<(style|script|head|title)\b.*?</\1>", " ", html)
    html = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", html)
    return unescape(re.sub(r"<[^>]*>", " ", html))


def _tidy(text: str) -> str:
    text = re.sub(r"[\u200b-\u200f\u034f\ufeff\xad]", "", text)
    lines = [re.sub(r"[ \t\xa0]+", " ", line).strip() for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def message_text(message: EmailMessage) -> str:
    return _tidy(_part_text(message, "plain") or _html_to_text(_part_text(message, "html")))


def without_quoted(text: str) -> str:
    """Cut the quoted original off a reply."""
    lines = []
    for line in text.splitlines():
        # Gmail sometimes breaks "On <date>, <name> wrote:" over two lines.
        if re.match(r"^(On .{5,200}wrote:|On .*\b\d{4}\b.*(at|,)|-{2,} ?Original Message|From: .+@)", line):
            break
        if not line.startswith(">"):
            lines.append(line)
    return "\n".join(lines).strip()


def received_at(message: EmailMessage) -> datetime:
    now = datetime.now(timezone.utc)
    try:
        moment = parsedate_to_datetime(header(message, "Date"))
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return min(moment.astimezone(timezone.utc), now)
    except (TypeError, ValueError, OverflowError):
        return now


def is_from_linkedin(message: EmailMessage) -> bool:
    """True if the sender is linkedin.com and your mail provider confirmed it."""
    domain = parseaddr(header(message, "From"))[1].rpartition("@")[2].lower()
    if domain != "linkedin.com" and not domain.endswith(".linkedin.com"):
        return False
    # The first header is the one your own provider added. Others can be forged.
    results = (message.get_all("Authentication-Results") or [""])[0]
    return bool(re.search(r"\bdmarc=pass\b", str(results), re.I))


def _links(message: EmailMessage) -> list[str]:
    source = unescape(_part_text(message, "html")) + "\n" + _part_text(message, "plain")
    return re.findall(r"https://[a-z.]*linkedin\.com/[^\s\"'<>)]+", source)


def _clean_link(kind: str, links: list[str]) -> Optional[str]:
    """A usable link without LinkedIn's login tokens, which are in the query."""
    wanted = {
        "message": "/messaging/",
        "invitation": "/in/",
        "invitation_accepted": "/in/",
        "comment": "/feed/update/",
        "mention": "/feed/update/",
        "reaction": "/feed/update/",
        "job": "/jobs/view/",
    }.get(kind)
    fallback = {
        "message": "https://www.linkedin.com/messaging/",
        "invitation": "https://www.linkedin.com/mynetwork/invitation-manager/",
        "profile_view": "https://www.linkedin.com/me/profile-views/",
    }.get(kind)
    for link in links:
        path = urllib.parse.urlsplit(link).path.replace("/comm/", "/", 1)
        if wanted and path.startswith(wanted):
            return "https://www.linkedin.com" + path
    return fallback


def classify(sender: str, subject: str, links: list[str]) -> str:
    templates = " ".join(t for link in links for t in _TEMPLATE_RE.findall(link)[:2]).lower()
    # The subject says what this email is about. Templates cover other languages.
    for kind, pattern in _SUBJECT_KINDS:
        if re.search(pattern, subject, re.I):
            return kind
    if sender.startswith("invitations@"):
        return "invitation"
    if sender.startswith(("messaging-digest", "inmail", "hit-reply")):
        return "message"
    if sender.startswith(("jobalerts", "jobs-")):
        return "job"
    main = re.search(r"email_[a-z0-9_]+", templates)
    for text in (main.group(0) if main else "", templates):
        for kind, pattern in _TEMPLATE_KINDS:
            if re.search(pattern, text):
                return kind
    return "other"


def _person(display_name: str, subject: str) -> Optional[str]:
    name = re.sub(r"\s+(via|on|from|through) LinkedIn$", "", display_name, flags=re.I).strip()
    if name and not name.lower().startswith("linkedin"):
        return name
    match = re.match(
        r"^(.{2,60}?),? (?:just )?(?:messaged|sent you|accepted|commented|mentioned|reacted|liked|viewed|wants|replied)\b",
        subject,
    )
    name = match.group(1) if match else ""
    return None if not name or re.match(r"^\d|^(you|your|people|someone)\b", name, re.I) else name


class MailboxService:
    def __init__(self, db, account: Optional[EmailAccount] = None) -> None:
        self.db = db
        self.account = account or EmailAccount()

    def check_if_due(self, now: Optional[datetime] = None) -> Optional[dict[str, Any]]:
        now = now or datetime.now(timezone.utc)
        last = self.db.get_preference("mailbox_last_try")
        if last and now - datetime.fromisoformat(last) < CHECK_EVERY:
            return None
        return self.check(now)

    def check(self, now: Optional[datetime] = None) -> dict[str, Any]:
        """Read new LinkedIn emails and replies."""
        now = now or datetime.now(timezone.utc)
        if not self.account.path.exists():
            return {
                "success": False,
                "status": "not_connected",
                "message": "No email account is connected. The user runs: python runner.py connect-email",
            }
        self.db.set_preference("mailbox_last_try", now.isoformat())
        try:
            with self.account.inbox() as inbox:
                new, unverified = self._read_linkedin(inbox, now)
                replies = self._read_replies(inbox, now)
        except EmailError as exc:
            if self.db.get_preference("mailbox_error") != str(exc):
                self.db.set_preference("mailbox_error", str(exc))
                self.db.add_notification("mailbox", "Mailbox problem", str(exc), "error")
            return {"success": False, "status": "failed", "message": str(exc)}
        self.db.set_preference("mailbox_error", None)
        self.db.set_preference("mailbox_last_check", now.isoformat())
        return {
            "success": True,
            "status": "completed",
            "new_linkedin_events": new,
            "new_replies": replies,
            "skipped_unverified": unverified,
        }

    def _read_linkedin(self, inbox: Inbox, now: datetime) -> tuple[int, int]:
        last = self.db.get_preference("mailbox_last_check")
        since = datetime.fromisoformat(last) - OVERLAP if last else now - FIRST_LOOK_BACK
        new = unverified = 0
        for uid in inbox.search_from("linkedin.com", since):
            message = inbox.fetch(uid)
            if message is None:
                continue
            name, sender = parseaddr(header(message, "From"))
            sender, subject = sender.lower(), header(message, "Subject")
            if not is_from_linkedin(message):
                unverified += 1
                continue
            links = _links(message)
            kind = classify(sender, subject, links)
            person = _person(name, subject)
            if sender.startswith("security") or (kind == "other" and _SECRET_RE.search(subject)):
                continue
            message_id = header(message, "Message-ID")
            stored = self.db.add_inbox_event(
                {
                    "event_key": self._key(message_id or f"{sender}{subject}{header(message, 'Date')}"),
                    "source": "linkedin",
                    "kind": kind,
                    "person": person,
                    "from_address": sender,
                    "subject": subject[:300],
                    # Links in the text hold login tokens, so they are left out.
                    "body": re.sub(r"https?://\S+", "", message_text(message)).strip()[:BODY_LIMIT],
                    "link": _clean_link(kind, links),
                    "received_at": received_at(message).isoformat(),
                }
            )
            if stored:
                new += 1
                if kind in _IMPORTANT:
                    self.db.add_notification("linkedin", _IMPORTANT[kind], subject[:300])
        return new, unverified

    def _read_replies(self, inbox: Inbox, now: datetime) -> int:
        """Look for answers to every email sent in the last weeks."""
        first_sent: dict[str, dict[str, Any]] = {}
        for send in sorted(self.db.list_email_sends(), key=lambda s: s["at"]):
            if send["status"] in {"sent", "unknown"} and now - datetime.fromisoformat(send["at"]) < WATCH_REPLIES_FOR:
                first_sent.setdefault(send["action_id"], send)
        return sum(self.read_replies_to(inbox, send) for send in first_sent.values())

    def read_replies_to(self, inbox: Inbox, send: dict[str, Any]) -> int:
        address, action_id = send["to_address"].lower(), send["action_id"]
        sent_at = datetime.fromisoformat(send["at"])
        message_ids = [s["message_id"] for s in self.db.list_email_sends(action_id)]
        found = 0
        for sender in (address, "mailer-daemon", "postmaster"):
            for uid in inbox.search_from(sender, sent_at - timedelta(days=1), limit=30):
                message = inbox.fetch(uid)
                # The clock on the other side can be a few minutes off.
                if message is None or received_at(message) < sent_at - timedelta(minutes=10):
                    continue
                name, from_address = parseaddr(header(message, "From"))
                if sender == address:
                    if from_address.lower() != address:
                        continue
                    automatic = header(message, "Auto-Submitted").lower() not in {"", "no"}
                    kind = "email_auto_reply" if automatic else "email_reply"
                    body = without_quoted(message_text(message))
                else:
                    if not self._mentions(message, message_ids):
                        continue
                    kind, body = "email_bounce", "This address could not receive the email."
                subject = header(message, "Subject")
                message_id = header(message, "Message-ID")
                stored = self.db.add_inbox_event(
                    {
                        "event_key": self._key(f"{action_id}{message_id or uid.decode()}"),
                        "source": "email",
                        "kind": kind,
                        "person": name or address,
                        "from_address": from_address.lower(),
                        "subject": subject[:300],
                        "body": body[:BODY_LIMIT],
                        "message_id": message_id,
                        "action_id": action_id,
                        "received_at": received_at(message).isoformat(),
                    }
                )
                if stored:
                    found += 1
                    title = {"email_reply": "Reply received", "email_bounce": "Email not delivered"}.get(kind)
                    if title:
                        self.db.add_notification("email", title, f"{name or address}: {subject}"[:300])
        if found:
            logger.info("Mailbox: %s new answers for %s", found, action_id)
        return found

    @staticmethod
    def _mentions(message: EmailMessage, message_ids: list[str]) -> bool:
        """True if a delivery failure notice is about one of our emails."""
        try:
            raw = message.as_bytes(policy=message.policy.clone(refold_source="none"))
        except Exception:
            return False
        return any(mid.encode() in raw for mid in message_ids)

    @staticmethod
    def _key(value: str) -> str:
        return hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()
