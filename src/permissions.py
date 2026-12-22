"""Permission, capability, and compliance registry for the LinkedIn AI OS.

Maps MCP tools and high-level capabilities to required OAuth scopes,
approval levels (1-4), and real-world API availability status so the OS
never pretends a restricted LinkedIn operation can execute autonomously.
"""

from __future__ import annotations

from typing import Any, Optional

from auth.token_manager import TokenManager
from config import settings


class PermissionsError(RuntimeError):
    """Raised when a caller lacks a required permission / LinkedIn scope."""


LEVEL_READ = 1       # Autonomous read, discovery, analysis, reporting
LEVEL_INTERNAL = 2   # Autonomous safe internal writes (DB, drafts, CRM)
LEVEL_EXTERNAL = 3   # External actions (publish post, send message, apply)
LEVEL_SENSITIVE = 4  # Credentials, destructive deletes, irreversible ops

TOOL_SCOPES: dict[str, Optional[str]] = {
    # Profile tools (OpenID Connect)
    "get_my_profile": "openid profile email",
    "get_profile_information": "openid profile email",
    "snapshot_my_profile": "openid profile email",
    "update_profile_information": "w_member_social",
    "analyze_linkedin_profile": None,
    "generate_professional_headline": None,
    "generate_professional_about_section": None,
    "suggest_profile_improvements": None,
    "generate_profile_keywords": None,
    # Jobs & discovery
    "search_jobs": None,
    "discover_live_jobs": None,
    "discover_company_career_board": None,
    "list_discovered_jobs": None,
    "discover_public_web_leads": None,
    "analyze_job_description": None,
    "match_resume_with_job": None,
    "calculate_job_match_score": None,
    # Applications (local DB)
    "save_job": None,
    "track_job_application": None,
    "update_application_status": None,
    "get_saved_jobs": None,
    "generate_cover_letter": None,
    "generate_job_specific_resume": None,
    "prepare_application_checklist": None,
    "generate_application_followup": None,
    # Networking CRM
    "search_professionals": None,
    "generate_connection_request": None,
    "generate_personalized_networking_message": None,
    "prepare_followup_message": None,
    "organize_connection_notes": None,
    "add_network_contact": None,
    "batch_add_network_contacts": None,
    "list_network_contacts": None,
    "update_network_contact_stage": None,
    "draft_relationship_plan": None,
    "log_and_draft_reply": None,
    "get_daily_networking_queue": None,
    # Content & publishing
    "generate_linkedin_post": None,
    "request_post_publish_approval": "w_member_social",
    "execute_approved_action": "w_member_social",
    "list_published_posts": None,
    "publish_post": "w_member_social",
    "schedule_post": "w_member_social",
    "edit_post": "w_member_social",
    "comment_post": "w_member_social",
    "like_post": "w_member_social",
    # Email outreach
    "send_outreach_email": None,
    "list_outreach_emails": None,
    "cancel_outreach_email": None,
    "list_email_replies": None,
    "outreach_results": None,
    "find_company_contact": None,
    "list_upload_files": None,
    # LinkedIn activity (from notification emails) and imports
    "list_linkedin_activity": None,
    "contact_activity": None,
    "import_linkedin_archive": None,
    "list_inbox": None,
    "get_conversation": None,
    "queue_outreach": None,
    "list_outreach_queue": None,
    # Browser (visible window, final buttons left to the user)
    "browser_open": None,
    "browser_read": None,
    "browser_click": None,
    "browser_fill": None,
    "browser_upload": None,
    "browser_screenshot": None,
    "browser_close": None,
    # Misc
    "server_info": None,
}

