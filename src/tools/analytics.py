"""Analytics MCP tools.

Tools:
  - analyze_profile_metrics
  - analyze_post_performance
  - track_follower_growth
  - track_engagement
  - generate_weekly_report
  - generate_monthly_report

Only uses analytics data legitimately available to the connected account.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from services.ai_service import AIService

AI = AIService()


def register(mcp, db) -> None:
    """Register all analytics tools with the FastMCP server."""

    @mcp.tool(
        name="analyze_profile_metrics",
        description="Analyze profile metrics such as views and impressions "
        "(data limited to what LinkedIn makes available to the account).",
    )
    def analyze_profile_metrics() -> dict[str, Any]:
        # LinkedIn's public API exposes limited profile metadata, not
        # granular analytics. Return a placeholder that explains this.
        return {
            "success": True,
            "error": None,
            "metrics": {
                "profile_views": "not_available_via_public_api",
                "impressions": "not_available_via_public_api",
                "appearances_in_search": "not_available_via_public_api",
            },
            "note": (
                "Detailed profile metrics require LinkedIn's analytics "
                "product, which is not exposed via the public REST API. "
                "Track your own interactions locally using this server."
            ),
        }

    @mcp.tool(
        name="analyze_post_performance",
        description="Analyze performance of a specific post (demo data unless "
        "authorized analytics are available).",
    )
    def analyze_post_performance(post_urn: str) -> dict[str, Any]:
        return {
            "success": True,
            "error": None,
            "post_urn": post_urn,
            "performance": {
                "impressions": "not_available_via_public_api",
                "reactions": "not_available_via_public_api",
                "comments": "not_available_via_public_api",
                "shares": "not_available_via_public_api",
                "clicks": "not_available_via_public_api",
            },
            "note": (
                "Post-level analytics are not exposed via LinkedIn's public "
                "REST API. Use the LinkedIn website for full analytics."
            ),
        }

    @mcp.tool(
        name="track_follower_growth",
        description="Track follower growth over time (local tracking only).",
    )
    def track_follower_growth() -> dict[str, Any]:
        return {
            "success": True,
            "error": None,
            "follower_growth": {
                "current_followers": "not_available_via_public_api",
                "growth_last_30_days": "not_available_via_public_api",
            },
            "note": (
                "Follower counts require LinkedIn Sales Navigator or "
                "analytics product access not present in the public API."
            ),
        }

    @mcp.tool(
        name="track_engagement",
        description="Track engagement metrics on your content (local tracking only).",
    )
    def track_engagement() -> dict[str, Any]:
        return {
            "success": True,
            "error": None,
            "engagement": {
                "total_reactions": "not_available_via_public_api",
                "total_comments": "not_available_via_public_api",
                "total_shares": "not_available_via_public_api",
            },
            "note": (
                "Engagement metrics are not exposed via LinkedIn's public "
                "REST API. Track manually via the LinkedIn UI."
            ),
        }

    @mcp.tool(
        name="generate_weekly_report",
        description="Generate a weekly LinkedIn activity report from locally "
        "stored data (applications, drafts, connections).",
    )
    def generate_weekly_report() -> dict[str, Any]:
        week_ago = (date.today() - timedelta(days=7)).isoformat()
        applications = db.list_applications()
        saved_jobs = db.list_saved_jobs()
        drafts = db.list_content_drafts()
        notes = db.list_connection_notes()

        recent_apps = [
            a for a in applications if (a.get("created_at") or "") >= week_ago
        ]
        recent_drafts = [
            d for d in drafts if (d.get("created_at") or "") >= week_ago
        ]

        return {
            "success": True,
            "error": None,
            "report_type": "weekly",
            "period": f"{week_ago} to {date.today().isoformat()}",
            "applications_tracked": len(recent_apps),
            "jobs_saved": len(saved_jobs),
            "drafts_created": len(recent_drafts),
            "connection_notes": len(notes),
            "summary": AI.generate(
                "Summarize the following weekly LinkedIn activity into a brief "
                "professional report:\n"
                f"- Applications tracked this week: {len(recent_apps)}\n"
                f"- Jobs saved: {len(saved_jobs)}\n"
                f"- Content drafts created: {len(recent_drafts)}\n"
                f"- Connection notes: {len(notes)}",
            ),
        }

    @mcp.tool(
        name="generate_monthly_report",
        description="Generate a monthly LinkedIn activity report from locally "
        "stored data.",
    )
    def generate_monthly_report() -> dict[str, Any]:
        month_ago = (date.today() - timedelta(days=30)).isoformat()
        applications = db.list_applications()
        saved_jobs = db.list_saved_jobs()
        drafts = db.list_content_drafts()
        notes = db.list_connection_notes()

        recent_apps = [
            a for a in applications if (a.get("created_at") or "") >= month_ago
        ]
        recent_drafts = [
            d for d in drafts if (d.get("created_at") or "") >= month_ago
        ]

        statuses = {}
        for app in recent_apps:
            status = app.get("status", "unknown")
            statuses[status] = statuses.get(status, 0) + 1

        return {
            "success": True,
            "error": None,
            "report_type": "monthly",
            "period": f"{month_ago} to {date.today().isoformat()}",
            "applications_tracked": len(recent_apps),
            "jobs_saved": len(saved_jobs),
            "drafts_created": len(recent_drafts),
            "connection_notes": len(notes),
            "status_breakdown": statuses,
            "summary": AI.generate(
                "Summarize the following monthly LinkedIn activity into a brief "
                "professional report:\n"
                f"- Applications tracked this month: {len(recent_apps)}\n"
                f"- Status breakdown: {statuses}\n"
                f"- Jobs saved: {len(saved_jobs)}\n"
                f"- Content drafts created: {len(recent_drafts)}\n"
                f"- Connection notes: {len(notes)}",
            ),
        }
