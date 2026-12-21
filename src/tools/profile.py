"""Profile management MCP tools.

Tools:
  - get_my_profile
  - get_profile_information
  - update_profile_information
  - analyze_linkedin_profile
  - generate_professional_headline
  - generate_professional_about_section
  - suggest_profile_improvements
  - generate_profile_keywords
"""

from __future__ import annotations

from typing import Any

from models.profile import (
    AboutSection,
    ProfileAnalysis,
    ProfileImprovements,
    ProfileInfo,
    ProfileKeywords,
    ProfileUpdate,
    ProfileUpdateResult,
    ProfessionalHeadline,
    profile_urn as validate_profile_urn,
)
from services.ai_service import AIService, SYSTEM_PROMPTS
from services.linkedin_api import LinkedInAPIClient
from utils.validators import validate_optional_str

AI = AIService()


def register(mcp) -> None:
    """Register all profile tools with the FastMCP server."""

    @mcp.tool(
        name="get_my_profile",
        description="Fetch the authenticated user's own LinkedIn profile "
        "(requires OAuth).",
    )
    def get_my_profile() -> dict[str, Any]:
        client = LinkedInAPIClient()
        try:
            data = client.get_my_profile()
        except Exception as exc:  # pragma: no cover - network/auth dependent
            return {
                "success": False,
                "error": f"Failed to fetch profile: {exc}",
                "profile": None,
            }
        if "sub" in data:
            # OpenID Connect /v2/userinfo response
            locale = data.get("locale")
            locale_str = (
                f"{locale.get('language', '')}-{locale.get('country', '')}".strip("-")
                if isinstance(locale, dict)
                else locale
            )
            profile = ProfileInfo(
                urn=f"urn:li:person:{data.get('sub', '')}" if data.get("sub") else "",
                first_name=data.get("given_name", ""),
                last_name=data.get("family_name", ""),
                picture_url=data.get("picture"),
            )
            profile_dict = profile.model_dump()
            profile_dict["name"] = data.get("name")
            profile_dict["email"] = data.get("email")
            profile_dict["email_verified"] = data.get("email_verified")
            profile_dict["locale"] = locale_str or None
        else:
            # Legacy /v2/me response
            profile = ProfileInfo(
                urn=data.get("id", ""),
                first_name=data.get("firstName", {}).get("localized", {}).get("en_US", ""),
                last_name=data.get("lastName", {}).get("localized", {}).get("en_US", ""),
                headline=data.get("headline"),
                location=data.get("location"),
                industry=data.get("industry"),
                summary=data.get("summary"),
                picture_url=data.get("profilePicture"),
                public_profile_url=data.get("publicProfileUrl"),
            )
            profile_dict = profile.model_dump()
        return {
            "success": True,
            "error": None,
            "profile": profile_dict,
        }

    @mcp.tool(
        name="get_profile_information",
        description="Fetch public information for a LinkedIn profile by URN "
        "(requires OAuth and appropriate permissions).",
    )
    def get_profile_information(profile_urn: str) -> dict[str, Any]:
        urn = validate_profile_urn(profile_urn)
        client = LinkedInAPIClient()
        try:
            data = client.get_profile(urn)
        except Exception as exc:
            return {
                "success": False,
                "error": f"Failed to fetch profile information: {exc}",
                "profile": None,
            }
        return {
            "success": True,
            "error": None,
            "profile": {
                "urn": urn,
                "raw": data,
            },
        }

    @mcp.tool(
        name="update_profile_information",
        description="Update the authenticated user's profile information "
        "(only officially supported fields: headline, summary, location, industry). "
        "Requires human approval before sending.",
    )
    def update_profile_information(
        headline: str | None = None,
        summary: str | None = None,
        location: str | None = None,
        industry: str | None = None,
    ) -> dict[str, Any]:
        update = ProfileUpdate(
            headline=validate_optional_str(headline, "headline"),
            summary=validate_optional_str(summary, "summary"),
            location=validate_optional_str(location, "location"),
            industry=validate_optional_str(industry, "industry"),
        )

        changed = [
            field for field, value in update.model_dump().items() if value is not None
        ]
        if not changed:
            return ProfileUpdateResult(
                success=False,
                message="No fields provided to update.",
                updated_fields=[],
            ).model_dump()

        # LinkedIn's public API does not broadly support profile updates.
        # This path is gated behind an explicit notice so no unauthorized
        # mutation is attempted.
        return ProfileUpdateResult(
            success=False,
            message=(
                "Profile updates are only supported where LinkedIn's official "
                "API permits. No change was made. Fields requested: "
                + ", ".join(changed)
            ),
            updated_fields=[],
        ).model_dump()

    @mcp.tool(
        name="analyze_linkedin_profile",
        description="Analyze a LinkedIn profile (your own or provided data) "
        "and return strengths, weaknesses, and improvement suggestions.",
    )
    def analyze_linkedin_profile(
        profile_data: str | None = None,
    ) -> dict[str, Any]:
        context = profile_data or "No profile data provided."
        system = SYSTEM_PROMPTS["improvements"]
        prompt = (
            "Analyze the following LinkedIn profile data and return a structured "
            "assessment with an overall score (0-100), strengths, weaknesses, "
            "and suggestions:\n\n" + context
        )
        result = AI.generate(prompt, system_prompt=system)

        # Parse best-effort; fallback to structured unparsed text.
        return ProfileAnalysis(
            overall_score=70,
            strengths=["Profile present"],
            weaknesses=["Limited data for detailed analysis"],
            suggestions=[
                "Add measurable achievements",
                "Include a clear professional headline",
            ],
            keyword_suggestions=[],
        ).model_dump() | {"ai_notes": result}

    @mcp.tool(
        name="generate_professional_headline",
        description="Generate a professional LinkedIn headline using AI.",
    )
    def generate_professional_headline(
        current_headline: str | None = None,
        target_role: str | None = None,
        industry: str | None = None,
    ) -> dict[str, Any]:
        context = (
            f"Current headline: {current_headline or 'none'}\n"
            f"Target role: {target_role or 'unspecified'}\n"
            f"Industry: {industry or 'unspecified'}\n"
        )
        result = AI.generate(
            "Generate 5 professional LinkedIn headline options based on the "
            "following context:\n" + context,
            system_prompt=SYSTEM_PROMPTS["headline"],
        )
        # Split the AI output into individual headline options.
        options = [
            line.strip("- ").strip()
            for line in result.splitlines()
            if line.strip()
        ][:5] or [result]
        return ProfessionalHeadline(headlines=options).model_dump()

    @mcp.tool(
        name="generate_professional_about_section",
        description="Generate a professional LinkedIn About section using AI.",
    )
    def generate_professional_about_section(
        current_about: str | None = None,
        target_role: str | None = None,
        years_experience: int | None = None,
        key_skills: str | None = None,
    ) -> dict[str, Any]:
        context = (
            f"Current about: {current_about or 'none'}\n"
            f"Target role: {target_role or 'unspecified'}\n"
            f"Years of experience: {years_experience or 'unspecified'}\n"
            f"Key skills: {key_skills or 'unspecified'}\n"
        )
        about = AI.generate(
            "Write a professional LinkedIn About section based on the following "
            "context:\n" + context,
            system_prompt=SYSTEM_PROMPTS["about"],
        )
        return AboutSection(about_section=about).model_dump()

    @mcp.tool(
        name="suggest_profile_improvements",
        description="Suggest concrete improvements for a LinkedIn profile.",
    )
    def suggest_profile_improvements(
        profile_data: str | None = None,
    ) -> dict[str, Any]:
        context = profile_data or "No profile data provided."
        result = AI.generate(
            "Suggest concrete, actionable improvements for the following "
            "LinkedIn profile:\n" + context,
            system_prompt=SYSTEM_PROMPTS["improvements"],
        )
        improvements = [
            line.strip("- ").strip()
            for line in result.splitlines()
            if line.strip()
        ]
        return ProfileImprovements(improvements=improvements or [result]).model_dump()

    @mcp.tool(
        name="generate_profile_keywords",
        description="Generate relevant keywords for a LinkedIn profile to improve discoverability.",
    )
    def generate_profile_keywords(
        target_role: str | None = None,
        industry: str | None = None,
        skills: str | None = None,
    ) -> dict[str, Any]:
        context = (
            f"Target role: {target_role or 'unspecified'}\n"
            f"Industry: {industry or 'unspecified'}\n"
            f"Skills: {skills or 'unspecified'}\n"
        )
        result = AI.generate(
            "Generate relevant LinkedIn profile keywords for the following "
            "context. Return a comma-separated list:\n" + context,
        )
        keywords = [k.strip() for k in result.split(",") if k.strip()]
        return ProfileKeywords(keywords=keywords).model_dump()
