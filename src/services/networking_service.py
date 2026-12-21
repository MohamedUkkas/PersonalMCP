"""Networking service for professional search and connection notes."""

from __future__ import annotations

from typing import Any, Optional

from database import Database
from ai.orchestrator import AIOrchestrator


class NetworkingService:
    """Service layer for professional search, outreach messages, and notes."""

    def __init__(
        self,
        db: Optional[Database] = None,
        ai: Optional[AIOrchestrator] = None,
    ) -> None:
        self.db = db or Database()
        self.ai = ai or AIOrchestrator()

    def add_note(self, profile_urn: str, name: str, headline: str, notes: str) -> int:
        return self.db.save_connection_note(
            {
                "profile_urn": profile_urn,
                "name": name,
                "headline": headline,
                "notes": notes,
            }
        )

    def generate_outreach(self, recipient_name: str, topic: str) -> str:
        prompt = f"Write a personalized LinkedIn connection message for {recipient_name} regarding {topic}."
        return self.ai.generate_connection_message(prompt)
