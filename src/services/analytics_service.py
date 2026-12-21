"""Analytics service for profile metrics and post performance reporting."""

from __future__ import annotations

from typing import Any, Optional

from database import Database


class AnalyticsService:
    """Service layer for generating analytics reports from local and external data."""

    def __init__(self, db: Optional[Database] = None) -> None:
        self.db = db or Database()

    def generate_weekly_report(self) -> dict[str, Any]:
        apps = self.db.list_applications()
        jobs = self.db.list_saved_jobs()
        drafts = self.db.list_content_drafts()
        return {
            "period": "weekly",
            "total_applications": len(apps),
            "saved_jobs": len(jobs),
            "content_drafts": len(drafts),
            "published_posts": len([d for d in drafts if d.get("published")]),
        }
