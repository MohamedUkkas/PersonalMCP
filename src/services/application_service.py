"""Application service for tracking job applications and tailoring materials."""

from __future__ import annotations

from typing import Any, Optional

from database import Database
from ai.orchestrator import AIOrchestrator


class ApplicationService:
    """Service layer for managing job applications, cover letters, and resumes."""

    def __init__(
        self,
        db: Optional[Database] = None,
        ai: Optional[AIOrchestrator] = None,
    ) -> None:
        self.db = db or Database()
        self.ai = ai or AIOrchestrator()

    def create_application(self, data: dict[str, Any]) -> int:
        return self.db.save_application(data)

    def generate_cover_letter(self, job_title: str, company: str, job_description: str) -> str:
        prompt = f"Job Title: {job_title}\nCompany: {company}\nDescription: {job_description}"
        return self.ai.generate_cover_letter(prompt)
