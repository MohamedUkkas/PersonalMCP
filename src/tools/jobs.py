"""Job discovery MCP tools.

Tools:
  - search_jobs
  - filter_jobs_by_location
  - filter_jobs_by_experience
  - filter_jobs_by_salary
  - find_ai_internships
  - find_machine_learning_internships
  - find_data_science_jobs
  - find_remote_jobs
  - analyze_job_description
  - match_resume_with_job
  - calculate_job_match_score

Listings come from public job boards. No listing is ever invented.
No scraping of restricted LinkedIn content is performed.
"""

from __future__ import annotations

import re
from typing import Any

from models.jobs import JobAnalysis, JobListing, JobMatchResult
from services.ai_service import AIService, SYSTEM_PROMPTS
from services.discovery_service import DiscoveryService

AI = AIService()


def _live_jobs(
    keywords: list[str], locations: list[str] | None = None
) -> tuple[list[dict[str, Any]], str | None]:
    """Fetch real listings from public job boards. Returns (jobs, error)."""
    found = DiscoveryService().discover_jobs(
        keywords=keywords, locations=locations or ["remote", "india"], min_score=26, limit=100
    )
    jobs = [
        JobListing(
            title=j["title"],
            company=j["company"],
            location=j.get("location"),
            description=(j.get("description") or "")[:600],
            is_remote=j.get("is_remote"),
            job_url=j.get("source_url"),
            source=j["source"],
            salary_currency=None,
        ).model_dump()
        for j in found["jobs"]
    ]
    error = None
    if found["source_errors"] and not found["total_fetched"]:
        error = "The job boards could not be reached: " + ", ".join(
            e["source"] for e in found["source_errors"]
        )
    return jobs, error


def _result(jobs: list[dict[str, Any]], error: str | None, limit: int) -> dict[str, Any]:
    jobs = jobs[:limit]
    return {"success": error is None, "error": error, "jobs": jobs, "count": len(jobs)}


NO_AI_MODEL = "No AI model is reachable, so no score was made. Compare the two texts directly."


def _read_score(text: str) -> int | None:
    """Read a 0-100 score from the AI answer. None when there is no real answer."""
    if text.startswith("[AI stub response]"):
        return None
    found = (
        re.search(r"\b(\d{1,3})\s*(?:/\s*100|%)", text)
        or re.search(r"score\D{0,20}(\d{1,3})\b", text, re.IGNORECASE)
        or re.fullmatch(r"\s*(\d{1,3})\W*", text)
    )
    score = int(found.group(1)) if found else None
    return score if score is not None and score <= 100 else None


