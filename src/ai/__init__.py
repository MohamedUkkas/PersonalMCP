"""AI orchestration layer supporting Ollama (local) and OpenAI-compatible models.

Preferred local execution via Ollama; OpenAI-compatible endpoints used when
configured. Graceful deterministic-stub fallback when no provider is reachable.
"""

from ai.llm import AIService, AIServiceError
from ai.prompts import SYSTEM_PROMPTS
from ai.orchestrator import AIOrchestrator

__all__ = ["AIService", "AIServiceError", "SYSTEM_PROMPTS", "AIOrchestrator"]
