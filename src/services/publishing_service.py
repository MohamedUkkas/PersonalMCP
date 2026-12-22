"""Publishing service: drafts, publishing, scheduling, and editing LinkedIn posts.

Everything that reaches LinkedIn goes through :meth:`PublishingService.execute`,
which needs an approval signed with the user's PIN and runs it at most once.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo

from automation.approvals import (
    APPROVED,
    AWAITING,
    EXECUTING,
    ApprovalManager,
)
from config import settings
from database import Database
from integrations.linkedin_client import (
    LinkedInAPIError,
    LinkedInOfflineError,
    LinkedInUncertainError,
)
from integrations.posts_api import ANY_POST_URN_RE, POST_URN_RE, PostsAPI, post_urn_from
from logger import logger
from permissions import LEVEL_EXTERNAL, PermissionRegistry

MAX_POST_LENGTH = 3000
VISIBILITIES = {"PUBLIC", "CONNECTIONS"}
MAX_COMMENT_LENGTH = 1250
INTERACTIONS = {"comment_post", "like_post"}
POST_ACTIONS = {"publish_post", "schedule_post", "edit_post"} | INTERACTIONS
# An action still "executing" after this long was interrupted (crash, power cut).
INTERRUPTED_AFTER = timedelta(minutes=10)


def user_timezone() -> ZoneInfo:
    return ZoneInfo(settings.USER_TIMEZONE)


def parse_user_time(value: str) -> datetime:
    """Parse an ISO date and time to UTC. Without an offset it is the user's local time."""
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise ValueError(f"'{value}' is not a valid time. Use the form 2026-12-24T09:30.") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=user_timezone())
    return parsed.astimezone(timezone.utc)


def local_time_text(value: str | datetime) -> str:
    moment = parse_user_time(value) if isinstance(value, str) else value
    return moment.astimezone(user_timezone()).strftime("%a %d %b %Y, %H:%M ") + settings.USER_TIMEZONE


def _failure(status: str, message: str, **extra: Any) -> dict[str, Any]:
    return {"success": False, "status": status, "message": message, **extra}


