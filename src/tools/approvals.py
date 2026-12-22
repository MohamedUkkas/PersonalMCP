"""Human approval management MCP tools (Level 1-4).

Every approval is content-bound via SHA-256 hash. Editing approved content
automatically invalidates the approval and requires re-approval.

There is deliberately no tool to approve an action. The user approves with a
PIN on the local page served by ``runner.py``.

Tools:
  - list_pending_approvals
  - get_approval
  - reject_action
  - edit_approval_content
  - execute_approved_action
  - request_post_publish_approval
  - publish_draft
  - request_edit_post_approval
  - edit_post
  - schedule_post
  - list_scheduled_posts
  - cancel_scheduled_post
  - comment_on_post / like_post
  - approval_policy
"""

from __future__ import annotations

from typing import Any

from automation.approvals import ApprovalManager
from config import settings
from integrations.posts_api import PostsAPI
from services.email_outreach_service import ACTION as SEND_EMAIL, EmailOutreachService
from services.publishing_service import POST_ACTIONS, PublishingService


def register(mcp, db=None, approvals=None, posts_api=None) -> None:
    """Register all approval management tools with the FastMCP server."""
    mgr = approvals or ApprovalManager(db=db)
    posts = posts_api or PostsAPI()
    pub = PublishingService(posts_api=posts, db=db, approvals=mgr)
    emails = EmailOutreachService(db, approvals=mgr)

    @mcp.tool(
        name="list_pending_approvals",
        description="List all pending (awaiting approval) Level 3-4 external and "
        "sensitive actions requiring a human decision. Returns action id, type, "
        "target, proposed content, source info, risks, and permission status. Only "
        "the user can approve, with their PIN on the local approval page.",
    )
    def list_pending_approvals(
        status: str = "awaiting_approval",
        limit: int = 50,
    ) -> dict[str, Any]:
        items = mgr.list_all(status=status, limit=limit)
        return {
            "success": True,
            "status": "completed",
            "count": len(items),
            "approvals": items,
            "approval_url": settings.approval_url,
        }

    @mcp.tool(
        name="get_approval",
        description="Get the full detail of a single approval request by action id, "
        "including the exact proposed content bound to that approval.",
    )
    def get_approval(action_id: str) -> dict[str, Any]:
        record = mgr.get_pending(action_id)
        if not record:
            return {"success": False, "status": "failed", "message": f"Approval '{action_id}' not found."}
        return {"success": True, "status": "completed", "approval": record}

    @mcp.tool(
        name="reject_action",
        description="Reject an external/sensitive action that has not run yet. Pass a "
        "reason to store as decision notes. Needs no PIN: it only stops things.",
    )
    def reject_action(action_id: str, notes: str | None = None) -> dict[str, Any]:
        record = mgr.reject(action_id, notes=notes)
        if not record:
            return {
                "success": False,
                "status": "failed",
                "message": f"Approval '{action_id}' not found or already decided.",
            }
        return {
            "success": True,
            "status": "rejected",
            "approval": record,
            "message": f"Action '{action_id}' rejected.",
        }

    @mcp.tool(
        name="edit_approval_content",
        description="Edit the proposed content of a pending approval. This "
        "automatically invalidates the prior approval (hash mismatch) and resets "
        "status to awaiting_approval so the user must approve the modified payload.",
    )
    def edit_approval_content(
        action_id: str,
        content: dict[str, Any],
        notes: str | None = None,
    ) -> dict[str, Any]:
        existing = mgr.get_pending(action_id)
        if existing and existing["action_type"] == SEND_EMAIL and db is not None:
            if db.list_email_sends(action_id):
                return {
                    "success": False,
                    "status": "failed",
                    "message": "The first email already went out. Cancel it and make a new request.",
                }
            if content.get("to", existing["target"]).strip().lower() != existing["target"]:
                return {
                    "success": False,
                    "status": "failed",
                    "message": "The recipient cannot be changed here. Make a new request.",
                }
            try:
                content = emails.clean_payload({**existing["content"], **content})
            except ValueError as exc:
                return {"success": False, "status": "failed", "message": str(exc)}
        if existing and existing["action_type"] in POST_ACTIONS:
            try:
                # Start from the stored payload so leaving a field out keeps it.
                content = pub.clean_payload(existing["action_type"], {**existing["content"], **content})
            except ValueError as exc:
                return {"success": False, "status": "failed", "message": str(exc)}
            if content.get("post_urn") != existing["content"].get("post_urn"):
                return {
                    "success": False,
                    "status": "failed",
                    "message": "The post to edit cannot be changed here. Make a new request.",
                }
            if existing["action_type"] == "edit_post":
                content.pop("visibility", None)
        record = mgr.edit_content(action_id, new_payload=content, notes=notes)
        if not record:
            return {
                "success": False,
                "status": "failed",
                "message": f"Approval '{action_id}' not found, or it already ran.",
            }
        return {
            "success": True,
            "status": "awaiting_approval",
            "approval": record,
            "message": (
                "Content edited. Prior approval invalidated; the user must approve the "
                "modified payload on the approval page before execution."
            ),
        }

    @mcp.tool(
        name="execute_approved_action",
        description="Execute a human-approved external action after content-bound "
        "approval verification. Supports posts, comments, likes and emails. Approved "
        "actions normally run by themselves, so this is rarely needed. Other "
        "external actions (LinkedIn messages, invitations, profile updates, applications) "
        "are not available via the public LinkedIn API and produce copy-ready "
        "drafts / manual_action_required instead of automated sending.",
    )
    def execute_approved_action(action_id: str) -> dict[str, Any]:
        record = mgr.get_pending(action_id)
        if not record:
            return {"success": False, "status": "failed", "message": f"Approval '{action_id}' not found."}
        action_type = record["action_type"]
        if action_type in POST_ACTIONS:
            return pub.execute(action_id)
        if action_type == SEND_EMAIL:
            return emails.send_due(action_id)
        # External actions not automatable via public API: surface the policy.
        from permissions import PermissionRegistry

        policy = PermissionRegistry().check_action_policy(action_type)
        return {
            "success": False,
            "status": policy.get("status", "manual_action_required"),
            "message": (
                f"Action '{action_type}' is not automatable via the public LinkedIn API. "
                f"{policy.get('reason', '')}"
            ),
            "policy": policy,
        }

    @mcp.tool(
        name="request_post_publish_approval",
        description="Request Level 3 content-bound approval to publish a LinkedIn post. "
        "Pass the post content and optional draft_id. Tell the user to approve it "
        "at the returned approval_url. It is published as soon as they do.",
    )
    def request_post_publish_approval(
        content: str,
        draft_id: int | None = None,
        visibility: str = "PUBLIC",
        title: str = "LinkedIn Post",
    ) -> dict[str, Any]:
        return pub.request_publish_approval(
            content=content, draft_id=draft_id, visibility=visibility, title=title
        )

    @mcp.tool(
        name="publish_draft",
        description="Publish a LinkedIn content draft. If no approval_id is given, "
        "first requests approval (returns awaiting_approval). If approval_id is "
        "given, verifies the content-bound approval and publishes via LinkedIn "
        "UGC API (requires w_member_social scope). Never auto-publishes.",
    )
    def publish_draft(draft_id: int, approval_id: str | None = None) -> dict[str, Any]:
        return pub.publish_draft(draft_id=draft_id, approval_id=approval_id)

    @mcp.tool(
        name="request_edit_post_approval",
        description="Request Level 3 content-bound approval to edit an already "
        "published LinkedIn post. Pass the post URN and new content. Tell the user "
        "to approve it at the returned approval_url; the edit is made as soon as "
        "they do. new_content replaces the whole text.",
    )
    def request_edit_post_approval(
        post_urn: str,
        new_content: str,
        draft_id: int | None = None,
    ) -> dict[str, Any]:
        return pub.request_edit_post_approval(post_urn=post_urn, new_content=new_content, draft_id=draft_id)

    @mcp.tool(
        name="edit_post",
        description="Edit a LinkedIn post. If no approval_id is given, first requests "
        "approval (returns awaiting_approval). If approval_id is given, verifies the "
        "content-bound approval and revises the post through LinkedIn's official API "
        "(requires w_member_social). Never auto-edits.",
    )
    def edit_post(
        post_urn: str,
        new_content: str,
        approval_id: str | None = None,
        draft_id: int | None = None,
    ) -> dict[str, Any]:
        if not approval_id:
            return pub.request_edit_post_approval(post_urn=post_urn, new_content=new_content, draft_id=draft_id)
        record = mgr.get_pending(approval_id)
        if record and (
            record["content"].get("post_urn") != post_urn.strip()
            or record["content"].get("content") != new_content.strip()
        ):
            return {
                "success": False,
                "status": "failed",
                "message": f"Approval '{approval_id}' is for a different post or text.",
            }
        return pub.execute(approval_id)

    @mcp.tool(
        name="schedule_post",
        description="Schedule a LinkedIn post. Pass content or draft_id, and publish_at "
        "as an ISO date and time (without an offset it is the user's local time). "
        "The user approves the exact text and time once at the returned approval_url; "
        "then it goes out by itself if the runner or this server is running.",
    )
    def schedule_post(
        publish_at: str,
        content: str | None = None,
        draft_id: int | None = None,
        visibility: str = "PUBLIC",
    ) -> dict[str, Any]:
        return pub.request_schedule_approval(
            publish_at, content=content, draft_id=draft_id, visibility=visibility
        )

    @mcp.tool(
        name="list_scheduled_posts",
        description="List scheduled LinkedIn posts with their time and status. "
        "include_finished also shows published, missed, failed, and cancelled ones.",
    )
    def list_scheduled_posts(include_finished: bool = False) -> dict[str, Any]:
        posts = pub.list_scheduled_posts(include_finished=include_finished)
        return {
            "success": True,
            "status": "completed",
            "count": len(posts),
            "posts": posts,
            "approval_url": settings.approval_url,
        }

    @mcp.tool(
        name="cancel_scheduled_post",
        description="Cancel a scheduled LinkedIn post before it goes out.",
    )
    def cancel_scheduled_post(action_id: str) -> dict[str, Any]:
        return pub.cancel_scheduled_post(action_id)

    @mcp.tool(
        name="comment_on_post",
        description="Comment on a LinkedIn post as the user, through LinkedIn's official API. "
        "Pass the post's link or URN. The user approves it at approval_url and it is added at once.",
    )
    def comment_on_post(post: str, comment: str) -> dict[str, Any]:
        return pub.request_interaction(post, comment)

    @mcp.tool(
        name="like_post",
        description="Like a LinkedIn post as the user, through LinkedIn's official API. "
        "Pass the post's link or URN. The user approves it at approval_url.",
    )
    def like_post(post: str) -> dict[str, Any]:
        return pub.request_interaction(post)

    # Expose approval levels and policy constants for clients.
    @mcp.tool(
        name="approval_policy",
        description="Return the human-approval policy matrix: action types, approval "
        "levels (1-4), and whether each requires human approval or is blocked by "
        "LinkedIn restrictions (manual_action_required / permission_required).",
    )
    def approval_policy() -> dict[str, Any]:
        from permissions import PermissionRegistry

        reg = PermissionRegistry()
        matrix = []
        for action_type in [
            "publish_post",
            "schedule_post",
            "edit_post",
            "comment_post",
            "like_post",
            "send_email",
            "send_message",
            "send_invitation",
            "update_linkedin_profile",
            "submit_application",
            "send_lead_outreach",
            "delete_data",
            "credential_change",
            "security_change",
            "discover_jobs",
            "research_company",
            "save_draft",
            "update_crm",
        ]:
            matrix.append(reg.check_action_policy(action_type))
        return {
            "success": True,
            "status": "completed",
            "levels": {
                "1": "autonomous_read",
                "2": "internal_operations",
                "3": "external_actions_require_approval",
                "4": "sensitive_operations_require_confirmation",
            },
            "approval_url": settings.approval_url,
            "policies": matrix,
        }
