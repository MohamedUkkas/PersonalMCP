"""Queue of LinkedIn messages that the user sends by hand.

LinkedIn has no public API for messages or invitations and bans tools that send
them automatically. So the server prepares the text, the runner page copies it
and opens the profile, and the user presses Send on LinkedIn.
"""

from __future__ import annotations

import re
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

INVITATION_LIMIT = 300
FREE_INVITATION_LIMIT = 200
MESSAGE_LIMIT = 8000
QUEUED, SENT, DRAFT = "queued", "sent", "draft"
INVITATION_TYPES = {"connect_note", "connection_request"}

_PROFILE_PATH_RE = re.compile(r"^/in/[^/?#]+")


def normalize_profile_url(url: Optional[str]) -> Optional[str]:
    """Return https://www.linkedin.com/in/<name>, or None if it is not a profile link."""
    if not url:
        return None
    value = url.strip()
    if "://" not in value:
        value = "https://" + value
    try:
        parts = urllib.parse.urlsplit(value)
        host = (parts.hostname or "").lower()
    except ValueError:
        return None
    if parts.scheme not in {"http", "https"}:
        return None
    if host != "linkedin.com" and not host.endswith(".linkedin.com"):
        return None
    match = _PROFILE_PATH_RE.match(parts.path)
    if not match:
        return None
    slug = urllib.parse.unquote(match.group(0)[4:]).lower()
    return "https://www.linkedin.com/in/" + urllib.parse.quote(slug, safe="")


def people_search_url(name: str, company: str) -> str:
    query = urllib.parse.urlencode({"keywords": f"{name} {company}".strip()})
    return f"https://www.linkedin.com/search/results/people/?{query}"


class OutreachService:
    def __init__(self, db) -> None:
        self.db = db

    def _describe(self, touch: dict[str, Any], contact: dict[str, Any]) -> dict[str, Any]:
        profile = normalize_profile_url(contact.get("linkedin_url"))
        return {
            "touchpoint_id": touch["id"],
            "contact_id": touch["contact_id"],
            "name": contact["name"],
            "role": contact.get("role"),
            "company": contact["company"],
            "kind": "invitation" if touch["touch_type"] in INVITATION_TYPES else "message",
            "message": touch["message"],
            "characters": len(touch["message"]),
            "open_url": profile or people_search_url(contact["name"], contact["company"]),
            "has_profile_link": bool(profile),
        }

    def queue(
        self,
        *,
        touchpoint_id: Optional[int] = None,
        contact_id: Optional[int] = None,
        message: Optional[str] = None,
        kind: str = "message",
    ) -> dict[str, Any]:
        """Queue an existing draft, or a new message for a contact."""

        def fail(text: str) -> dict[str, Any]:
            return {"success": False, "status": "failed", "message": text}

        if touchpoint_id is not None:
            touch = self.db.get_network_touchpoint(touchpoint_id)
            if not touch or touch["direction"] != "outbound":
                return fail(f"Draft {touchpoint_id} not found.")
            text, touch_type = touch["message"], touch["touch_type"]
            contact_id = touch["contact_id"]
        else:
            if kind not in {"message", "invitation"}:
                return fail("kind must be 'message' or 'invitation'.")
            text = (message or "").strip()
            if contact_id is None or not text:
                return fail("Give a touchpoint_id, or a contact_id with a message.")
            touch, touch_type = None, "connect_note" if kind == "invitation" else "message"

        contact = self.db.get_network_contact(contact_id)
        if not contact:
            return fail(f"Contact {contact_id} not found.")
        is_invitation = touch_type in INVITATION_TYPES
        limit = INVITATION_LIMIT if is_invitation else MESSAGE_LIMIT
        if len(text) > limit:
            return fail(f"The text has {len(text)} characters. The limit is {limit}.")

        if touch is None:
            new_id = self.db.add_network_touchpoint(
                {"contact_id": contact_id, "touch_type": touch_type, "message": text, "status": QUEUED}
            )
            touch = self.db.get_network_touchpoint(new_id)
        elif not self.db.transition_touchpoint(touch["id"], {DRAFT}, QUEUED):
            return fail(f"This draft is already '{touch['status']}'.")

        result = {
            "success": True,
            "status": QUEUED,
            "item": self._describe(touch, contact),
            "message": "Queued. The user sends it by hand from the runner page.",
        }
        if is_invitation and len(text) > FREE_INVITATION_LIMIT:
            result["warning"] = (
                f"The note has {len(text)} characters. LinkedIn may limit free accounts to "
                f"{FREE_INVITATION_LIMIT}."
            )
        return result

    def list_queue(self) -> list[dict[str, Any]]:
        return [self._describe(row, row) for row in self.db.list_touchpoints_by_status(QUEUED)]

    def mark_sent(self, touchpoint_id: int) -> bool:
        """Record that the user sent it, and set the contact's stage and follow-up."""
        touch = self.db.get_network_touchpoint(touchpoint_id)
        if not touch or not self.db.transition_touchpoint(touchpoint_id, {QUEUED}, SENT):
            return False
        contact = self.db.get_network_contact(touch["contact_id"])
        if contact:
            updates: dict[str, Any] = {
                "last_touch_at": datetime.now(timezone.utc).isoformat(),
                "next_followup_date": (date.today() + timedelta(days=7)).isoformat(),
            }
            if touch["touch_type"] in INVITATION_TYPES and contact["stage"] in {
                "researched",
                "connect_drafted",
            }:
                updates["stage"] = "connect_sent"
                updates["relationship_score"] = max(25, int(contact["relationship_score"] or 0))
            self.db.update_network_contact(contact["id"], updates)
        return True

    def unqueue(self, touchpoint_id: int) -> bool:
        """Take a message out of the queue and keep it as a draft."""
        return self.db.transition_touchpoint(touchpoint_id, {QUEUED}, DRAFT)