def register(mcp) -> None:
    """Register all job discovery tools with the FastMCP server."""

    @mcp.tool(
        name="search_jobs",
        description="Search live job listings on public job boards (Remotive, Arbeitnow). "
        "LinkedIn does not offer its job search to apps like this one.",
    )
    def search_jobs(
        keywords: str | None = None,
        location: str | None = None,
        experience_level: str | None = None,
        remote_only: bool = False,
        limit: int = 10,
    ) -> dict[str, Any]:
        jobs, error = _live_jobs([keywords or "software"], [location] if location else None)
        if location:
            jobs = [j for j in jobs if location.lower() in (j["location"] or "").lower()]
        if remote_only:
            jobs = [j for j in jobs if j["is_remote"]]
        result = _result(jobs, error, limit)
        if experience_level:
            result["note"] = "The job boards do not state an experience level, so it was not filtered."
        return result

    @mcp.tool(
        name="filter_jobs_by_location",
        description="Filter a list of jobs by location.",
    )
    def filter_jobs_by_location(
        jobs: list[dict[str, Any]],
        location: str,
    ) -> dict[str, Any]:
        location_lower = location.lower()
        matched = [
            job for job in jobs if location_lower in str(job.get("location", "")).lower()
        ]
        return {"success": True, "error": None, "jobs": matched, "count": len(matched)}

    @mcp.tool(
        name="filter_jobs_by_experience",
        description="Filter a list of jobs by experience level.",
    )
    def filter_jobs_by_experience(
        jobs: list[dict[str, Any]],
        experience_level: str,
    ) -> dict[str, Any]:
        level_lower = experience_level.lower()
        matched = [
            job for job in jobs if str(job.get("experience_level", "")).lower() == level_lower
        ]
        return {"success": True, "error": None, "jobs": matched, "count": len(matched)}

    @mcp.tool(
        name="filter_jobs_by_salary",
        description="Filter a list of jobs by minimum salary.",
    )
    def filter_jobs_by_salary(
        jobs: list[dict[str, Any]],
        min_salary: int,
    ) -> dict[str, Any]:
        matched = [job for job in jobs if (job.get("salary_min") or 0) >= min_salary]
        return {"success": True, "error": None, "jobs": matched, "count": len(matched)}

    def find_internships(keywords: list[str], limit: int) -> dict[str, Any]:
        jobs, error = _live_jobs(keywords)
        interns = [
            j for j in jobs if re.search(r"\b(intern|internship|trainee)\b", (j["title"] or "").lower())
        ]
        return _result(interns, error, limit)

    @mcp.tool(
        name="find_ai_internships",
        description="Find live AI internships on public job boards.",
    )
    def find_ai_internships(limit: int = 10) -> dict[str, Any]:
        return find_internships(["ai", "machine learning"], limit)

    @mcp.tool(
        name="find_machine_learning_internships",
        description="Find live machine learning internships on public job boards.",
    )
    def find_machine_learning_internships(limit: int = 10) -> dict[str, Any]:
        return find_internships(["machine learning"], limit)

    @mcp.tool(
        name="find_data_science_jobs",
        description="Find live data science jobs on public job boards.",
    )
    def find_data_science_jobs(limit: int = 10) -> dict[str, Any]:
        jobs, error = _live_jobs(["data science", "data scientist"])
        return _result([j for j in jobs if "data" in (j["title"] or "").lower()], error, limit)

    @mcp.tool(
        name="find_remote_jobs",
        description="Find live remote tech jobs on public job boards.",
    )
    def find_remote_jobs(limit: int = 10) -> dict[str, Any]:
        jobs, error = _live_jobs(["software", "python"])
        return _result([j for j in jobs if j["is_remote"]], error, limit)

    @mcp.tool(
        name="analyze_job_description",
        description="Analyze a job description and extract key requirements, "
        "skills, and experience level.",
    )
    def analyze_job_description(job_description: str) -> dict[str, Any]:
        result = AI.generate(
            "Analyze the following job description and extract key requirements, "
            "preferred skills, experience level, responsibilities, and culture "
            "indicators:\n" + job_description,
            system_prompt=SYSTEM_PROMPTS["job_analysis"],
        )
        return JobAnalysis(
            key_requirements=[],
            preferred_skills=[],
            experience_level=None,
            responsibilities=[],
            company_culture_indicators=[],
        ).model_dump() | {"ai_notes": result}

    @mcp.tool(
        name="match_resume_with_job",
        description="Compare a resume with a job description and produce a "
        "match assessment.",
    )
    def match_resume_with_job(resume_text: str, job_description: str) -> dict[str, Any]:
        result = AI.generate(
            "Compare the following resume with the job description. Provide a "
            "match score (0-100), matched skills, missing skills, and a summary.\n\n"
            f"RESUME:\n{resume_text}\n\nJOB DESCRIPTION:\n{job_description}",
            system_prompt=SYSTEM_PROMPTS["match_score"],
        )
        return JobMatchResult(
            match_score=_read_score(result),
            matched_skills=[],
            missing_skills=[],
            summary=NO_AI_MODEL if result.startswith("[AI stub response]") else result,
        ).model_dump()

    @mcp.tool(
        name="calculate_job_match_score",
        description="Calculate a numeric match score (0-100) between a resume "
        "and a job description.",
    )
    def calculate_job_match_score(resume_text: str, job_description: str) -> dict[str, Any]:
        result = AI.generate(
            "Calculate a numeric match score (0-100) between the resume and job "
            "description. Return only the number:\n\n"
            f"RESUME:\n{resume_text}\n\nJOB DESCRIPTION:\n{job_description}",
            system_prompt=SYSTEM_PROMPTS["match_score"],
        )
        score = _read_score(result)
        error = None
        if score is None:
            error = NO_AI_MODEL if result.startswith("[AI stub response]") else "The AI model did not return a score."
        return {
            "success": score is not None,
            "error": error,
            "match_score": score,
        }
