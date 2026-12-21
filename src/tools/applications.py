"""Job application management MCP tools.

Tools:
  - save_job
  - track_job_application
  - update_application_status
  - get_saved_jobs
  - generate_cover_letter
  - generate_job_specific_resume
  - prepare_application_checklist
  - generate_application_followup

Application information is stored in SQLite via the Database layer.
"""

from __future__ import annotations

from typing import Any

from models.applications import (
    ApplicationChecklist,
    ApplicationCreate,
    ApplicationFollowup,
    ApplicationRecord,
    ApplicationStatusUpdate,
    ApplicationUpdateResult,
    CoverLetter,
    JobSpecificResume,
    validate_application_id,
    validate_status,
)
from services.ai_service import AIService, SYSTEM_PROMPTS

AI = AIService()


def register(mcp, db) -> None:
    """Register all application tools with the FastMCP server."""

    @mcp.tool(
        name="save_job",
        description="Save a job posting to the local database for later tracking.",
    )
    def save_job(
        job_title: str,
        company: str,
        location: str | None = None,
        job_url: str | None = None,
        job_urn: str | None = None,
        description: str | None = None,
        experience_level: str | None = None,
        salary_min: int | None = None,
        salary_max: int | None = None,
        is_remote: bool = False,
    ) -> dict[str, Any]:
        job_id = db.save_job(
            {
                "job_title": job_title,
                "company": company,
                "location": location,
                "job_url": job_url,
                "job_urn": job_urn,
                "description": description,
                "experience_level": experience_level,
                "salary_min": salary_min,
                "salary_max": salary_max,
                "is_remote": is_remote,
            }
        )
        return {
            "success": True,
            "error": None,
            "job_id": job_id,
            "message": "Job saved successfully.",
        }

    @mcp.tool(
        name="track_job_application",
        description="Create a new job application record in the local database.",
    )
    def track_job_application(
        job_title: str,
        company: str,
        job_url: str | None = None,
        application_date: str | None = None,
        status: str = "saved",
        contact_name: str | None = None,
        contact_email: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        validate_status(status)
        app = ApplicationCreate(
            job_title=job_title,
            company=company,
            job_url=job_url,
            application_date=application_date,
            status=status,
            contact_name=contact_name,
            contact_email=contact_email,
            notes=notes,
        )
        app_id = db.save_application(app.model_dump())
        return {
            "success": True,
            "error": None,
            "application_id": app_id,
            "message": "Application tracked successfully.",
        }

    @mcp.tool(
        name="update_application_status",
        description="Update the status of an existing job application.",
    )
    def update_application_status(
        application_id: int, status: str
    ) -> dict[str, Any]:
        validate_application_id(application_id)
        validate_status(status)
        updated = db.update_application_status(application_id, status)
        if updated is None:
            return ApplicationUpdateResult(
                success=False,
                message=f"Application {application_id} not found.",
                application_id=application_id,
            ).model_dump()
        return ApplicationUpdateResult(
            success=True,
            message=f"Application {application_id} status updated to '{status}'.",
            application_id=application_id,
        ).model_dump()

    @mcp.tool(
        name="get_saved_jobs",
        description="Retrieve all saved jobs from the local database.",
    )
    def get_saved_jobs() -> dict[str, Any]:
        jobs = db.list_saved_jobs()
        return {
            "success": True,
            "error": None,
            "jobs": jobs,
            "count": len(jobs),
        }

    @mcp.tool(
        name="generate_cover_letter",
        description="Generate a tailored cover letter for a job application using AI.",
    )
    def generate_cover_letter(
        job_title: str,
        company: str,
        job_description: str,
        resume_summary: str | None = None,
    ) -> dict[str, Any]:
        context = (
            f"Job title: {job_title}\n"
            f"Company: {company}\n"
            f"Job description:\n{job_description}\n"
            f"Resume summary: {resume_summary or 'not provided'}\n"
        )
        cover_letter = AI.generate(
            "Write a tailored, professional cover letter based on the following "
            "context:\n" + context,
            system_prompt=SYSTEM_PROMPTS["cover_letter"],
        )
        return CoverLetter(cover_letter=cover_letter).model_dump()

    @mcp.tool(
        name="generate_job_specific_resume",
        description="Generate a resume tailored to a specific job using AI.",
    )
    def generate_job_specific_resume(
        resume_text: str,
        job_description: str,
    ) -> dict[str, Any]:
        context = (
            f"Original resume:\n{resume_text}\n\n"
            f"Job description:\n{job_description}\n"
        )
        tailored = AI.generate(
            "Rewrite and tailor the following resume to better match the job "
            "description. Highlight relevant experience and skills. Return the "
            "tailored resume content:\n" + context,
        )
        return JobSpecificResume(resume_content=tailored).model_dump()

    @mcp.tool(
        name="prepare_application_checklist",
        description="Generate a checklist of items to complete before submitting "
        "a job application.",
    )
    def prepare_application_checklist(
        job_title: str,
        company: str,
        job_description: str | None = None,
    ) -> dict[str, Any]:
        context = (
            f"Job title: {job_title}\n"
            f"Company: {company}\n"
            f"Job description: {job_description or 'not provided'}\n"
        )
        result = AI.generate(
            "Generate a checklist of items to complete before submitting a job "
            "application for the following context. Return one item per line:\n"
            + context,
        )
        checklist = [
            line.strip("- ").strip()
            for line in result.splitlines()
            if line.strip()
        ]
        return ApplicationChecklist(checklist=checklist or [result]).model_dump()

    @mcp.tool(
        name="generate_application_followup",
        description="Generate a follow-up message for a job application.",
    )
    def generate_application_followup(
        job_title: str,
        company: str,
        contact_name: str | None = None,
        days_since_application: int | None = None,
    ) -> dict[str, Any]:
        context = (
            f"Job title: {job_title}\n"
            f"Company: {company}\n"
            f"Contact: {contact_name or 'Hiring Manager'}\n"
            f"Days since application: {days_since_application or 'unspecified'}\n"
        )
        followup = AI.generate(
            "Write a polite, professional follow-up message for a job "
            "application based on the following context:\n" + context,
        )
        return ApplicationFollowup(followup_message=followup).model_dump()

    @mcp.tool(
        name="prepare_application",
        description="Autonomously prepare a complete application for a qualified job: "
        "analyze the job description, match against the resume, identify missing "
        "skills, and generate tailored cover letter, resume, checklist, and "
        "follow-up draft. Never invents qualifications or experience. Does not "
        "submit the application (submission requires human approval).",
    )
    def prepare_application(
        resume_text: str,
        job_title: str,
        company: str,
        job_description: str,
        contact_name: str | None = None,
    ) -> dict[str, Any]:
        analysis = AI.generate(
            "Analyze the following job description and extract key requirements, "
            "preferred skills, experience level, responsibilities:\n"
            + job_description,
            system_prompt=SYSTEM_PROMPTS["job_analysis"],
        )
        match = AI.generate(
            "Compare the following resume with the job description. Produce a "
            "match score (0-100), matched skills, missing skills (skills in the "
            "job NOT in the resume), and a summary. Never invent qualifications.\n\n"
            f"RESUME:\n{resume_text}\n\nJOB DESCRIPTION:\n{job_description}",
            system_prompt=SYSTEM_PROMPTS["match_score"],
        )
        cover_letter = AI.generate(
            "Write a tailored, professional cover letter based on the following "
            "context. Do not invent qualifications or experience:\n"
            f"Job title: {job_title}\nCompany: {company}\nJob description:\n{job_description}\nResume summary: {resume_text[:500]}",
            system_prompt=SYSTEM_PROMPTS["cover_letter"],
        )
        checklist = AI.generate(
            "Generate a checklist of items to complete before submitting this job "
            "application. Return one item per line:\n"
            f"Job title: {job_title}\nCompany: {company}\nJob description: {job_description}",
        )
        checklist_items = [
            line.strip("- ").strip() for line in checklist.splitlines() if line.strip()
        ] or [checklist]
        return {
            "success": True,
            "error": None,
            "job_title": job_title,
            "company": company,
            "job_analysis": analysis,
            "resume_match": match,
            "cover_letter": cover_letter,
            "checklist": checklist_items,
            "submitted": False,
            "message": "Application materials prepared. Submit only after human approval.",
        }
