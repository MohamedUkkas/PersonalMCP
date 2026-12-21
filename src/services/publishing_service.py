"""Publishing service with Level 3 content-bound approval verification."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from automation.approvals import ApprovalManager, compute_content_hash
from database import Database
from integrations.linkedin_client import LinkedInAPIError
from integrations.posts_api import PostsAPI
from permissions import LEVEL_EXTERNAL, PermissionRegistry


class PublishingService:
    """Service layer for content drafts, gated publishing, and verification."""

    def __init__(
        self,
        posts_api: Optional[PostsAPI] = None,
        db: Optional[Database] = None,
        approvals: Optional[ApprovalManager] = None,
    ) -> None:
        self.posts_api = posts_api or PostsAPI()
        self.db = db or Database()
        self.approvals = approvals or ApprovalManager(db=self.db)
        self.permissions = PermissionRegistry()

    def create_draft(self, title: str, content_type: str, content: str) -> int:
        return self.db.save_content_draft(
            {"title": title, "content_type": content_type, "content": content}
        )

    def request_publish_approval(
        self,
        content: str,
        *,
        draft_id: Optional[int] = None,
        visibility: str = "PUBLIC",
        title: str = "LinkedIn Post",
    ) -> dict[str, Any]:
        """Create a Level 3 content-bound approval request before publishing."""
        if not content or not content.strip():
            return {"success": False, "status": "failed", "message": "Post content cannot be empty."}
        policy = self.permissions.check_action_policy("publish_post")
        action_id = f"post-{uuid.uuid4().hex[:10]}"
        payload = {
            "draft_id": draft_id,
            "title": title,
            "content": content.strip(),
            "visibility": visibility,
        }
        approval = self.approvals.require_approval(
            action_id=action_id,
            action_type="publish_post",
            payload=payload,
            level=LEVEL_EXTERNAL,
            target="linkedin_feed",
            source_info=f"draft:{draft_id}" if draft_id else "direct_post",
            expected_result=f"Publish a {visibility} post to your LinkedIn feed.",
            risks="Publicly visible on LinkedIn immediately after execution.",
            permission_status=policy["status"],
        )
        return {
            "success": True,
            "status": "awaiting_approval",
            "approval": approval,
        }

    def publish_approved(self, action_id: str) -> dict[str, Any]:
        """Verify SHA-256 content binding and publish a Level 3 approved post."""
        record = self.approvals.get_pending(action_id)
        if not record:
            return {"success": False, "status": "failed", "message": f"Approval '{action_id}' not found."}
        if record["action_type"] != "publish_post":
            return {"success": False, "status": "failed", "message": "Approval is not a publish_post action."}

        payload = record["content"]
        ok, reason = self.approvals.verify_approval(
            action_id, "publish_post", record["target"], payload
        )
        if not ok:
            return {"success": False, "status": "awaiting_approval", "message": reason}

        text = payload.get("content", "").strip()
        visibility = payload.get("visibility", "PUBLIC")
        draft_id = payload.get("draft_id")
        content_hash = compute_content_hash("publish_post", record["target"], payload)

        try:
            author_urn = self.posts_api.get_member_urn()
            if not author_urn:
                self.approvals.mark_status(action_id, "permission_required", "Could not resolve member URN.")
                return {
                    "success": False,
                    "status": "permission_required",
                    "message": "Could not resolve authenticated LinkedIn member URN from /v2/userinfo.",
                }
            res = self.posts_api.create_ugc_post(author_urn=author_urn, text=text, visibility=visibility)
            post_urn = res.get("id")
            verified = bool(post_urn)
            now = datetime.now(timezone.utc).isoformat()
            pub_id = self.db.save_published_post(
                {
                    "draft_id": draft_id,
                    "linkedin_post_urn": post_urn,
                    "content": text,
                    "content_hash": content_hash,
                    "status": "completed" if verified else "executing",
                    "approval_id": action_id,
                    "verified": verified,
                    "verification_details": f"LinkedIn returned post URN: {post_urn}" if verified else "No URN returned.",
                    "published_at": now,
                }
            )
            if draft_id:
                self.db.mark_content_published(int(draft_id))
            self.approvals.mark_status(action_id, "completed", f"Published post {post_urn}.")
            return {
                "success": True,
                "status": "completed",
                "published_post_id": pub_id,
                "linkedin_post_urn": post_urn,
                "verified": verified,
                "data": res,
            }
        except LinkedInAPIError as exc:
            err_status = "permission_required" if "403" in str(exc) or "401" in str(exc) else "failed"
            self.approvals.mark_status(action_id, err_status, str(exc))
            self.db.add_notification(
                category="publishing",
                title="LinkedIn post publish failed",
                message=str(exc),
                severity="error",
            )
            return {
                "success": False,
                "status": err_status,
                "message": (
                    f"Publish failed: {exc}. Verify 'Share on LinkedIn' (w_member_social) is enabled on your LinkedIn app."
                    if err_status == "permission_required"
                    else f"Publish failed: {exc}"
                ),
            }

    def publish_draft(self, draft_id: int, approval_id: Optional[str] = None) -> dict[str, Any]:
        """Require explicit approval before publishing a draft (never auto-publishes)."""
        drafts = self.db.list_content_drafts()
        draft = next((d for d in drafts if d["id"] == draft_id), None)
        if not draft:
            return {"success": False, "status": "failed", "message": f"Draft {draft_id} not found."}
        if not approval_id:
            return self.request_publish_approval(
                content=draft["content"],
                draft_id=draft_id,
                title=draft.get("title") or f"Draft #{draft_id}",
            )
        return self.publish_approved(approval_id)

    # ------------------------------------------------------------------
    # Edit a published post (Level 3, content-bound approval)
    # ------------------------------------------------------------------
    def request_edit_post_approval(
        self,
        post_urn: str,
        new_content: str,
        *,
        draft_id: Optional[int] = None,
        visibility: str = "PUBLIC",
    ) -> dict[str, Any]:
        """Create a Level 3 content-bound approval request before editing a
        published LinkedIn post."""
        if not post_urn:
            return {"success": False, "status": "failed", "message": "Post URN is required."}
        if not new_content or not new_content.strip():
            return {"success": False, "status": "failed", "message": "New post content cannot be empty."}
        policy = self.permissions.check_action_policy("publish_post")
        action_id = f"post-edit-{uuid.uuid4().hex[:10]}"
        payload = {
            "post_urn": post_urn,
            "draft_id": draft_id,
            "title": "Edit LinkedIn Post",
            "content": new_content.strip(),
            "visibility": visibility,
        }
        approval = self.approvals.require_approval(
            action_id=action_id,
            action_type="publish_post",
            payload=payload,
            level=LEVEL_EXTERNAL,
            target=post_urn,
            source_info=f"draft:{draft_id}" if draft_id else "direct_edit",
            expected_result=f"Edit LinkedIn post {post_urn} with new content.",
            risks="Edit is publicly visible on LinkedIn immediately after execution.",
            permission_status=policy["status"],
        )
        return {
            "success": True,
            "status": "awaiting_approval",
            "approval": approval,
        }

    def edit_post_approved(self, action_id: str) -> dict[str, Any]:
        """Verify SHA-256 content binding and edit a Level 3 approved post."""
        record = self.approvals.get_pending(action_id)
        if not record:
            return {"success": False, "status": "failed", "message": f"Approval '{action_id}' not found."}
        if record["action_type"] != "publish_post":
            return {"success": False, "status": "failed", "message": "Approval is not a publish_post action."}

        payload = record["content"]
        ok, reason = self.approvals.verify_approval(
            action_id, "publish_post", record["target"], payload
        )
        if not ok:
            return {"success": False, "status": "awaiting_approval", "message": reason}

        post_urn = payload["post_urn"]
        text = payload.get("content", "").strip()
        visibility = payload.get("visibility", "PUBLIC")
        content_hash = compute_content_hash("publish_post", record["target"], payload)

        try:
            res = self.posts_api.client.put(f"/ugcPosts/{post_urn}", {
                "content": text,
                "visibility": {"com.linkedin.ugc.MemberNetworkVisibility": visibility},
            })
            verified = bool(res)
            now = datetime.now(timezone.utc).isoformat()
            edit_id = self.db.save_post_edit(
                {
                    "linkedin_post_urn": post_urn,
                    "content": text,
                    "content_hash": content_hash,
                    "status": "completed" if verified else "executing",
                    "approval_id": action_id,
                    "verified": verified,
                    "verification_details": f"LinkedIn edit response for {post_urn}" if verified else "No response.",
                    "edited_at": now,
                }
            )
            if payload.get("draft_id"):
                self.db.mark_content_published(int(payload["draft_id"]))
            self.approvals.mark_status(action_id, "completed", f"Edited post {post_urn}.")
            return {
                "success": True,
                "status": "completed",
                "edit_id": edit_id,
                "linkedin_post_urn": post_urn,
                "verified": verified,
                "data": res,
            }
        except LinkedInAPIError as exc:
            err_status = "permission_required" if "403" in str(exc) or "401" in str(exc) else "failed"
            self.approvals.mark_status(action_id, err_status, str(exc))
            self.db.add_notification(
                category="publishing",
                title="LinkedIn post edit failed",
                message=str(exc),
                severity="error",
            )
            return {
                "success": False,
                "status": err_status,
                "message": (
                    f"Edit failed: {exc}. Verify 'Share on LinkedIn' (w_member_social) is enabled."
                    if err_status == "permission_required"
                    else f"Edit failed: {exc}"
                ),
            }