ACTION_APPROVAL_LEVELS: dict[str, int] = {
    "discover_jobs": LEVEL_READ,
    "research_company": LEVEL_READ,
    "discover_web": LEVEL_READ,
    "generate_report": LEVEL_READ,
    "profile_audit": LEVEL_READ,
    "save_draft": LEVEL_INTERNAL,
    "update_crm": LEVEL_INTERNAL,
    "schedule_internal_task": LEVEL_INTERNAL,
    "publish_post": LEVEL_EXTERNAL,
    "schedule_post": LEVEL_EXTERNAL,
    "edit_post": LEVEL_EXTERNAL,
    "comment_post": LEVEL_EXTERNAL,
    "like_post": LEVEL_EXTERNAL,
    "send_email": LEVEL_EXTERNAL,
    "send_message": LEVEL_EXTERNAL,
    "send_invitation": LEVEL_EXTERNAL,
    "update_linkedin_profile": LEVEL_EXTERNAL,
    "submit_application": LEVEL_EXTERNAL,
    "send_lead_outreach": LEVEL_EXTERNAL,
    "delete_data": LEVEL_SENSITIVE,
    "credential_change": LEVEL_SENSITIVE,
    "security_change": LEVEL_SENSITIVE,
}

# LinkedIn API actions that are blocked by LinkedIn for standard developer apps.
RESTRICTED_LINKEDIN_ACTIONS: dict[str, str] = {
    "send_message": "LinkedIn does not expose member inbox/DM APIs to standard developer apps. Generate copy-ready drafts (manual_action_required).",
    "send_invitation": "LinkedIn does not expose connection-invitation APIs to standard developer apps. Generate copy-ready notes (manual_action_required).",
    "update_linkedin_profile": "LinkedIn restricts profile write endpoints to approved partner apps (permission_required).",
    "submit_application": "External job portals require human submission (manual_action_required).",
    "send_lead_outreach": "External outreach requires human approval and an authorized sending channel (manual_action_required).",
}


