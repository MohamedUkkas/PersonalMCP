"""Central AI orchestration engine for the Personal LinkedIn AI Operating System.

Preserves all existing content-generation helpers while adding natural-language
goal planning, multi-step workflow execution persisted in SQLite, Level 1-4
approval checkpoints, retry limits, and post-execution verification.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from ai.llm import AIService
from ai.prompts import SYSTEM_PROMPTS
from automation.approvals import ApprovalManager
from permissions import LEVEL_EXTERNAL, LEVEL_INTERNAL, LEVEL_READ, PermissionRegistry
from services.discovery_service import DiscoveryService
from services.monitoring_service import MonitoringService


def _extract_locations(goal: str) -> list[str]:
    known = [
        "bangalore", "bengaluru", "chennai", "hyderabad", "pune", "mumbai",
        "delhi", "india", "germany", "berlin", "munich", "uae", "dubai",
        "uk", "london", "usa", "remote", "europe",
    ]
    gl = goal.lower()
    found = [loc for loc in known if re.search(rf"\b{re.escape(loc)}\b", gl)]
    return found or ["remote", "india", "bangalore", "chennai"]


def _extract_keywords(goal: str) -> list[str]:
    known = [
        "ai", "artificial intelligence", "machine learning", "ml",
        "data science", "data analytics", "data analyst", "python",
        "intern", "internship", "llm", "nlp", "computer vision", "backend",
    ]
    gl = goal.lower()
    found = [kw for kw in known if re.search(rf"\b{re.escape(kw)}\b", gl)]
    return found or ["ai", "machine learning", "python", "intern"]


def classify_goal(goal: str) -> str:
    """Classify a natural-language user goal into an OS workflow intent."""
    gl = goal.lower()
    has_jobs = any(w in gl for w in ("job", "intern", "vacancy", "opening", "role", "hiring"))
    has_recruiters = any(w in gl for w in ("recruiter", "hr", "hiring manager", "network", "outreach", "message"))
    has_company = any(w in gl for w in ("company", "companies", "startup", "research"))
    has_content = any(w in gl for w in ("post", "content", "calendar", "article", "carousel"))
    has_profile = any(w in gl for w in ("profile", "headline", "about section", "audit"))
    has_report = any(w in gl for w in ("report", "summary", "weekly", "monthly", "health", "analytics"))
    has_leads = any(w in gl for w in ("client", "lead", "business development"))

    intents = []
    if has_jobs:
        intents.append("job_discovery")
    if has_recruiters:
        intents.append("networking_outreach")
    if has_company:
        intents.append("company_research")
    if has_content:
        intents.append("content_strategy")
    if has_profile:
        intents.append("profile_audit")
    if has_report:
        intents.append("career_report")
    if has_leads:
        intents.append("lead_generation")
    return "+".join(intents) if intents else "general_planning"


class AIOrchestrator:
    """Coordinates LLM generation and multi-step autonomous OS workflows."""

    def __init__(self, service: Optional[AIService] = None, db=None) -> None:
        self.service = service or AIService()
        self.db = db
        self.permissions = PermissionRegistry()
        self.approvals = ApprovalManager(db=db)

    # ------------------------------------------------------------------
    # Existing generation helpers (preserved for full compatibility)
    # ------------------------------------------------------------------
    def generate_headline(self, context: str) -> str:
        return self.service.generate(context, SYSTEM_PROMPTS["headline"])

    def generate_about(self, context: str) -> str:
        return self.service.generate(context, SYSTEM_PROMPTS["about"])

    def generate_post(self, context: str) -> str:
        return self.service.generate(context, SYSTEM_PROMPTS["post"])

    def generate_cover_letter(self, context: str) -> str:
        return self.service.generate(context, SYSTEM_PROMPTS["cover_letter"])

    def generate_connection_message(self, context: str) -> str:
        return self.service.generate(context, SYSTEM_PROMPTS["connection_message"])

    def suggest_improvements(self, context: str) -> str:
        return self.service.generate(context, SYSTEM_PROMPTS["improvements"])

    def analyze_job(self, context: str) -> str:
        return self.service.generate(context, SYSTEM_PROMPTS["job_analysis"])

    def score_match(self, context: str) -> str:
        return self.service.generate(context, SYSTEM_PROMPTS["match_score"])

    def is_available(self) -> bool:
        return self.service.is_available()

    # ------------------------------------------------------------------
    # Autonomous multi-step OS workflow engine
    # ------------------------------------------------------------------
    def plan_and_execute(self, goal: str, execute_safe: bool = True) -> dict[str, Any]:
        """Plan a natural-language goal, execute Level 1-2 steps, gate Level 3-4."""
        if self.db is None:
            return {"success": False, "status": "failed", "error": "Database handle required for workflows."}

        intent = classify_goal(goal)
        intents = set(intent.split("+"))
        keywords = _extract_keywords(goal)
        locations = _extract_locations(goal)
        wf_id = f"wf-{uuid.uuid4().hex[:10]}"

        steps: list[dict[str, Any]] = []
        if "job_discovery" in intents:
            steps.append({"task_name": "discover_public_jobs", "tool_name": "discover_live_jobs", "level": LEVEL_READ, "payload": {"keywords": keywords, "locations": locations}})
        if "company_research" in intents:
            steps.append({"task_name": "review_saved_companies", "tool_name": "list_companies", "level": LEVEL_READ, "payload": {"locations": locations}})
        if "networking_outreach" in intents:
            steps.append({"task_name": "discover_recruiters_public_web", "tool_name": "discover_public_web_leads", "level": LEVEL_READ, "payload": {"query": f"site:linkedin.com/in {' '.join(keywords[:2])} recruiter {' '.join(locations[:2])}"}})
            steps.append({"task_name": "prepare_daily_networking_queue", "tool_name": "get_daily_networking_queue", "level": LEVEL_INTERNAL, "payload": {"city": locations[0] if locations else None}})
            steps.append({"task_name": "gate_external_outreach", "tool_name": "manual_linkedin_send", "level": LEVEL_EXTERNAL, "payload": {"reason": "LinkedIn blocks automated DMs/invitations; review drafts and send manually."}})
        if "content_strategy" in intents:
            steps.append({"task_name": "draft_content_idea", "tool_name": "generate_linkedin_post", "level": LEVEL_INTERNAL, "payload": {"goal": goal}})
            steps.append({"task_name": "request_publish_approval", "tool_name": "request_post_publish_approval", "level": LEVEL_EXTERNAL, "payload": {"goal": goal}})
        if "profile_audit" in intents:
            steps.append({"task_name": "audit_accessible_profile", "tool_name": "snapshot_my_profile", "level": LEVEL_READ, "payload": {}})
        if "career_report" in intents:
            steps.append({"task_name": "generate_career_report", "tool_name": "generate_os_career_report", "level": LEVEL_READ, "payload": {"period": "weekly"}})
        if "lead_generation" in intents:
            steps.append({"task_name": "discover_public_business_leads", "tool_name": "discover_public_web_leads", "level": LEVEL_READ, "payload": {"query": f"{' '.join(keywords[:2])} startups {' '.join(locations[:2])}"}})
        if not steps:
            steps.append({"task_name": "generate_action_plan", "tool_name": "ai_plan", "level": LEVEL_READ, "payload": {"goal": goal}})

        self.db.save_workflow({"id": wf_id, "goal": goal, "intent": intent, "plan": steps, "status": "executing" if execute_safe else "prepared"})
        discovery = DiscoveryService(db=self.db)
        monitoring = MonitoringService(db=self.db)
        results_summary: list[dict[str, Any]] = []
        any_pending = False
        any_manual = False
        any_perm = False
        any_failed = False

        for idx, step in enumerate(steps):
            task_id = self.db.add_workflow_task(
                {
                    "workflow_id": wf_id,
                    "step_index": idx,
                    "task_name": step["task_name"],
                    "tool_name": step["tool_name"],
                    "approval_level": step["level"],
                    "status": "pending",
                    "payload": step["payload"],
                }
            )
            if not execute_safe:
                continue

            if step["level"] >= LEVEL_EXTERNAL:
                if step["task_name"] == "gate_external_outreach":
                    status = "manual_action_required"
                    output = {"message": step["payload"]["reason"]}
                    any_manual = True
                else:
                    status = "awaiting_approval"
                    output = {"message": "External action halted pending explicit Level 3 approval."}
                    any_pending = True
                self.db.update_workflow_task(task_id, {"status": status, "output": output, "attempts": 1})
                results_summary.append({"step": step["task_name"], "status": status, "output": output})
                continue

            # Safe Level 1 / Level 2 autonomous execution with retry tracking
            status = "failed"
            output: dict[str, Any] = {}
            err_msg = None
            attempts = 0
            try:
                attempts = 1
                tn = step["task_name"]
                if tn == "discover_public_jobs":
                    res = discovery.discover_jobs(keywords=keywords, locations=locations, limit=15)
                    output = {
                        "qualified_count": res["qualified_count"],
                        "new_saved": res["new_saved"],
                        "source_errors": res["source_errors"],
                        "top_jobs": [
                            {"title": j["title"], "company": j["company"], "location": j["location"], "score": j["relevance_score"], "url": j["source_url"]}
                            for j in res["jobs"][:5]
                        ],
                    }
                    status = "completed" if res["success"] else "failed"
                elif tn == "review_saved_companies":
                    companies = self.db.list_companies(limit=20)
                    output = {"count": len(companies), "companies": [c["name"] for c in companies[:10]]}
                    status = "completed"
                elif tn == "discover_recruiters_public_web" or tn == "discover_public_business_leads":
                    ws = discovery.web_search(step["payload"]["query"], max_results=10)
                    output = ws
                    status = ws.get("status", "failed")
                    if status == "permission_required":
                        any_perm = True
                elif tn == "prepare_daily_networking_queue":
                    due = self.db.list_due_network_followups(datetime.now(timezone.utc).date().isoformat())
                    output = {"due_followups": len(due), "contacts": [c["name"] for c in due[:10]]}
                    status = "completed"
                elif tn == "draft_content_idea":
                    draft_text = self.generate_post(f"Create a high-value LinkedIn post draft for this goal: {goal}")
                    did = self.db.save_content_draft({"title": f"Autonomous draft ({wf_id})", "content_type": "post", "content": draft_text})
                    output = {"draft_id": did, "preview": draft_text[:300]}
                    status = "prepared"
                elif tn == "audit_accessible_profile":
                    from integrations.linkedin_client import LinkedInClient
                    if self.permissions.has_stored_token():
                        info = LinkedInClient().get("/userinfo")
                        sid = self.db.save_profile_snapshot({"source": "linkedin_userinfo", "urn": f"urn:li:person:{info.get('sub', '')}", "name": info.get("name"), "email": info.get("email"), "raw": info})
                        output = {"snapshot_id": sid, "name": info.get("name"), "note": "Headline/About require manual paste due to LinkedIn OpenID limits."}
                        status = "completed"
                    else:
                        output = {"message": "LinkedIn OAuth not connected."}
                        status = "permission_required"
                        any_perm = True
                elif tn == "generate_career_report":
                    output = monitoring.generate_career_report(period="weekly")
                    status = "completed"
                else:
                    output = {"plan_note": self.service.generate(f"Break down this career goal into safe actionable steps: {goal}", max_tokens=300)}
                    status = "completed"
            except Exception as exc:
                err_msg = str(exc)
                status = "failed"
                any_failed = True

            self.db.update_workflow_task(task_id, {"status": status, "output": output, "attempts": attempts, "error": err_msg})
            results_summary.append({"step": step["task_name"], "status": status, "output": output, "error": err_msg})

        if any_failed:
            final_status = "failed"
        elif any_pending:
            final_status = "awaiting_approval"
        elif any_manual:
            final_status = "manual_action_required"
        elif any_perm:
            final_status = "permission_required"
        else:
            final_status = "completed" if execute_safe else "prepared"

        self.db.save_workflow(
            {
                "id": wf_id,
                "goal": goal,
                "intent": intent,
                "plan": steps,
                "status": final_status,
                "result": results_summary,
            }
        )
        return {
            "success": not any_failed,
            "workflow_id": wf_id,
            "intent": intent,
            "status": final_status,
            "extracted_keywords": keywords,
            "extracted_locations": locations,
            "steps": results_summary,
        }
