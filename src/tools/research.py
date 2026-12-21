"""Company and recruiter research MCP tools.

Tools:
  - research_company
  - analyze_company_culture
  - identify_recruitment_requirements
  - prepare_recruiter_outreach
  - generate_company_specific_application_strategy

Uses public, authorized information sources only.
"""

from __future__ import annotations

from typing import Any

from services.ai_service import AIService

AI = AIService()


def register(mcp) -> None:
    """Register all research tools with the FastMCP server."""

    @mcp.tool(
        name="research_company",
        description="Research a company using publicly available information.",
    )
    def research_company(company_name: str) -> dict[str, Any]:
        result = AI.generate(
            f"Research the company '{company_name}'. Provide a summary of what "
            "the company does, its industry, size (if known), and notable "
            "products or services. Use only general knowledge.",
        )
        return {
            "success": True,
            "error": None,
            "company": company_name,
            "research": result,
            "note": "Based on general knowledge; verify with official sources.",
        }

    @mcp.tool(
        name="analyze_company_culture",
        description="Analyze a company's culture based on publicly available signals.",
    )
    def analyze_company_culture(company_name: str) -> dict[str, Any]:
        result = AI.generate(
            f"Analyze the company culture of '{company_name}' based on publicly "
            "available signals (mission, values, work environment). Be clear "
            "that this is speculative and based on general knowledge.",
        )
        return {
            "success": True,
            "error": None,
            "company": company_name,
            "culture_analysis": result,
            "note": "Speculative; verify via employee reviews and official sources.",
        }

    @mcp.tool(
        name="identify_recruitment_requirements",
        description="Identify common recruitment requirements for a role at a company.",
    )
    def identify_recruitment_requirements(
        company_name: str,
        role_title: str,
    ) -> dict[str, Any]:
        result = AI.generate(
            f"Identify typical recruitment requirements for the role '{role_title}' "
            f"at '{company_name}'. Include skills, experience, and interview "
            "focus areas. Frame as general guidance.",
        )
        return {
            "success": True,
            "error": None,
            "company": company_name,
            "role": role_title,
            "requirements": result,
            "note": "General guidance; check the company's job postings for specifics.",
        }

    @mcp.tool(
        name="prepare_recruiter_outreach",
        description="Prepare a personalized outreach message to a recruiter.",
    )
    def prepare_recruiter_outreach(
        recruiter_name: str | None = None,
        company_name: str | None = None,
        role_title: str | None = None,
        background: str | None = None,
    ) -> dict[str, Any]:
        context = (
            f"Recruiter: {recruiter_name or 'Recruiter'}\n"
            f"Company: {company_name or 'unspecified'}\n"
            f"Role: {role_title or 'unspecified'}\n"
            f"Your background: {background or 'unspecified'}\n"
        )
        message = AI.generate(
            "Write a concise, professional LinkedIn outreach message to a "
            "recruiter based on the following context:\n" + context,
        )
        return {
            "success": True,
            "error": None,
            "message": message,
            "requires_approval": True,
            "note": "Review and approve before sending.",
        }

    @mcp.tool(
        name="generate_company_specific_application_strategy",
        description="Generate a tailored application strategy for a specific company.",
    )
    def generate_company_specific_application_strategy(
        company_name: str,
        role_title: str,
        background: str | None = None,
    ) -> dict[str, Any]:
        context = (
            f"Company: {company_name}\n"
            f"Role: {role_title}\n"
            f"Your background: {background or 'unspecified'}\n"
        )
        strategy = AI.generate(
            "Generate a tailored application strategy for applying to the given "
            "role at the given company. Include resume tailoring, cover letter "
            "focus, networking suggestions, and interview prep:\n" + context,
        )
        return {
            "success": True,
            "error": None,
            "company": company_name,
            "role": role_title,
            "strategy": strategy,
        }
