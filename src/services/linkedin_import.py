"""Import the user's own LinkedIn data archive (connections and messages).

LinkedIn gives every member a copy of their data: Settings & Privacy > Data
privacy > Get a copy of your data. That is the permitted way to look at your
network and inbox outside LinkedIn. It is a snapshot from the export date.

Since 20 December 2026 the archive no longer has the company and job title of
connections, so those fields are optional here. Email addresses are ignored.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from services.outreach_service import normalize_profile_url

MAX_FILE_BYTES = 200 * 1024 * 1024
_WANTED = {"connections.csv", "messages.csv"}
_DATE_FORMATS = ("%Y-%m-%d %H:%M:%S UTC", "%Y-%m-%d %H:%M:%S", "%m/%d/%y, %I:%M %p")


class ArchiveError(ValueError):
    """The archive cannot be read. The message is meant for the user."""


def _read_archive(path: Path) -> dict[str, str]:
    files: dict[str, bytes] = {}
    if path.is_dir():
        for child in path.iterdir():
            if child.is_file() and child.name.lower() in _WANTED:
                if child.stat().st_size > MAX_FILE_BYTES:
                    raise ArchiveError(f"{child.name} is too large.")
                files[child.name.lower()] = child.read_bytes()
    elif path.is_file() and path.suffix.lower() == ".zip":
        try:
            with zipfile.ZipFile(path) as archive:
                for info in archive.infolist():
                    name = info.filename.replace("\\", "/").rsplit("/", 1)[-1].lower()
                    if name in _WANTED:
                        if info.file_size > MAX_FILE_BYTES:
                            raise ArchiveError(f"{name} is too large.")
                        files[name] = archive.read(info)
        except zipfile.BadZipFile as exc:
            raise ArchiveError("That ZIP file is damaged. Download the archive again.") from exc
    elif path.is_file() and path.name.lower() in _WANTED:
        files[path.name.lower()] = path.read_bytes()
    else:
        raise ArchiveError(
            f"Nothing to import at {path}. Give the archive ZIP, its folder, Connections.csv or messages.csv."
        )
    if not files:
        raise ArchiveError("No Connections.csv or messages.csv in there. Ask LinkedIn for the larger archive.")
    return {name: data.decode("utf-8-sig", errors="replace") for name, data in files.items()}


def _rows(text: str, first_columns: tuple[str, ...]) -> list[dict[str, str]]:
    """Read CSV rows as dicts with lower-case keys, skipping notes above the header."""
    records = csv.reader(io.StringIO(text, newline=""))
    header: Optional[list[str]] = None
    out = []
    for record in records:
        cells = [c.strip() for c in record]
        if header is None:
            lowered = [c.lower() for c in cells]
            if all(col in lowered for col in first_columns):
                header = lowered
            continue
        if any(cells):
            out.append(dict(zip(header, cells)))
    if header is None:
        raise ArchiveError(f"Could not find the columns {', '.join(first_columns)}. LinkedIn may have changed the file.")
    return out


def _message_time(value: str) -> str:
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=timezone.utc).isoformat()
        except ValueError:
            continue
    return value


def _plain(text: str) -> str:
    text = re.sub(r"<br\s*/?>|</p>", "\n", text, flags=re.IGNORECASE)
    return re.sub(r"</?[a-zA-Z][^<>]*>", "", text).strip()


class LinkedInImportService:
    def __init__(self, db) -> None:
        self.db = db

    def import_archive(self, path: str | Path) -> dict[str, Any]:
        source = Path(path).expanduser()
        try:
            files = _read_archive(source)
            result: dict[str, Any] = {"success": True, "status": "completed"}
            if "connections.csv" in files:
                result["connections"] = self._import_connections(files["connections.csv"])
            if "messages.csv" in files:
                result["messages"] = self._import_messages(files["messages.csv"])
        except (ArchiveError, OSError) as exc:
            return {"success": False, "status": "failed", "message": str(exc)}
        return result

    def _import_connections(self, text: str) -> dict[str, Any]:
        found: dict[str, dict[str, Any]] = {}
        skipped = 0
        for row in _rows(text, ("first name", "last name", "url")):
            name = f"{row.get('first name', '')} {row.get('last name', '')}".strip()
            url = normalize_profile_url(row.get("url"))
            if not name or not url:
                skipped += 1  # Closed or hidden accounts have no name or link.
                continue
            found[url] = {
                "url": url,
                "name": name,
                "company": row.get("company") or None,
                "position": row.get("position") or None,
                "connected_on": row.get("connected on") or None,
            }
        new = self.db.save_linkedin_connections(list(found.values()))

        # Contacts who accepted the invitation move forward in the CRM.
        now_connected = []
        for contact in self.db.list_network_contacts():
            url = normalize_profile_url(contact.get("linkedin_url"))
            if url in found and contact["stage"] in {"researched", "connect_drafted", "connect_sent"}:
                self.db.update_network_contact(
                    contact["id"],
                    {
                        "stage": "connected",
                        "relationship_score": max(45, int(contact["relationship_score"] or 0)),
                        "next_followup_date": datetime.now().date().isoformat(),
                    },
                )
                now_connected.append(contact["name"])
        has_company = any(c["company"] for c in found.values())
        result = {
            "total": len(found),
            "new": new,
            "skipped_without_name_or_link": skipped,
            "contacts_now_connected": now_connected,
        }
        if found and not has_company:
            result["note"] = (
                "This archive has no company or job title. LinkedIn removed them from exports on "
                "20 December 2026. Companies from earlier imports are kept."
            )
        return result

    def _import_messages(self, text: str) -> dict[str, Any]:
        rows = _rows(text, ("conversation id", "from", "date", "content"))
        me = self._find_owner(rows)
        messages, repeats = [], defaultdict(int)
        for row in rows:
            sender_url = normalize_profile_url(row.get("sender profile url"))
            identity = "\x1f".join(
                [row["conversation id"], row.get("from", ""), row.get("date", ""), row.get("content", "")]
            )
            repeats[identity] += 1
            messages.append(
                {
                    "message_key": hashlib.sha256(f"{identity}\x1f{repeats[identity]}".encode()).hexdigest(),
                    "conversation_id": row["conversation id"],
                    "sender": row.get("from"),
                    "sender_url": sender_url,
                    "recipients": row.get("to"),
                    "sent_at": _message_time(row.get("date", "")),
                    "content": _plain(row.get("content", "")),
                    "is_mine": bool(me) and sender_url == me,
                }
            )
        result = {"total": len(messages), "new": self.db.save_linkedin_messages(messages)}
        if messages and not me:
            result["note"] = "Could not tell which messages are yours, so 'needs a reply' is not reliable."
        return result

    @staticmethod
    def _find_owner(rows: list[dict[str, str]]) -> Optional[str]:
        """The owner is the only person who takes part in every conversation."""
        conversations: dict[str, set[str]] = defaultdict(set)
        for row in rows:
            links = [row.get("sender profile url", "")]
            links += re.split(r"[,;]\s*", row.get("recipient profile urls", ""))
            conversations[row["conversation id"]].update(
                url for url in map(normalize_profile_url, links) if url
            )
        counts: dict[str, int] = defaultdict(int)
        for people in conversations.values():
            for url in people:
                counts[url] += 1
        ranked = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)
        if not ranked or (len(ranked) > 1 and ranked[0][1] == ranked[1][1]):
            return None
        return ranked[0][0]

    def list_inbox(self, needs_reply_only: bool = False, limit: int = 20) -> list[dict[str, Any]]:
        """One entry per conversation, newest first."""
        contacts = {
            normalize_profile_url(c.get("linkedin_url")): c["id"] for c in self.db.list_network_contacts()
        }
        contacts.pop(None, None)
        conversations: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for message in self.db.list_linkedin_messages():
            conversations[message["conversation_id"]].append(message)
        out = []
        for conversation_id, messages in conversations.items():
            last = messages[-1]
            others = [m for m in messages if not m["is_mine"]]
            person = others[-1]["sender"] if others else last["recipients"]
            url = others[-1]["sender_url"] if others else None
            if needs_reply_only and last["is_mine"]:
                continue
            out.append(
                {
                    "conversation_id": conversation_id,
                    "with": person,
                    "profile_url": url,
                    "contact_id": contacts.get(url),
                    "last_message_at": last["sent_at"],
                    "last_message_from_me": bool(last["is_mine"]),
                    "last_message": (last["content"] or "")[:500],
                    "message_count": len(messages),
                }
            )
        out.sort(key=lambda c: c["last_message_at"] or "", reverse=True)
        return out[:limit]
