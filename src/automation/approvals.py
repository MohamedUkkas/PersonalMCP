"""Content-bound Level 1-4 human approval engine backed by SQLite.

Every approval binds a SHA-256 hash of (action_type, target, content).
If proposed content is edited after approval, the approval is automatically
invalidated and reset to ``awaiting_approval`` so the user must re-approve
the exact modified payload before execution.

Approving needs the user's PIN and stores a signature (see ``approval_auth``).
A status of ``approved`` without a valid signature is not accepted. Status
changes are atomic, so an approval can be executed only once.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Optional

from automation.approval_auth import ApprovalAuthError, ApprovalAuthority
from permissions import LEVEL_EXTERNAL, LEVEL_SENSITIVE

AWAITING = "awaiting_approval"
APPROVED = "approved"
EXECUTING = "executing"
# "unknown" means LinkedIn may or may not have received the action. It is final
# on purpose: repeating it could publish the same post twice.
EDITABLE_STATUSES = {AWAITING, APPROVED, "failed", "permission_required", "missed"}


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

    def __init__(self, db=None, authority: Optional[ApprovalAuthority] = None) -> None:
        self.db = db
        self.authority = authority or ApprovalAuthority()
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
            "signature": None,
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

    def _transition(
        self,
        action_id: str,
        from_statuses: set[str],
        to_status: str,
        updates: Optional[dict[str, Any]] = None,
        expected_hash: Optional[str] = None,
    ) -> bool:
        if self.db is not None:
            return self.db.transition_approval(
                action_id, from_statuses, to_status, updates, expected_hash
            )
        record = self._pending.get(action_id)
        if (
            not record
            or record["status"] not in from_statuses
            or (expected_hash is not None and record["content_hash"] != expected_hash)
        ):
            return False
        record.update({k: v for k, v in (updates or {}).items() if k != "content_json"})
        record["status"] = to_status
        return True

    def approve(
        self,
        action_id: str,
        pin: str,
        notes: Optional[str] = None,
        expected_hash: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        """Approve a waiting action with the user's PIN.

        ``expected_hash`` is the hash of the content the user was shown. If the
        content changed in the meantime the approval fails.
        """
        record = self.get_pending(action_id)
        if not record:
            return None
        if record["status"] == APPROVED:
            # Already approved (the button was pressed twice). Nothing to redo.
            unchanged = compute_content_hash(
                record["action_type"], record["target"], record["content"]
            ) == record["content_hash"] and self.authority.verify(
                record.get("signature"), action_id, record["content_hash"], record.get("decided_at")
            )
            if unchanged:
                return record
        if record["status"] != AWAITING:
            raise ApprovalAuthError(
                f"This action is '{record['status']}' and is no longer waiting for approval."
            )
        content_hash = compute_content_hash(
            record["action_type"], record["target"], record["content"]
        )
        if expected_hash is not None and expected_hash != content_hash:
            raise ApprovalAuthError("The content changed after you opened the page. Review it again.")
        decided_at = datetime.now(timezone.utc).isoformat()
        signature = self.authority.sign(pin, action_id, content_hash, decided_at)
        ok = self._transition(
            action_id,
            {AWAITING},
            APPROVED,
            {"decision_notes": notes, "decided_at": decided_at, "signature": signature},
            expected_hash=content_hash,
        )
        if not ok:
            raise ApprovalAuthError("The action changed while you approved it. Review it again.")
        return self.get_pending(action_id)

    def reject(self, action_id: str, notes: Optional[str] = None) -> Optional[dict[str, Any]]:
        """Reject an action that has not started. Needs no PIN: it only stops things."""
        ok = self._transition(
            action_id,
            {AWAITING, APPROVED},
            "rejected",
            {
                "decision_notes": notes,
                "decided_at": datetime.now(timezone.utc).isoformat(),
                "signature": None,
            },
        )
        return self.get_pending(action_id) if ok else None

    def edit_content(self, action_id: str, new_payload: dict[str, Any], notes: Optional[str] = None) -> Optional[dict[str, Any]]:
        """Edit proposed content and invalidate prior approval (re-approval required)."""
        record = self.get_pending(action_id)
        if not record:
            return None
        ok = self._transition(
            action_id,
            EDITABLE_STATUSES,
            AWAITING,
            {
                "content": new_payload,
                "payload": new_payload,
                "content_json": json.dumps(new_payload, sort_keys=True),
                "content_hash": compute_content_hash(
                    record["action_type"], record["target"], new_payload
                ),
                "decision_notes": notes or "Content edited; re-approval required.",
                "decided_at": None,
                "signature": None,
            },
        )
        return self.get_pending(action_id) if ok else None

    def verify_approval(
        self,
        action_id: str,
        action_type: str,
        target: str,
        content: Any,
    ) -> tuple[bool, str]:
        """Verify that action_id is approved, unchanged, and signed by the user."""
        record = self.get_pending(action_id)
        if not record:
            return False, f"Approval '{action_id}' not found."
        if record["status"] != APPROVED:
            return False, f"Approval '{action_id}' has status '{record['status']}', expected 'approved'."
        expected_hash = compute_content_hash(action_type, target, content)
        if record["content_hash"] != expected_hash:
            self._reset(action_id, "Content changed after approval; re-approval required.")
            return False, "Approval invalidated because content changed after approval. Re-approve required."
        if not self.authority.verify(
            record.get("signature"), action_id, expected_hash, record.get("decided_at")
        ):
            self._reset(action_id, "Approval was not signed with your PIN; re-approval required.")
            return False, "This approval was not made with your PIN. Approve it on the approval page."
        return True, "Approval verified."

    def _reset(self, action_id: str, notes: str) -> None:
        self._transition(
            action_id,
            {APPROVED},
            AWAITING,
            {"decision_notes": notes, "decided_at": None, "signature": None},
        )

    def claim_for_execution(self, action_id: str) -> tuple[bool, str]:
        """Verify an approval and mark it as executing. Succeeds only once."""
        record = self.get_pending(action_id)
        if not record:
            return False, f"Approval '{action_id}' not found."
        ok, reason = self.verify_approval(
            action_id, record["action_type"], record["target"], record["content"]
        )
        if not ok:
            return False, reason
        if not self._transition(
            action_id, {APPROVED}, EXECUTING, expected_hash=record["content_hash"]
        ):
            return False, "This action is already being executed or was changed."
        return True, "Approval verified."

    def close_if(self, action_id: str, from_status: str, to_status: str, notes: str) -> bool:
        """Change the status only if the action is still in ``from_status``."""
        return self._transition(action_id, {from_status}, to_status, {"decision_notes": notes})

    def mark_status(self, action_id: str, status: str, notes: Optional[str] = None) -> Optional[dict[str, Any]]:
        record = self.get_pending(action_id)
        if not record:
            return None
        updates = {"decision_notes": notes} if notes is not None else None
        self._transition(action_id, {record["status"]}, status, updates)
        return self.get_pending(action_id)
