"""MCP tool implementations for LinkedIn operations."""

from tools.approvals import register as register_approvals
from tools.applications import register as register_applications
from tools.analytics import register as register_analytics
from tools.browser import register as register_browser
from tools.content import register as register_content
from tools.discovery import register as register_discovery
from tools.jobs import register as register_jobs
from tools.mail_outreach import register as register_mail_outreach
from tools.monitoring import register as register_monitoring
from tools.networking import register as register_networking
from tools.oauth import register as register_oauth
from tools.orchestration import register as register_orchestration
from tools.profile import register as register_profile
from tools.research import register as register_research
from tools.scheduler import register as register_scheduler


def register_all(mcp, db=None, discovery_service=None, monitoring_service=None,
                 token_manager=None, ai_service=None, approvals=None) -> None:
    """Register every MCP tool module with the FastMCP server."""
    register_profile(mcp)
    register_jobs(mcp)
    register_applications(mcp, db)
    register_networking(mcp, db)
    register_content(mcp, db)
    register_analytics(mcp, db)
    register_research(mcp)
    register_discovery(mcp, db)
    register_approvals(mcp, db, approvals)
    register_mail_outreach(mcp, db, approvals)
    register_browser(mcp)
    register_scheduler(mcp, db, discovery_service, monitoring_service)
    register_orchestration(mcp, db, ai_service)
    register_monitoring(mcp, db, token_manager)
    register_oauth(mcp, db)
