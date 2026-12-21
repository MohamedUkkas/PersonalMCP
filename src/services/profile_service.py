"""Profile service for handling profile fetch and AI-powered profile optimization."""

from __future__ import annotations

from typing import Any, Optional

from ai.orchestrator import AIOrchestrator
from database import Database
from integrations.profile_api import ProfileAPI
from integrations.linkedin_client import LinkedInAPIError


class ProfileService:
    """Service layer for profile fetching and AI analysis."""

    def __init__(
        self,
        profile_api: Optional[ProfileAPI] = None,
        ai: Optional[AIOrchestrator] = None,
        db: Optional[Database] = None,
    ) -> None:
        self.profile_api = profile_api or ProfileAPI()
        self.ai = ai or AIOrchestrator()
        self.db = db or Database()

    def get_my_profile(self) -> dict[str, Any]:
        try:
            profile = self.profile_api.get_my_profile()
            return {"success": True, "status": "completed", "data": profile}
        except LinkedInAPIError as exc:
            return {
                "success": False,
                "status": "permission_required",
                "message": str(exc),
                "data": None,
            }

    def analyze_profile(self, profile_data: dict[str, Any]) -> dict[str, Any]:
        text = (
            f"Headline: {profile_data.get('headline', '')}\n"
            f"Summary: {profile_data.get('summary', '')}\n"
            f"Industry: {profile_data.get('industry', '')}"
        )
        suggestions = self.ai.suggest_improvements(text)
        return {
            "success": True,
            "status": "completed",
            "data": {
                "profile": profile_data,
                "suggestions": suggestions,
            },
        }
