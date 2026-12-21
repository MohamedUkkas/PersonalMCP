"""Content-bound Level 1-4 human approval engine backed by SQLite.

Every approval binds a SHA-256 hash of (action_type, target, content).
If proposed content is edited after approval, the approval is automatically
invalidated and reset to ``awaiting_approval`` so the user must re-approve
the exact modified payload before execution.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Optional

from permissions import LEVEL_EXTERNAL, LEVEL_SENSITIVE


def compute_content_hash(action_type: str, target: str, content: Any) -> str:
    """Compute a canonical SHA-256 hash binding approval to exact content."""
    canonical = json.dumps(
        {"action_type": action_type, "target": target, "content": content},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ApprovalManager:
    """Manages content-bound approval requests (SQLite-backed when db is provided)."""

    def __init__(self, db=None) -> None:
        self.db = db
        self._pending: dict[str, dict[str, Any]] = {}

    def require_approval(
        self,
        action_id: str,
        action_type: str,
        payload: dict[str, Any],
        *,
        level: int = LEVEL_EXTERNAL,
        target: str = "",
        source_info: Optional[str] = None,
        expected_result: Optional[str] = None,
        risks: Optional[str] = None,
        permission_status: Optional[str] = None,
    ) -> dict[str, Any]:
        """Record a content-bound approval request as awaiting_approval."""
        now = datetime.now(timezone.utc).isoformat()
        target_val = target or str(payload.get("target") or payload.get("recipient") or "linkedin")
        content_hash = compute_content_hash(action_type, target_val, payload)
        record = {
            "action_id": action_id,
            "level": max(int(level), 1),
            "action_type": action_type,
            "target": target_val,
            "content": payload,
            "payload": payload,  # backward compatibility
            "content_hash": content_hash,
            "source_info": source_info or "autonomous_workflow",
            "expected_result": expected_result or f"Execute {action_type} on {target_val}",
            "risks": risks or (
                "Irreversible or sensitive operation."
                if level >= LEVEL_SENSITIVE
                else "External action visible outside your local machine."
            ),
            "permission_status": permission_status or "check_required",
            "status": "awaiting_approval",
            "decision_notes": None,
            "created_at": now,
            "decided_at": None,
        }
        if self.db is not None:
            self.db.save_approval(record)
            self.db.add_notification(
                category="approval",
                title=f"Approval needed (L{record['level']}): {action_type}",
                message=f"Action {action_id} targeting '{target_val}' is awaiting your approval.",
                severity="warning" if level >= LEVEL_SENSITIVE else "info",
            )
        else:
            self._pending[action_id] = record
        return record

    def get_pending(self, action_id: str) -> Optional[dict[str, Any]]:
        if self.db is not None:
            rec = self.db.get_approval(action_id)
            if rec:
                rec["payload"] = rec["content"]
            return rec
        return self._pending.get(action_id)

    def list_all(self, status: Optional[str] = None, limit: int = 50) -> list[dict[str, Any]]:
        if self.db is not None:
            return self.db.list_approvals(status=status, limit=limit)
        items = list(self._pending.values())
        if status:
            items = [i for i in items if i["status"].lower() == status.lower()]
        return items[:limit]

    def approve(self, action_id: str, notes: Optional[str] = None) -> Optional[dict[str, Any]]:
        record = self.get_pending(action_id)
        if not record:
            return None
        record["status"] = "approved"
        record["decision_notes"] = notes
        record["decided_at"] = datetime.now(timezone.utc).isoformat()
        if self.db is not None:
            self.db.save_approval(record)
        return record

    def reject(self, action_id: str, notes: Optional[str] = None) -> Optional[dict[str, Any]]:
        record = self.get_pending(action_id)
        if not record:
            return None
        record["status"] = "rejected"
        record["decision_notes"] = notes
        record["decided_at"] = datetime.now(timezone.utc).isoformat()
        if self.db is not None:
            self.db.save_approval(record)
        return record

    def edit_content(self, action_id: str, new_payload: dict[str, Any], notes: Optional[str] = None) -> Optional[dict[str, Any]]:
        """Edit proposed content and invalidate prior approval (re-approval required)."""
        record = self.get_pending(action_id)
        if not record:
            return None
        record["content"] = new_payload
        record["payload"] = new_payload
        record["content_hash"] = compute_content_hash(
            record["action_type"], record["target"], new_payload
        )
        record["status"] = "awaiting_approval"
        record["decision_notes"] = notes or "Content edited; re-approval required."
        record["decided_at"] = None
        if self.db is not None:
            self.db.save_approval(record)
        return record

    def verify_approval(
        self,
        action_id: str,
        action_type: str,
        target: str,
        content: Any,
    ) -> tuple[bool, str]:
        """Verify that action_id is approved AND its SHA-256 hash matches exact content."""
        record = self.get_pending(action_id)
        if not record:
            return False, f"Approval '{action_id}' not found."
        if record["status"] != "approved":
            return False, f"Approval '{action_id}' has status '{record['status']}', expected 'approved'."
        expected_hash = compute_content_hash(action_type, target, content)
        if record["content_hash"] != expected_hash:
            # Invalidate tampered/changed approval automatically.
            record["status"] = "awaiting_approval"
            record["decision_notes"] = "Content changed after approval; re-approval required."
            record["decided_at"] = None
            if self.db is not None:
                self.db.save_approval(record)
            return False, "Approval invalidated because content changed after approval. Re-approve required."
        return True, "Approval verified."

    def mark_status(self, action_id: str, status: str, notes: Optional[str] = None) -> Optional[dict[str, Any]]:
        record = self.get_pending(action_id)
        if not record:
            return None
        record["status"] = status
        if notes is not None:
            record["decision_notes"] = notes
        if self.db is not None:
            self.db.save_approval(record)
        return record
