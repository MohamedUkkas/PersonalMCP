"""AI orchestration MCP tools for natural-language goal planning and
multi-step autonomous workflow execution.

Tools:
  - plan_and_execute
  - list_workflows
  - get_workflow
"""

from __future__ import annotations

from typing import Any, Optional

from ai.orchestrator import AIOrchestrator


def register(mcp, db=None, ai_service=None) -> None:
    """Register all orchestration tools with the FastMCP server."""
    ai = ai_service

    @mcp.tool(
        name="plan_and_execute",
        description="Translate a natural-language career goal into a multi-step "
        "autonomous plan, execute all safe Level 1-2 steps autonomously, and gate "
        "Level 3-4 external actions behind human approval. Supports job discovery, "
        "company research, recruiter outreach, content strategy, profile audit, "
        "career reports, and lead generation.",
    )
    def plan_and_execute(
        goal: str,
        execute_safe: bool = True,
    ) -> dict[str, Any]:
        orchestrator = AIOrchestrator(service=ai, db=db) if db is not None else AIOrchestrator(service=ai)
        return orchestrator.plan_and_execute(goal=goal, execute_safe=execute_safe)

    @mcp.tool(
        name="list_workflows",
        description="List persisted autonomous workflows with their goals, intents, "
        "statuses, and step summaries.",
    )
    def list_workflows(limit: int = 30) -> dict[str, Any]:
        if db is None:
            return {
                "success": False,
                "status": "failed",
                "message": "Database handle required to list workflows.",
            }
        workflows = db.list_workflows(limit=limit)
        return {
            "success": True,
            "status": "completed",
            "count": len(workflows),
            "workflows": workflows,
        }

    @mcp.tool(
        name="get_workflow",
        description="Get the full detail of a single workflow by id, including its "
        "plan, step statuses, outputs, and errors.",
    )
    def get_workflow(workflow_id: str) -> dict[str, Any]:
        if db is None:
            return {
                "success": False,
                "status": "failed",
                "message": "Database handle required to get workflow.",
            }
        workflow = db.get_workflow(workflow_id)
        if not workflow:
            return {
                "success": False,
                "status": "failed",
                "message": f"Workflow '{workflow_id}' not found.",
            }
        return {
            "success": True,
            "status": "completed",
            "workflow": workflow,
        }
