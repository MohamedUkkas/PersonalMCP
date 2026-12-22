"""Emails that go out by themselves after one approval.

The user approves the recipient, the first email, and every follow-up together.
After that the runner sends each one when it is due. It looks for a reply right
before every follow-up and stops when there is one.

Each step is reserved in ``email_sends`` before it is sent, so two processes
cannot send the same email, and an unclear result is never repeated.
"""

from __future__ import annotations

import mimetypes
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import Any, Optional

from automation.approvals import APPROVED, AWAITING, ApprovalManager
from config import settings
from integrations.email_account import (
    EmailAccount,
    EmailError,
    EmailOfflineError,
    EmailUncertainError,
)
from logger import logger
from services.mailbox_service import MailboxService
from services.publishing_service import local_time_text, parse_user_time
from uploads import fingerprint, find_upload

ACTION = "send_email"
MAX_FOLLOW_UPS = 3
MAX_BODY = 10_000
INTERRUPTED_AFTER = timedelta(minutes=10)
BETWEEN_EMAILS = timedelta(minutes=1)
_ADDRESS_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}$")
STOP_KINDS = {"email_reply": "They replied", "email_bounce": "The address does not work"}


def _fail(message: str, status: str = "failed") -> dict[str, Any]:
    return {"success": False, "status": status, "message": message}


