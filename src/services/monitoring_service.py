"""Monitoring, health checks, notifications, and honest career reports."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Optional

from auth.token_manager import TokenManager
from permissions import PermissionRegistry
from services.ai_service import AIService


class MonitoringService:
    """Monitors auth health, approvals, follow-ups, deadlines, and reports."""

    def __init__(self, db, token_manager: Optional[TokenManager] = None) -> None:
        self.db = db
        self.token_manager = token_manager or TokenManager()
        self.permissions = PermissionRegistry(token_manager=self.token_manager)

    def health_report(self) -> dict[str, Any]:
        """Return live system health without exposing secrets or inventing metrics."""
        token_meta = self.token_manager.get_token_metadata()
        pending_approvals = self.db.list_approvals(status="awaiting_approval", limit=50)
        today_str = date.today().isoformat()
        due_followups = self.db.list_due_network_followups(today_str)
        discovered_jobs = self.db.list_discovered_jobs(limit=500)
        workflows = self.db.list_workflows(limit=20)
        failed_workflows = [w for w in workflows if w["status"] == "failed"]

        alerts: list[dict[str, str]] = []
        if not token_meta["has_token"]:
            alerts.append({"severity": "warning", "message": "No LinkedIn OAuth token stored."})
        elif token_meta["is_expired"]:
            alerts.append({"severity": "error", "message": "LinkedIn OAuth token has expired. Re-authenticate."})
        elif token_meta["days_remaining"] is not None and token_meta["days_remaining"] < 7:
            alerts.append(
                {
                    "severity": "warning",
                    "message": f"LinkedIn OAuth token expires in {token_meta['days_remaining']} days.",
                }
            )
        if pending_approvals:
            alerts.append(
                {"severity": "info", "message": f"{len(pending_approvals)} action(s) awaiting your approval."}
            )
        if due_followups:
            alerts.append(
                {"severity": "info", "message": f"{len(due_followups)} networking follow-up(s) due today."}
            )
        if failed_workflows:
            alerts.append(
                {"severity": "warning", "message": f"{len(failed_workflows)} recent workflow(s) failed."}
            )

        for alert in alerts:
            if alert["severity"] in {"warning", "error"}:
                self.db.add_notification(
                    category="health",
                    title="System Health Alert",
                    message=alert["message"],
                    severity=alert["severity"],
                )

        return {
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "auth": token_meta,
            "ai_reachable": AIService().is_available(),
            "counts": {
                "pending_approvals": len(pending_approvals),
                "due_followups": len(due_followups),
                "discovered_jobs": len(discovered_jobs),
                "applications": len(self.db.list_applications()),
                "network_contacts": len(self.db.list_network_contacts()),
                "companies": len(self.db.list_companies()),
                "content_drafts": len(self.db.list_content_drafts()),
                "published_posts": len(self.db.list_published_posts()),
                "leads": len(self.db.list_leads()),
                "recent_workflows": len(workflows),
                "failed_workflows": len(failed_workflows),
            },
            "alerts": alerts,
            "capabilities": self.permissions.get_capability_matrix(db=self.db),
        }

    def generate_career_report(self, period: str = "weekly") -> dict[str, Any]:
        """Generate an honest daily/weekly/monthly report from real SQLite data."""
        today_str = date.today().isoformat()
        apps = self.db.list_applications()
        app_by_status: dict[str, int] = {}
        for a in apps:
            st = a.get("status", "unknown")
            app_by_status[st] = app_by_status.get(st, 0) + 1

        contacts = self.db.list_network_contacts()
        contacts_by_stage: dict[str, int] = {}
        for c in contacts:
            st = c.get("stage", "researched")
            contacts_by_stage[st] = contacts_by_stage.get(st, 0) + 1

        jobs = self.db.list_discovered_jobs(limit=500)
        qualified_jobs = [j for j in jobs if j.get("relevance_score", 0) >= 55]
        drafts = self.db.list_content_drafts()
        published = self.db.list_published_posts()
        due_followups = self.db.list_due_network_followups(today_str)
        pending_approvals = self.db.list_approvals(status="awaiting_approval", limit=50)

        metrics = {
            "period": period,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "jobs_discovered_total": len(jobs),
            "jobs_qualified": len(qualified_jobs),
            "applications_total": len(apps),
            "applications_by_status": app_by_status,
            "network_contacts_total": len(contacts),
            "network_by_stage": contacts_by_stage,
            "due_followups_today": len(due_followups),
            "content_drafts_total": len(drafts),
            "published_posts_verified": sum(1 for p in published if p.get("verified")),
            "pending_approvals": len(pending_approvals),
            "unavailable_external_metrics": [
                "LinkedIn follower count (requires partner API)",
                "Post impressions/reach (requires partner API)",
                "Profile views (requires partner API)",
            ],
        }
        self.db.save_analytics_snapshot(
            {
                "metric_type": "career_report",
                "period": period,
                "source": "local_db",
                "metrics": metrics,
            }
        )
        return metrics