class PermissionRegistry:
    """Holds tool -> scope mappings, approval levels, and live capability status."""

    def __init__(
        self,
        tool_scopes: Optional[dict[str, Optional[str]]] = None,
        token_manager: Optional[TokenManager] = None,
    ) -> None:
        self.tool_scopes: dict[str, Optional[str]] = tool_scopes or dict(TOOL_SCOPES)
        self.token_manager = token_manager or TokenManager()

    def required_scope(self, tool_name: str) -> Optional[str]:
        return self.tool_scopes.get(tool_name)

    def has_stored_token(self) -> bool:
        return self.token_manager.is_authenticated()

    def can_execute(self, tool_name: str) -> tuple[bool, Optional[str]]:
        required = self.required_scope(tool_name)
        if required is None:
            return True, None
        if not self.has_stored_token():
            return False, (
                f"LinkedIn access token not stored. Complete OAuth flow to "
                f"obtain scope '{required}' required by '{tool_name}'."
            )
        return True, None

    def require(self, tool_name: str) -> None:
        allowed, reason = self.can_execute(tool_name)
        if not allowed:
            raise PermissionsError(reason or f"Permission denied for '{tool_name}'.")

    def approval_level_for(self, action_type: str) -> int:
        return ACTION_APPROVAL_LEVELS.get(action_type, LEVEL_EXTERNAL)

    def check_action_policy(self, action_type: str) -> dict[str, Any]:
        """Return policy decision for an action type."""
        level = self.approval_level_for(action_type)
        restricted_reason = RESTRICTED_LINKEDIN_ACTIONS.get(action_type)
        if restricted_reason:
            status = "permission_required" if "partner apps" in restricted_reason else "manual_action_required"
            return {
                "action_type": action_type,
                "approval_level": level,
                "requires_approval": level >= LEVEL_EXTERNAL,
                "automatable_externally": False,
                "status": status,
                "reason": restricted_reason,
            }
        if action_type in {"publish_post", "schedule_post", "edit_post", "comment_post", "like_post"}:
            authed = self.has_stored_token()
            return {
                "action_type": action_type,
                "approval_level": LEVEL_EXTERNAL,
                "requires_approval": True,
                "automatable_externally": authed,
                "status": "awaiting_approval" if authed else "permission_required",
                "reason": (
                    "Requires explicit Level 3 approval and Share on LinkedIn (w_member_social) enabled on your app."
                    if authed
                    else "Complete LinkedIn OAuth first to obtain w_member_social."
                ),
            }
        if action_type == "send_email":
            connected = settings.EMAIL_ACCOUNT_PATH.exists()
            return {
                "action_type": action_type,
                "approval_level": LEVEL_EXTERNAL,
                "requires_approval": True,
                "automatable_externally": connected,
                "status": "awaiting_approval" if connected else "permission_required",
                "reason": (
                    "One approval covers the email and its follow-ups."
                    if connected
                    else "Connect a mailbox first: python runner.py connect-email"
                ),
            }
        return {
            "action_type": action_type,
            "approval_level": level,
            "requires_approval": level >= LEVEL_EXTERNAL,
            "automatable_externally": False,
            "status": "allowed" if level <= LEVEL_INTERNAL else "awaiting_approval",
            "reason": "Permitted under autonomous operating policy." if level <= LEVEL_INTERNAL else "Requires human approval.",
        }

    def get_capability_matrix(self, db=None) -> list[dict[str, Any]]:
        """Build live capability matrix distinguishing real, optional, and restricted APIs."""
        authed = self.has_stored_token()
        has_search = bool(settings.TAVILY_API_KEY or settings.BRAVE_SEARCH_API_KEY)
        matrix = [
            {
                "capability": "linkedin_openid_profile",
                "status": "authorized" if authed else "permission_required",
                "required_scope": "openid profile email",
                "notes": "Live via /v2/userinfo (name, email, picture, locale, URN).",
            },
            {
                "capability": "linkedin_share_publish",
                "status": "authorized_requires_approval" if authed else "permission_required",
                "required_scope": "w_member_social",
                "notes": "Level 3 approval required; requires 'Share on LinkedIn' product enabled.",
            },
            {
                "capability": "public_job_boards",
                "status": "authorized",
                "required_scope": None,
                "notes": "Live public APIs: Remotive, Arbeitnow, Greenhouse boards, Lever boards (no API key required).",
            },
            {
                "capability": "public_company_websites",
                "status": "authorized",
                "required_scope": None,
                "notes": "Robots.txt-respecting HTTP fetch of public company/career pages with source evidence.",
            },
            {
                "capability": "public_web_search_api",
                "status": "authorized" if has_search else "api_key_required",
                "required_scope": "TAVILY_API_KEY or BRAVE_SEARCH_API_KEY",
                "notes": "Used for autonomous discovery of recruiters, startups, and career pages when configured.",
            },
            {
                "capability": "local_ai_ollama",
                "status": "configured",
                "required_scope": None,
                "notes": f"Configured at {settings.OLLAMA_BASE_URL} (model: {settings.OLLAMA_MODEL}) with stub fallback.",
            },
            {
                "capability": "email_outreach_and_linkedin_activity",
                "status": "authorized_requires_approval" if settings.EMAIL_ACCOUNT_PATH.exists() else "setup_required",
                "required_scope": "python runner.py connect-email",
                "notes": "Sends approved emails with follow-ups and reads LinkedIn's notification emails.",
            },
            {
                "capability": "web_browser",
                "status": "authorized",
                "required_scope": "pip install playwright",
                "notes": "Visible browser window. LinkedIn is blocked; the user presses final buttons.",
            },
            {
                "capability": "linkedin_messaging_dm",
                "status": "manual_action_required",
                "required_scope": "partner_only",
                "notes": "LinkedIn blocks personal inbox/DM APIs. queue_outreach prepares messages on the runner page; the user presses Send.",
            },
            {
                "capability": "linkedin_invitations",
                "status": "manual_action_required",
                "required_scope": "partner_only",
                "notes": "LinkedIn blocks personal invitation APIs. queue_outreach prepares notes (<=300 chars) on the runner page; the user sends them.",
            },
            {
                "capability": "linkedin_job_search_api",
                "status": "permission_required",
                "required_scope": "partner_only",
                "notes": "LinkedIn /v2/jobSearch returns 404 on standard apps. Use public_job_boards instead.",
            },
            {
                "capability": "linkedin_member_analytics",
                "status": "permission_required",
                "required_scope": "partner_only",
                "notes": "Full follower/impression metrics require partner access; local DB analytics remain live.",
            },
        ]
        if db is not None:
            for item in matrix:
                db.upsert_integration_permission(
                    item["capability"],
                    item["status"],
                    item["required_scope"],
                    item["notes"],
                )
        return matrix
