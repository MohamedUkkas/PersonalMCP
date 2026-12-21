"""AI orchestration layer supporting Ollama (local) and OpenAI-compatible models.

The AI service is responsible for:
  - Generating content (posts, headlines, about sections, cover letters, etc.)
  - Analyzing profiles and job descriptions
  - Natural-language request routing (tool selection hints)

Local execution via Ollama is preferred; OpenAI-compatible endpoints are
used when configured. No data is sent to any model unless explicitly
configured by the user.
"""

from __future__ import annotations

from typing import Any, Optional

import httpx

from config import settings
from logger import logger


class AIServiceError(RuntimeError):
    """Raised when the AI service cannot fulfill a request."""


class AIService:
    """Chat-completion style client for local or remote LLMs."""

    def __init__(self) -> None:
        self.provider: str = "ollama"  # ollama | openai | stub
        self.base_url = settings.OLLAMA_BASE_URL
        self.model = settings.OLLAMA_MODEL
        self.openai_api_key = settings.OPENAI_API_KEY
        self.openai_base_url = settings.OPENAI_BASE_URL
        self.openai_model = settings.OPENAI_MODEL

        if self.openai_api_key and self.openai_base_url:
            self.provider = "openai"
        elif self.openai_api_key:
            self.provider = "openai"
            self.openai_base_url = "https://api.openai.com/v1"
        else:
            self.provider = "ollama"

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.provider == "openai" and self.openai_api_key:
            headers["Authorization"] = f"Bearer {self.openai_api_key}"
        return headers

    def is_available(self) -> bool:
        """Return True if an LLM provider appears reachable."""
        try:
            with httpx.Client(timeout=5.0) as client:
                if self.provider == "ollama":
                    resp = client.get(f"{self.base_url}/api/tags")
                else:
                    base = self.openai_base_url or "https://api.openai.com/v1"
                    resp = client.get(f"{base}/models", headers=self._headers())
                return resp.status_code < 500
        except httpx.HTTPError:
            return False

    def generate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 1000,
    ) -> str:
        """Generate text from the configured LLM.

        Falls back to a deterministic stub response when no provider is
        reachable, so the server remains usable without AI credentials.
        """
        try:
            if self.provider == "ollama":
                return self._generate_ollama(
                    prompt, system_prompt, temperature, max_tokens
                )
            return self._generate_openai(
                prompt, system_prompt, temperature, max_tokens
            )
        except AIServiceError:
            raise
        except Exception as exc:  # pragma: no cover - defensive
            logger.error("AI generation failed: %s", exc)
            return self._stub_response(prompt)

    def _generate_ollama(
        self, prompt: str, system_prompt: Optional[str], temperature: float, max_tokens: int
    ) -> str:
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }
        if system_prompt:
            payload["system"] = system_prompt

        with httpx.Client(timeout=120.0) as client:
            response = client.post(f"{self.base_url}/api/generate", json=payload)
            response.raise_for_status()
            data = response.json()
        return data.get("response", "")

    def _generate_openai(
        self, prompt: str, system_prompt: Optional[str], temperature: float, max_tokens: int
    ) -> str:
        base = self.openai_base_url or "https://api.openai.com/v1"
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self.openai_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        with httpx.Client(timeout=120.0) as client:
            response = client.post(
                f"{base}/chat/completions",
                headers=self._headers(),
                json=payload,
            )
            response.raise_for_status()
            data = response.json()
        return data["choices"][0]["message"]["content"]

    def _stub_response(self, prompt: str) -> str:
        """Deterministic fallback when no AI provider is available."""
        lower = prompt.lower()
        if "headline" in lower:
            return "Experienced Software Engineer | Building AI-Powered Products"
        if "about" in lower or "summary" in lower:
            return "Passionate software engineer with experience building scalable AI systems."
        if "cover letter" in lower:
            return "Dear Hiring Manager, I am excited to apply for this position..."
        if "post" in lower:
            return "Excited to share my latest project! #MachineLearning #CareerUpdate"
        if "message" in lower or "outreach" in lower:
            return "Hi [Name], I came across your profile and was impressed by your work..."
        if "improvement" in lower or "analyze" in lower:
            return "Your profile is a good start. Consider adding measurable achievements and a clearer headline."
        if "hashtag" in lower:
            return "#AI #MachineLearning #SoftwareEngineering #Career"
        return "AI response unavailable. Please configure Ollama or OpenAI credentials to generate content."


# System prompt templates for common content-generation tasks.
SYSTEM_PROMPTS = {
    "headline": (
        "You are a professional LinkedIn copywriter. Generate a concise, "
        "impactful professional headline (max 220 characters)."
    ),
    "about": (
        "You are a professional LinkedIn copywriter. Write a compelling "
        "About section in first person, professional tone, 2-4 short paragraphs."
    ),
    "post": (
        "You are a LinkedIn content creator. Write an engaging, professional "
        "LinkedIn post with relevant hashtags. Keep it under 1300 characters."
    ),
    "cover_letter": (
        "You are a professional career coach. Write a tailored, concise cover "
        "letter for a job application. Professional and enthusiastic tone."
    ),
    "connection_message": (
        "You are a professional networking coach. Write a short, personalized "
        "LinkedIn connection request message (under 300 characters)."
    ),
    "improvements": (
        "You are a LinkedIn profile strategist. Analyze the profile and suggest "
        "concrete, actionable improvements."
    ),
    "job_analysis": (
        "You are a technical recruiter. Analyze the job description and extract "
        "key requirements, preferred skills, experience level, and responsibilities."
    ),
    "match_score": (
        "You are a career coach. Compare a resume with a job description and "
        "produce a match score (0-100), matched skills, missing skills, and a summary."
    ),
}