class EmailOutreachService:
    def __init__(
        self,
        db,
        approvals: Optional[ApprovalManager] = None,
        account: Optional[EmailAccount] = None,
        mailbox: Optional[MailboxService] = None,
    ) -> None:
        self.db = db
        self.approvals = approvals or ApprovalManager(db=db)
        self.account = account or EmailAccount()
        self.mailbox = mailbox or MailboxService(db, self.account)

    # -- requests ------------------------------------------------------
    def clean_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate an email. Raises ValueError with a readable message."""
        to = str(payload.get("to") or "").strip().lower()
        if not _ADDRESS_RE.match(to):
            raise ValueError("Give exactly one valid email address.")
        subject = str(payload.get("subject") or "").strip()
        if not subject or len(subject) > 200 or re.search(r"[\x00-\x1f\x7f]", subject):
            raise ValueError("The subject must be one line of 1 to 200 characters.")
        body = str(payload.get("content") or "").strip()
        if not body or len(body) > MAX_BODY:
            raise ValueError(f"The email must have 1 to {MAX_BODY} characters.")
        follow_ups = []
        for item in payload.get("follow_ups") or []:
            try:
                days, text = int(item["after_days"]), str(item["body"]).strip()
            except (KeyError, TypeError, ValueError):
                raise ValueError('Each follow-up needs {"after_days": 4, "body": "..."}.') from None
            if not 2 <= days <= 60:
                raise ValueError("A follow-up must come 2 to 60 days after the email before it.")
            if not text or len(text) > MAX_BODY:
                raise ValueError("A follow-up cannot be empty or too long.")
            follow_ups.append({"after_days": days, "body": text})
        if len(follow_ups) > MAX_FOLLOW_UPS:
            raise ValueError(f"Use at most {MAX_FOLLOW_UPS} follow-ups.")
        cleaned: dict[str, Any] = {"to": to, "subject": subject, "content": body, "follow_ups": follow_ups}
        if payload.get("send_at"):
            cleaned["send_at"] = parse_user_time(str(payload["send_at"])).isoformat()
        attachment = payload.get("attachment")
        if attachment:
            path = find_upload(str(attachment))
            cleaned["attachment"] = path.name
            cleaned["attachment_sha256"] = fingerprint(path)
        for key in ("contact_id", "in_reply_to"):
            if payload.get(key):
                cleaned[key] = payload[key]
        return cleaned

    def _is_open(self, record: dict[str, Any]) -> bool:
        return record["action_type"] == ACTION and record["status"] in {AWAITING, APPROVED}

    def request(
        self,
        to: Optional[str],
        subject: Optional[str],
        body: str,
        *,
        follow_ups: Optional[list[dict[str, Any]]] = None,
        send_at: Optional[str] = None,
        attachment: Optional[str] = None,
        contact_id: Optional[int] = None,
        reply_to_event: Optional[int] = None,
    ) -> dict[str, Any]:
        in_reply_to = None
        if reply_to_event is not None:
            event = self.db.get_inbox_event(reply_to_event)
            if not event or event["kind"] not in {"email_reply", "email_auto_reply"}:
                return _fail(f"Reply {reply_to_event} not found. Use an id from list_email_replies.")
            to, in_reply_to = event["from_address"], event["message_id"]
            subject = event["subject"] if event["subject"].lower().startswith("re:") else f"Re: {event['subject']}"
        if contact_id is not None and not self.db.get_network_contact(contact_id):
            return _fail(f"Contact {contact_id} not found.")
        try:
            payload = self.clean_payload(
                {
                    "to": to,
                    "subject": subject,
                    "content": body,
                    "follow_ups": follow_ups,
                    "send_at": send_at,
                    "attachment": attachment,
                    "contact_id": contact_id,
                    "in_reply_to": in_reply_to,
                }
            )
        except ValueError as exc:
            return _fail(str(exc))
        if any(
            self._is_open(r) and r["content"]["to"] == payload["to"] for r in self.approvals.list_all(limit=1000)
        ):
            return _fail(f"There is already an open email to {payload['to']}. Cancel or edit that one first.")
        earlier = [s for s in self.db.list_email_sends() if s["to_address"] == payload["to"] and s["status"] != "failed"]
        approval = self.approvals.require_approval(
            action_id=f"email-{uuid.uuid4().hex[:10]}",
            action_type=ACTION,
            payload=payload,
            target=payload["to"],
            source_info="email_outreach",
            expected_result=f"Email {payload['to']} from your own mailbox.",
            risks="Goes out by itself once approved. Follow-ups stop when they reply.",
            permission_status="connected" if self.account.path.exists() else "email_not_connected",
        )
        result = {
            "success": True,
            "status": AWAITING,
            "approval": approval,
            "approval_url": settings.approval_url,
            "message": (
                f"Waiting for the user's PIN at {settings.approval_url}. After that the first email "
                "and the follow-ups are sent automatically."
            ),
        }
        if earlier:
            result["warning"] = f"{payload['to']} already got {len(earlier)} email(s) from you."
        if not self.account.path.exists():
            result["setup_needed"] = "No mailbox is connected yet. The user runs: python runner.py connect-email"
        return result

    # -- sending -------------------------------------------------------
    def _next_step(self, record: dict[str, Any], sends: list[dict[str, Any]]) -> tuple[int, datetime]:
        step, content = len(sends), record["content"]
        if step == 0:
            when = content.get("send_at")
            return 0, parse_user_time(when) if when else datetime.min.replace(tzinfo=timezone.utc)
        wait = timedelta(days=content["follow_ups"][step - 1]["after_days"])
        return step, datetime.fromisoformat(sends[-1]["at"]) + wait

    def _sent_today(self, now: datetime) -> int:
        return sum(
            1 for s in self.db.list_email_sends()
            if s["status"] != "failed" and now - datetime.fromisoformat(s["at"]) < timedelta(days=1)
        )

    def _close(self, record: dict[str, Any], status: str, note: str, problem: bool = False) -> dict[str, Any]:
        if self.approvals.close_if(record["action_id"], APPROVED, status, note) and problem:
            self.db.add_notification("email", "Email problem", f"{record['content']['to']}: {note}", "error")
        return {"success": not problem, "status": status, "message": note, "action_id": record["action_id"]}

    def send_due(self, action_id: str, now: Optional[datetime] = None) -> dict[str, Any]:
        """Send the next email of one approved sequence if it is time."""
        now = now or datetime.now(timezone.utc)
        record = self.approvals.get_pending(action_id)
        if not record or record["action_type"] != ACTION:
            return _fail(f"Email '{action_id}' not found.")
        if record["status"] != APPROVED:
            return _fail(record.get("decision_notes") or f"This email is '{record['status']}'.", record["status"])
        content = record["content"]
        sends = self.db.list_email_sends(action_id)
        if sends and sends[-1]["status"] == "sending":
            if now - datetime.fromisoformat(sends[-1]["at"]) < INTERRUPTED_AFTER:
                return _fail("This email is being sent right now.", "sending")
            self.db.finish_email_send(action_id, sends[-1]["step"], "unknown")
            return self._close(
                record, "unknown", "Interrupted while sending. Look in your Sent folder. It will not be sent again.", True
            )
        if len(sends) > len(content["follow_ups"]):
            return self._close(record, "completed", "All emails were sent.")
        step, due = self._next_step(record, sends)
        if due > now:
            return _fail(f"The next email goes out on {local_time_text(due)}.", "scheduled")
        if self._sent_today(now) >= settings.EMAIL_DAILY_LIMIT:
            return _fail(f"The limit of {settings.EMAIL_DAILY_LIMIT} emails a day is reached. It goes out later.", "waiting")

        if step:
            try:
                with self.account.inbox() as inbox:
                    self.mailbox.read_replies_to(inbox, sends[0])
            except EmailError as exc:
                return _fail(f"The follow-up waits, because replies could not be checked: {exc}", "waiting")
            kinds = {e["kind"] for e in self.db.list_inbox_events(action_id=action_id)}
            for kind, why in STOP_KINDS.items():
                if kind in kinds:
                    return self._close(record, "completed", f"{why}, so the follow-ups were stopped.")

        try:
            message = self._build(content, step, sends)
        except ValueError as exc:
            return self._close(record, "failed", str(exc), True)
        if not self.db.claim_email_send(action_id, step, content["to"], message["Message-ID"]):
            return _fail("This email is being sent right now.", "sending")
        # Checked after reserving the step, so a cancel up to this moment counts.
        ok, reason = self.approvals.verify_approval(action_id, ACTION, record["target"], content)
        if not ok:
            self.db.finish_email_send(action_id, step, None)
            return _fail(reason, self.approvals.get_pending(action_id)["status"])
        try:
            self.account.send(message)
        except EmailOfflineError as exc:
            self.db.finish_email_send(action_id, step, None)
            return _fail(f"{exc} It will be tried again.", "waiting")
        except EmailUncertainError as exc:
            self.db.finish_email_send(action_id, step, "unknown")
            return self._close(record, "unknown", str(exc), True)
        except EmailError as exc:
            self.db.finish_email_send(action_id, step, "failed")
            return self._close(record, "failed", str(exc), True)
        except Exception:
            logger.exception("Sending %s failed", action_id)
            self.db.finish_email_send(action_id, step, "unknown")
            return self._close(record, "unknown", "Unexpected error. Look in your Sent folder.", True)

        self.db.finish_email_send(action_id, step, "sent")
        self._record_contact(content, step)
        self.db.add_notification("email", "Follow-up sent" if step else "Email sent", f"{content['to']}: {content['subject']}")
        if step == len(content["follow_ups"]):
            self._close(record, "completed", "All emails were sent.")
        return {"success": True, "status": "sent", "action_id": action_id, "message": f"Sent to {content['to']}."}

    def _build(self, content: dict[str, Any], step: int, sends: list[dict[str, Any]]) -> EmailMessage:
        address = self.account.address
        message = EmailMessage()
        message["From"] = address or "not-connected@localhost"
        message["To"] = content["to"]
        message["Date"] = formatdate(localtime=True)
        message["Message-ID"] = make_msgid(domain=(address or "@localhost").rpartition("@")[2])
        subject, body = content["subject"], content["content"]
        thread = [content["in_reply_to"]] if content.get("in_reply_to") else []
        if step:
            body = content["follow_ups"][step - 1]["body"]
            subject = subject if subject.lower().startswith("re:") else f"Re: {subject}"
            thread += [s["message_id"] for s in sends]
        message["Subject"] = subject
        if thread:
            message["In-Reply-To"] = thread[-1]
            message["References"] = " ".join(thread)
        message.set_content(body)
        if content.get("attachment") and not step:
            path = find_upload(content["attachment"])
            data = path.read_bytes()
            if fingerprint(path) != content["attachment_sha256"]:
                raise ValueError(f"{path.name} changed after you approved it. Ask for a new email.")
            main, _, sub = (mimetypes.guess_type(path.name)[0] or "application/octet-stream").partition("/")
            message.add_attachment(data, maintype=main, subtype=sub, filename=path.name)
        return message

    def _record_contact(self, content: dict[str, Any], step: int) -> None:
        contact_id = content.get("contact_id")
        if not contact_id or not self.db.get_network_contact(contact_id):
            return
        text = content["follow_ups"][step - 1]["body"] if step else content["content"]
        self.db.add_network_touchpoint(
            {"contact_id": contact_id, "touch_type": "email", "message": text, "status": "sent"}
        )
        self.db.update_network_contact(
            contact_id,
            {
                "last_touch_at": datetime.now(timezone.utc).isoformat(),
                "next_followup_date": (date.today() + timedelta(days=7)).isoformat(),
            },
        )

    def run_due(self, now: Optional[datetime] = None) -> list[dict[str, Any]]:
        """Send at most one email, so a batch goes out slowly."""
        if not self.account.path.exists():
            return []
        now = now or datetime.now(timezone.utc)
        sends = self.db.list_email_sends()
        if sends and now - datetime.fromisoformat(sends[0]["at"]) < BETWEEN_EMAILS:
            return []
        for record in reversed(self.approvals.list_all(status=APPROVED, limit=1000)):
            if record["action_type"] != ACTION:
                continue
            result = self.send_due(record["action_id"], now)
            if result["status"] not in {"scheduled", "sending", "waiting"}:
                return [{"action_id": record["action_id"], **result}]
        return []

    # -- reading -------------------------------------------------------
    def list_emails(self, limit: int = 50) -> list[dict[str, Any]]:
        out = []
        for record in self.approvals.list_all(limit=1000):
            if record["action_type"] != ACTION:
                continue
            content, sends = record["content"], self.db.list_email_sends(record["action_id"])
            kinds = {e["kind"] for e in self.db.list_inbox_events(action_id=record["action_id"])}
            item = {
                "action_id": record["action_id"],
                "to": content["to"],
                "subject": content["subject"],
                "status": record["status"],
                "sent": sum(s["status"] == "sent" for s in sends),
                "planned": 1 + len(content["follow_ups"]),
                "replied": "email_reply" in kinds,
                "bounced": "email_bounce" in kinds,
                "note": record.get("decision_notes"),
            }
            if record["status"] == APPROVED and len(sends) <= len(content["follow_ups"]):
                _, due = self._next_step(record, sends)
                item["next_email"] = local_time_text(max(due, datetime.now(timezone.utc)))
            out.append(item)
        return out[:limit]

    def results(self) -> dict[str, Any]:
        """Reply rate, counted only from what really happened."""
        people: dict[str, dict[str, bool]] = {}
        for item in self.list_emails(limit=1000):
            if item["sent"]:
                person = people.setdefault(item["to"], {"replied": False, "bounced": False})
                person["replied"] |= item["replied"]
                person["bounced"] |= item["bounced"]
        reached = sum(not p["bounced"] for p in people.values())
        replied = sum(p["replied"] for p in people.values())
        return {
            "people_emailed": len(people),
            "bounced": len(people) - reached,
            "replied": replied,
            "reply_rate_percent": round(100 * replied / reached) if reached else None,
        }
