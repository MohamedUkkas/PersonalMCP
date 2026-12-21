"""Human approval management MCP tools (Level 1-4).

Every approval is content-bound via SHA-256 hash. Editing approved content
automatically invalidates the approval and requires re-approval.

Tools:
  - list_pending_approvals
  - get_approval
  - approve_action
  - reject_action
  - edit_approval_content
  - execute_approved_action
  - request_post_publish_approval
  - publish_draft
  - request_edit_post_approval
  - edit_post
"""

from __future__ import annotations

from typing import Any, Optional

from automation.approvals import ApprovalManager, LEVEL_EXTERNAL, LEVEL_SENSITIVE
from database import Database
from integrations.posts_api import PostsAPI
from permissions import LEVEL_EXTERNAL, PermissionRegistry
from services.publishing_service import PublishingService


def register(mcp, db=None, approvals=None, posts_api=None) -> None:
    """Register all approval management tools with the FastMCP server."""
    mgr = approvals or ApprovalManager(db=db)
    dbh = db
    posts = posts_api or PostsAPI()
    pub = PublishingService(posts_api=posts, db=dbh, approvals=mgr)

    @mcp.tool(
        name="list_pending_approvals",
        description="List all pending (awaiting approval) Level 3-4 external and "
        "sensitive actions requiring human decision. Returns action id, type, "
        "target, proposed content, source info, risks, and permission status.",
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
        }

    @mcp.tool(
        name="get_approval",
        description="Get the full detail of a single approval request by action id, "
        "including the exact proposed content bound to that approval.",
    )
    def get_approval(action_id: str) -> dict[str, Any]:
        record = mgr.get_pending(action_id)
        if not record:
            return {
                "success": False,
                "status": "failed",
                "message": f"Approval '{action_id}' not found.",
            }
        return {
            "success": True,
            "status": "completed",
            "approval": record,
        }

    @mcp.tool(
        name="approve_action",
        description="Approve a pending external/sensitive action. The action_id and "
        "exact proposed content must match the stored approval (content-bound). "
        "Returns the approved record ready for execution.",
    )
    def approve_action(
        action_id: str,
        notes: str | None = None,
    ) -> dict[str, Any]:
        record = mgr.approve(action_id, notes=notes)
        if not record:
            return {
                "success": False,
                "status": "failed",
                "message": f"Approval '{action_id}' not found or already decided.",
            }
        return {
            "success": True,
            "status": "approved",
            "approval": record,
            "message": f"Action '{action_id}' approved. Execute via execute_approved_action.",
        }

    @mcp.tool(
        name="reject_action",
        description="Reject a pending external/sensitive action. Requires a reason "
        "stored as decision notes.",
    )
    def reject_action(
        action_id: str,
        notes: str | None = None,
    ) -> dict[str, Any]:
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
        "status to awaiting_approval so the user must re-approve the modified "
        "payload.",
    )
    def edit_approval_content(
        action_id: str,
        content: dict[str, Any],
        notes: str | None = None,
    ) -> dict[str, Any]:
        record = mgr.edit_content(action_id, new_payload=content, notes=notes)
        if not record:
            return {
                "success": False,
                "status": "failed",
                "message": f"Approval '{action_id}' not found.",
            }
        return {
            "success": True,
            "status": "awaiting_approval",
            "approval": record,
            "message": (
                "Content edited. Prior approval invalidated; re-approve the "
                "modified payload before execution."
            ),
        }

    @mcp.tool(
        name="execute_approved_action",
        description="Execute a human-approved external action after content-bound "
        "approval verification. Currently supports publish_post (Level 3). Other "
        "external actions (messaging, invitations, profile updates, applications) "
        "are not available via the public LinkedIn API and produce copy-ready "
        "drafts / manual_action_required instead of automated sending.",
    )
    def execute_approved_action(
        action_id: str,
    ) -> dict[str, Any]:
        record = mgr.get_pending(action_id)
        if not record:
            return {
                "success": False,
                "status": "failed",
                "message": f"Approval '{action_id}' not found.",
            }
        action_type = record["action_type"]
        if action_type == "publish_post":
            return pub.publish_approved(action_id)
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
        "Pass the post content and optional draft_id. Returns an action_id to use "
        "with approve_action then execute_approved_action (or publish_draft).",
    )
    def request_post_publish_approval(
        content: str,
        draft_id: int | None = None,
        visibility: str = "PUBLIC",
        title: str = "LinkedIn Post",
    ) -> dict[str, Any]:
        return pub.request_publish_approval(
            content=content,
            draft_id=draft_id,
            visibility=visibility,
            title=title,
        )

    @mcp.tool(
        name="publish_draft",
        description="Publish a LinkedIn content draft. If no approval_id is given, "
        "first requests approval (returns awaiting_approval). If approval_id is "
        "given, verifies the content-bound approval and publishes via LinkedIn "
        "UGC API (requires w_member_social scope). Never auto-publishes.",
    )
    def publish_draft(
        draft_id: int,
        approval_id: str | None = None,
    ) -> dict[str, Any]:
        return pub.publish_draft(draft_id=draft_id, approval_id=approval_id)

    @mcp.tool(
        name="request_edit_post_approval",
        description="Request Level 3 content-bound approval to edit an already "
        "published LinkedIn post. Pass the post URN and new content. Returns an "
        "action_id to use with approve_action then edit_post.",
    )
    def request_edit_post_approval(
        post_urn: str,
        new_content: str,
        draft_id: int | None = None,
        visibility: str = "PUBLIC",
    ) -> dict[str, Any]:
        return pub.request_edit_post_approval(
            post_urn=post_urn,
            new_content=new_content,
            draft_id=draft_id,
            visibility=visibility,
        )

    @mcp.tool(
        name="edit_post",
        description="Edit a LinkedIn post after content-bound approval. If no "
        "approval_id is given, first requests approval (returns awaiting_approval). "
        "If approval_id is given, verifies the content-bound approval and updates "
        "the post via LinkedIn UGC API (requires w_member_social). Never "
        "auto-edits.",
    )
    def edit_post(
        post_urn: str,
        new_content: str,
        approval_id: str | None = None,
        draft_id: int | None = None,
        visibility: str = "PUBLIC",
    ) -> dict[str, Any]:
        if not approval_id:
            return pub.request_edit_post_approval(
                post_urn=post_urn,
                new_content=new_content,
                draft_id=draft_id,
                visibility=visibility,
            )
        return pub.edit_post_approved(action_id=approval_id)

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
            "policies": matrix,
        }