class PublishingService:
    """Service layer for content drafts and approved publishing."""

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

    def _get_draft(self, draft_id: int) -> Optional[dict[str, Any]]:
        return next((d for d in self.db.list_content_drafts() if d["id"] == draft_id), None)

    # ------------------------------------------------------------------
    # Requests (these only create something for the user to approve)
    # ------------------------------------------------------------------
    @staticmethod
    def clean_payload(action_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate a post payload. Raises ValueError with a readable message."""
        cleaned = dict(payload)
        text = str(cleaned.get("content") or "").strip()
        if action_type in INTERACTIONS:
            if not ANY_POST_URN_RE.match(str(cleaned.get("post_urn") or "")):
                raise ValueError("Give the link of a LinkedIn post, or its URN.")
            if action_type == "comment_post" and not 0 < len(text) <= MAX_COMMENT_LENGTH:
                raise ValueError(f"A comment needs 1 to {MAX_COMMENT_LENGTH} characters.")
            cleaned["content"] = text
            return cleaned
        if not text:
            raise ValueError("Post content cannot be empty.")
        if len(text) > MAX_POST_LENGTH:
            raise ValueError(f"The post has {len(text)} characters. LinkedIn allows {MAX_POST_LENGTH}.")
        cleaned["content"] = text
        visibility = str(cleaned.get("visibility") or "PUBLIC").upper()
        if visibility not in VISIBILITIES:
            raise ValueError("Visibility must be PUBLIC or CONNECTIONS.")
        cleaned["visibility"] = visibility
        if action_type == "schedule_post":
            when = parse_user_time(str(cleaned.get("publish_at") or ""))
            if when <= datetime.now(timezone.utc):
                raise ValueError(f"The time {local_time_text(when)} has already passed.")
            cleaned["publish_at"] = when.isoformat()
        if action_type == "edit_post" and not POST_URN_RE.match(str(cleaned.get("post_urn") or "")):
            raise ValueError("A post URN is needed, like urn:li:share:123 or urn:li:ugcPost:123.")
        return cleaned

    def _request(
        self,
        action_type: str,
        payload: dict[str, Any],
        *,
        prefix: str,
        target: str,
        expected_result: str,
        risks: str,
    ) -> dict[str, Any]:
        """Create a Level 3 content-bound approval request."""
        action_id = f"{prefix}-{uuid.uuid4().hex[:10]}"
        approval = self.approvals.require_approval(
            action_id=action_id,
            action_type=action_type,
            payload=payload,
            level=LEVEL_EXTERNAL,
            target=target,
            source_info=f"draft:{payload.get('draft_id')}" if payload.get("draft_id") else "direct",
            expected_result=expected_result,
            risks=risks,
            permission_status=self.permissions.check_action_policy(action_type)["status"],
        )
        return {
            "success": True,
            "status": AWAITING,
            "approval": approval,
            "approval_url": settings.approval_url,
            "message": (
                f"Waiting for the user. They approve it with their PIN at {settings.approval_url} "
                "(python runner.py must be running). No tool can approve it."
            ),
        }

    def request_publish_approval(
        self,
        content: str,
        *,
        draft_id: Optional[int] = None,
        visibility: str = "PUBLIC",
        title: str = "LinkedIn Post",
    ) -> dict[str, Any]:
        """Ask the user to approve publishing a post now."""
        try:
            payload = self.clean_payload(
                "publish_post",
                {"draft_id": draft_id, "title": title, "content": content, "visibility": visibility},
            )
        except ValueError as exc:
            return _failure("failed", str(exc))
        return self._request(
            "publish_post",
            payload,
            prefix="post",
            target="linkedin_feed",
            expected_result=f"Publish a {payload['visibility']} post to your LinkedIn feed now.",
            risks="Visible on LinkedIn as soon as you approve it.",
        )

    def request_schedule_approval(
        self,
        publish_at: str,
        *,
        content: Optional[str] = None,
        draft_id: Optional[int] = None,
        visibility: str = "PUBLIC",
        title: str = "Scheduled LinkedIn Post",
    ) -> dict[str, Any]:
        """Ask the user to approve publishing a post at a later time."""
        if draft_id is not None and content is None:
            draft = self._get_draft(draft_id)
            if not draft:
                return _failure("failed", f"Draft {draft_id} not found.")
            content, title = draft["content"], draft.get("title") or title
        try:
            payload = self.clean_payload(
                "schedule_post",
                {
                    "draft_id": draft_id,
                    "title": title,
                    "content": content,
                    "visibility": visibility,
                    "publish_at": publish_at,
                },
            )
        except ValueError as exc:
            return _failure("failed", str(exc))
        result = self._request(
            "schedule_post",
            payload,
            prefix="sched",
            target="linkedin_feed",
            expected_result=(
                f"Publish a {payload['visibility']} post on {local_time_text(payload['publish_at'])}."
            ),
            risks="Goes out by itself at that time once approved. You can cancel it before then.",
        )
        result["publish_at_local"] = local_time_text(payload["publish_at"])
        expires_at = self.permissions.token_manager.get_token_metadata().get("expires_at")
        if expires_at and expires_at <= payload["publish_at"]:
            result["warning"] = (
                f"Your LinkedIn login expires on {local_time_text(expires_at)}, before this post "
                "is due. Sign in again before then or it will fail."
            )
        return result

    def request_edit_post_approval(
        self,
        post_urn: str,
        new_content: str,
        *,
        draft_id: Optional[int] = None,
    ) -> dict[str, Any]:
        """Ask the user to approve replacing the text of a published post."""
        try:
            payload = self.clean_payload(
                "edit_post",
                {"post_urn": (post_urn or "").strip(), "draft_id": draft_id, "content": new_content},
            )
        except ValueError as exc:
            return _failure("failed", str(exc))
        payload.pop("visibility", None)  # LinkedIn cannot change this on an existing post.
        return self._request(
            "edit_post",
            payload,
            prefix="post-edit",
            target=payload["post_urn"],
            expected_result=f"Replace the whole text of LinkedIn post {payload['post_urn']}.",
            risks="The new text is visible as soon as you approve it. Mentions become plain text.",
        )

    def request_interaction(self, post: str, comment: Optional[str] = None) -> dict[str, Any]:
        """Ask the user to approve a comment on a post, or a like if there is no comment."""
        action_type = "like_post" if comment is None else "comment_post"
        try:
            payload = self.clean_payload(
                action_type, {"post_urn": post_urn_from(post), "content": comment or ""}
            )
        except ValueError as exc:
            return _failure("failed", str(exc))
        urn = payload["post_urn"]
        payload["post_link"] = f"https://www.linkedin.com/feed/update/{urn}/"
        for rec in self.approvals.list_all(limit=1000):
            if (
                rec["action_type"] == action_type
                and rec["target"] == urn
                and rec["status"] in {AWAITING, APPROVED, EXECUTING, "completed", "unknown"}
                and rec["content"].get("content") == payload["content"]
            ):
                return _failure("failed", f"This was already requested or done (status: {rec['status']}).")
        return self._request(
            action_type,
            payload,
            prefix=action_type.split("_")[0],
            target=urn,
            expected_result="Like this post as you." if comment is None else "Comment on this post as you.",
            risks="Visible on LinkedIn as soon as you approve it.",
        )

    def publish_draft(self, draft_id: int, approval_id: Optional[str] = None) -> dict[str, Any]:
        """Request approval for a draft, or run an existing approval for that draft."""
        draft = self._get_draft(draft_id)
        if not draft:
            return _failure("failed", f"Draft {draft_id} not found.")
        if not approval_id:
            return self.request_publish_approval(
                content=draft["content"],
                draft_id=draft_id,
                title=draft.get("title") or f"Draft #{draft_id}",
            )
        record = self.approvals.get_pending(approval_id)
        if record and record["content"].get("draft_id") != draft_id:
            return _failure("failed", f"Approval '{approval_id}' is not for draft {draft_id}.")
        return self.execute(approval_id)

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------
    def publish_approved(self, action_id: str) -> dict[str, Any]:
        return self.execute(action_id)

    def edit_post_approved(self, action_id: str) -> dict[str, Any]:
        return self.execute(action_id)

    def execute(self, action_id: str) -> dict[str, Any]:
        """Run an approved publish, scheduled publish, or edit. Runs at most once."""
        record = self.approvals.get_pending(action_id)
        if not record:
            return _failure("failed", f"Approval '{action_id}' not found.")
        action_type = record["action_type"]
        if action_type not in POST_ACTIONS:
            return _failure("failed", f"'{action_type}' is not a post action.")
        if record["status"] == "completed":
            return _failure("completed", "This was already done. It will not run twice.")

        payload = record["content"]
        if action_type == "schedule_post" and record["status"] == APPROVED:
            if parse_user_time(payload["publish_at"]) > datetime.now(timezone.utc):
                return _failure(
                    "scheduled",
                    f"Approved. It goes out on {local_time_text(payload['publish_at'])}.",
                )
        ok, reason = self.approvals.claim_for_execution(action_id)
        if not ok:
            current = self.approvals.get_pending(action_id)
            return _failure(current["status"] if current else "failed", reason, approval_url=settings.approval_url)

        # Older versions stored edits as "publish_post" with a post_urn. Running
        # those as a publish would create a second post.
        is_edit = action_type == "edit_post" or (action_type == "publish_post" and bool(payload.get("post_urn")))
        try:
            if action_type in INTERACTIONS:
                return self._interact(record)
            return self._edit(record) if is_edit else self._publish(record)
        except LinkedInUncertainError as exc:
            message = (
                f"{exc} LinkedIn may or may not have accepted it. Check your profile. "
                "It will not be sent again automatically."
            )
            return self._fail(action_id, "unknown", message)
        except LinkedInOfflineError as exc:
            if action_type != "schedule_post":
                return self._fail(action_id, "failed", str(exc))
            # Typical for a laptop that just woke up. The approval stays valid and
            # run_due_posts tries again until the post is too late.
            self.approvals.close_if(action_id, EXECUTING, APPROVED, f"{exc} Trying again soon.")
            return _failure("retrying", f"{exc} Trying again soon.")
        except LinkedInAPIError as exc:
            if "401" in str(exc) or "403" in str(exc) or "No LinkedIn access token" in str(exc):
                return self._fail(
                    action_id,
                    "permission_required",
                    f"{exc} Sign in to LinkedIn again and check that 'Share on LinkedIn' "
                    "(w_member_social) is enabled on your LinkedIn app.",
                )
            if "426" in str(exc):
                return self._fail(
                    action_id,
                    "failed",
                    f"{exc}. LinkedIn retired API version {settings.LINKEDIN_API_VERSION}. "
                    "Set a newer LINKEDIN_API_VERSION in .env.",
                )
            return self._fail(action_id, "failed", str(exc))
        except Exception as exc:
            logger.exception("Unexpected error while executing %s", action_id)
            return self._fail(action_id, "unknown", f"Unexpected error: {exc}. Check your LinkedIn profile.")

    def _fail(self, action_id: str, status: str, message: str) -> dict[str, Any]:
        self.approvals.mark_status(action_id, status, message)
        self._notify_problem(action_id, message)
        return _failure(status, message)

    def _notify_problem(self, action_id: str, message: str) -> None:
        self.db.add_notification(
            category="publishing",
            title="LinkedIn post problem",
            message=f"{message} (action {action_id})",
            severity="error",
        )

    def _publish(self, record: dict[str, Any]) -> dict[str, Any]:
        action_id, payload = record["action_id"], record["content"]
        author_urn = self.posts_api.get_member_urn()
        if not author_urn:
            return self._fail(action_id, "permission_required", "LinkedIn did not say which member you are.")
        res = self.posts_api.create_ugc_post(
            author_urn=author_urn,
            text=payload["content"],
            visibility=payload.get("visibility", "PUBLIC"),
        )
        post_urn = res.get("id")
        # From here on the post is live, so record that before anything else.
        self.approvals.mark_status(action_id, "completed", f"Published post {post_urn}.")
        pub_id = self.db.save_published_post(
            {
                "draft_id": payload.get("draft_id"),
                "linkedin_post_urn": post_urn,
                "content": payload["content"],
                "content_hash": record["content_hash"],
                "status": "completed",
                "approval_id": action_id,
                "verified": bool(post_urn),
                "verification_details": (
                    f"LinkedIn returned post URN: {post_urn}" if post_urn else "No URN returned."
                ),
                "published_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        if payload.get("draft_id"):
            self.db.mark_content_published(int(payload["draft_id"]))
        self.db.add_notification(
            "publishing", "Post published", f"{payload.get('title') or 'Your post'} is live on LinkedIn."
        )
        return {
            "success": True,
            "status": "completed",
            "message": "Published on LinkedIn.",
            "published_post_id": pub_id,
            "linkedin_post_urn": post_urn,
            "verified": bool(post_urn),
            "data": res,
        }

    def _interact(self, record: dict[str, Any]) -> dict[str, Any]:
        action_id, payload = record["action_id"], record["content"]
        actor = self.posts_api.get_member_urn()
        if not actor:
            return self._fail(action_id, "permission_required", "LinkedIn did not say which member you are.")
        is_comment = record["action_type"] == "comment_post"
        if is_comment:
            self.posts_api.create_comment(actor, payload["post_urn"], payload["content"])
        else:
            self.posts_api.create_like(actor, payload["post_urn"])
        message = "Comment added." if is_comment else "Post liked."
        self.approvals.mark_status(action_id, "completed", message)
        self.db.add_notification("publishing", message, payload.get("post_link") or payload["post_urn"])
        return {"success": True, "status": "completed", "message": message}

    def _edit(self, record: dict[str, Any]) -> dict[str, Any]:
        action_id, payload = record["action_id"], record["content"]
        post_urn = payload["post_urn"]
        http_status = self.posts_api.update_post(post_urn, payload["content"])
        self.approvals.mark_status(action_id, "completed", f"Edited post {post_urn}.")
        edit_id = self.db.save_post_edit(
            {
                "draft_id": payload.get("draft_id"),
                "linkedin_post_urn": post_urn,
                "content": payload["content"],
                "content_hash": record["content_hash"],
                "status": "completed",
                "approval_id": action_id,
                "verified": True,
                "verification_details": f"LinkedIn accepted the edit (HTTP {http_status}).",
                "edited_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        return {
            "success": True,
            "status": "completed",
            "message": "LinkedIn accepted the edit.",
            "edit_id": edit_id,
            "linkedin_post_urn": post_urn,
            "verified": True,
        }

    # ------------------------------------------------------------------
    # Scheduled posts
    # ------------------------------------------------------------------
    def list_scheduled_posts(self, include_finished: bool = False) -> list[dict[str, Any]]:
        posts = []
        for rec in self.approvals.list_all(limit=1000):
            if rec["action_type"] != "schedule_post":
                continue
            if not include_finished and rec["status"] not in {AWAITING, APPROVED, EXECUTING}:
                continue
            posts.append(
                {
                    "action_id": rec["action_id"],
                    "status": rec["status"],
                    "publish_at": rec["content"].get("publish_at"),
                    "publish_at_local": local_time_text(rec["content"]["publish_at"]),
                    "title": rec["content"].get("title"),
                    "content": rec["content"].get("content"),
                    "visibility": rec["content"].get("visibility"),
                    "notes": rec.get("decision_notes"),
                }
            )
        return sorted(posts, key=lambda p: p["publish_at"])

    def cancel_scheduled_post(self, action_id: str) -> dict[str, Any]:
        record = self.approvals.get_pending(action_id)
        if not record or record["action_type"] != "schedule_post":
            return _failure("failed", f"Scheduled post '{action_id}' not found.")
        if not self.approvals.reject(action_id, notes="Cancelled."):
            return _failure(record["status"], "Too late to cancel: it already ran or is running.")
        return {"success": True, "status": "cancelled", "message": "Cancelled. It will not go out."}

    def run_due_posts(self, now: Optional[datetime] = None) -> list[dict[str, Any]]:
        """Publish approved posts that are due. Safe to call from several processes."""
        now = now or datetime.now(timezone.utc)
        max_delay = timedelta(minutes=settings.SCHEDULED_POST_MAX_DELAY_MINUTES)
        results: list[dict[str, Any]] = []

        def close(rec: dict[str, Any], status: str, message: str) -> None:
            # Another process may be handling the same action, so change it only
            # if nothing happened to it since it was read.
            if self.approvals.close_if(rec["action_id"], rec["status"], status, message):
                self._notify_problem(rec["action_id"], message)
                results.append({"action_id": rec["action_id"], **_failure(status, message)})

        for rec in self.approvals.list_all(limit=1000):
            status = rec["status"]
            if status == EXECUTING:
                if datetime.fromisoformat(rec["updated_at"]) < now - INTERRUPTED_AFTER:
                    close(
                        rec,
                        "unknown",
                        "Interrupted while sending. Check your LinkedIn profile to see "
                        "whether it went through.",
                    )
                continue
            if rec["action_type"] != "schedule_post" or status not in {AWAITING, APPROVED}:
                continue
            publish_at = parse_user_time(rec["content"]["publish_at"])
            if publish_at > now:
                continue
            if now - publish_at > max_delay:
                why = (
                    "it was not approved in time"
                    if status == AWAITING
                    else "the computer was off, asleep, or offline at that time"
                )
                close(
                    rec,
                    "missed",
                    f"Not published: due {local_time_text(publish_at)}, but {why}. "
                    "Schedule it again if you still want it.",
                )
            elif status == APPROVED:
                results.append({"action_id": rec["action_id"], **self.execute(rec["action_id"])})
        return results
