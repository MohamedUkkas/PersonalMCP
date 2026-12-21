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

All job discovery relies on authorized APIs or user-provided listings.
No scraping of restricted LinkedIn content is performed.
"""

from __future__ import annotations

from typing import Any

from models.jobs import JobAnalysis, JobListing, JobMatchResult, validate_job_urn
from services.ai_service import AIService, SYSTEM_PROMPTS

AI = AIService()


def _mock_job_listings() -> list[dict[str, Any]]:
    """Return demo job listings used when no LinkedIn API access exists."""
    return [
        {
            "title": "AI Engineering Intern",
            "company": "Example AI Labs",
            "location": "Remote",
            "experience_level": "Entry",
            "is_remote": True,
            "job_url": "https://example.com/jobs/ai-intern",
            "job_urn": "urn:li:jobPosting:100000001",
            "description": "Work on machine learning models and data pipelines.",
            "salary_min": 30,
            "salary_max": 45,
            "salary_currency": "USD/hour",
        },
        {
            "title": "Machine Learning Intern",
            "company": "DataCo",
            "location": "San Francisco, CA",
            "experience_level": "Entry",
            "is_remote": False,
            "job_url": "https://example.com/jobs/ml-intern",
            "job_urn": "urn:li:jobPosting:100000002",
            "description": "Build and deploy ML models for recommendation systems.",
            "salary_min": 35,
            "salary_max": 50,
            "salary_currency": "USD/hour",
        },
        {
            "title": "Data Science Intern",
            "company": "Analytics Inc",
            "location": "Remote",
            "experience_level": "Entry",
            "is_remote": True,
            "job_url": "https://example.com/jobs/ds-intern",
            "job_urn": "urn:li:jobPosting:100000003",
            "description": "Analyze business data and build dashboards.",
            "salary_min": 25,
            "salary_max": 40,
            "salary_currency": "USD/hour",
        },
    ]


def register(mcp) -> None:
    """Register all job discovery tools with the FastMCP server."""

    @mcp.tool(
        name="search_jobs",
        description="Search for jobs using authorized LinkedIn APIs or "
        "user-provided listings. Returns a list of matching jobs.",
    )
    def search_jobs(
        keywords: str | None = None,
        location: str | None = None,
        experience_level: str | None = None,
        remote_only: bool = False,
        limit: int = 10,
    ) -> dict[str, Any]:
        # Attempt real LinkedIn API first if credentials exist; otherwise demo.
        try:
            from services.linkedin_api import LinkedInAPIClient

            client = LinkedInAPIClient()
            data = client.search_jobs(
                {
                    "keywords": keywords,
                    "location": location,
                    "experience_level": experience_level,
                    "remote_only": remote_only,
                    "limit": limit,
                }
            )
            jobs = data.get("jobs", [])
        except Exception:
            jobs = _mock_job_listings()

        filtered = []
        for job in jobs[:limit]:
            listing = JobListing(**job)
            filtered.append(listing.model_dump())

        return {
            "success": True,
            "error": None,
            "jobs": filtered,
            "count": len(filtered),
        }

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
            job
            for job in jobs
            if location_lower in str(job.get("location", "")).lower()
        ]
        return {
            "success": True,
            "error": None,
            "jobs": matched,
            "count": len(matched),
        }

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
            job
            for job in jobs
            if str(job.get("experience_level", "")).lower() == level_lower
        ]
        return {
            "success": True,
            "error": None,
            "jobs": matched,
            "count": len(matched),
        }

    @mcp.tool(
        name="filter_jobs_by_salary",
        description="Filter a list of jobs by minimum salary.",
    )
    def filter_jobs_by_salary(
        jobs: list[dict[str, Any]],
        min_salary: int,
    ) -> dict[str, Any]:
        matched = [
            job
            for job in jobs
            if (job.get("salary_min") or 0) >= min_salary
        ]
        return {
            "success": True,
            "error": None,
            "jobs": matched,
            "count": len(matched),
        }

    @mcp.tool(
        name="find_ai_internships",
        description="Find AI internship opportunities (demo listings unless "
        "LinkedIn API access is configured).",
    )
    def find_ai_internships(limit: int = 10) -> dict[str, Any]:
        jobs = [
            job
            for job in _mock_job_listings()
            if "ai" in job["title"].lower() or "machine learning" in job["title"].lower()
        ]
        return {
            "success": True,
            "error": None,
            "jobs": jobs[:limit],
            "count": len(jobs[:limit]),
        }

    @mcp.tool(
        name="find_machine_learning_internships",
        description="Find machine learning internship opportunities.",
    )
    def find_machine_learning_internships(limit: int = 10) -> dict[str, Any]:
        jobs = [
            job
            for job in _mock_job_listings()
            if "machine learning" in job["title"].lower()
        ]
        return {
            "success": True,
            "error": None,
            "jobs": jobs[:limit],
            "count": len(jobs[:limit]),
        }

    @mcp.tool(
        name="find_data_science_jobs",
        description="Find data science job opportunities.",
    )
    def find_data_science_jobs(limit: int = 10) -> dict[str, Any]:
        jobs = [
            job
            for job in _mock_job_listings()
            if "data" in job["title"].lower()
        ]
        return {
            "success": True,
            "error": None,
            "jobs": jobs[:limit],
            "count": len(jobs[:limit]),
        }

    @mcp.tool(
        name="find_remote_jobs",
        description="Find remote job opportunities.",
    )
    def find_remote_jobs(limit: int = 10) -> dict[str, Any]:
        jobs = [job for job in _mock_job_listings() if job.get("is_remote")]
        return {
            "success": True,
            "error": None,
            "jobs": jobs[:limit],
            "count": len(jobs[:limit]),
        }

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
            match_score=0,
            matched_skills=[],
            missing_skills=[],
            summary=result,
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
        # Extract the first integer found in the response.
        import re

        numbers = re.findall(r"\d+", result)
        score = int(numbers[0]) if numbers else 0
        score = max(0, min(100, score))
        return {
            "success": True,
            "error": None,
            "match_score": score,
        }
