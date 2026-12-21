"""LinkedIn content creation MCP tools.

Tools:
  - generate_linkedin_post
  - generate_carousel_content
  - generate_professional_article
  - generate_technical_post
  - generate_project_showcase
  - generate_career_update
  - generate_hashtags
  - generate_content_calendar
  - rewrite_post
  - analyze_post_quality

Drafts can be created and edited. Publishing requires an officially
authorized integration with explicit user approval.
"""

from __future__ import annotations

from typing import Any

from services.ai_service import AIService, SYSTEM_PROMPTS

AI = AIService()


def register(mcp, db) -> None:
    """Register all content tools with the FastMCP server."""

    @mcp.tool(
        name="generate_linkedin_post",
        description="Generate a LinkedIn post using AI.",
    )
    def generate_linkedin_post(
        topic: str,
        tone: str = "professional",
        include_hashtags: bool = True,
    ) -> dict[str, Any]:
        context = f"Topic: {topic}\nTone: {tone}\nInclude hashtags: {include_hashtags}\n"
        post = AI.generate(
            "Write a LinkedIn post based on the following context:\n" + context,
            system_prompt=SYSTEM_PROMPTS["post"],
        )
        draft_id = db.save_content_draft(
            {
                "title": topic,
                "content_type": "post",
                "content": post,
                "status": "draft",
            }
        )
        return {
            "success": True,
            "error": None,
            "content": post,
            "draft_id": draft_id,
            "status": "draft",
        }

    @mcp.tool(
        name="generate_carousel_content",
        description="Generate content for a LinkedIn carousel (slide-by-slide).",
    )
    def generate_carousel_content(
        topic: str,
        num_slides: int = 5,
    ) -> dict[str, Any]:
        carousel = AI.generate(
            f"Create a {num_slides}-slide LinkedIn carousel about: {topic}. "
            "For each slide, provide a title and bullet points. Format as:\n"
            "Slide 1: Title - bullets\nSlide 2: Title - bullets\n...",
        )
        draft_id = db.save_content_draft(
            {
                "title": topic,
                "content_type": "carousel",
                "content": carousel,
                "status": "draft",
            }
        )
        return {
            "success": True,
            "error": None,
            "content": carousel,
            "draft_id": draft_id,
            "status": "draft",
        }

    @mcp.tool(
        name="generate_professional_article",
        description="Generate a long-form professional article for LinkedIn.",
    )
    def generate_professional_article(
        topic: str,
        target_audience: str = "professionals",
        word_count: int = 800,
    ) -> dict[str, Any]:
        context = (
            f"Topic: {topic}\n"
            f"Target audience: {target_audience}\n"
            f"Approximate word count: {word_count}\n"
        )
        article = AI.generate(
            "Write a long-form professional LinkedIn article based on the "
            "following context:\n" + context,
        )
        draft_id = db.save_content_draft(
            {
                "title": topic,
                "content_type": "article",
                "content": article,
                "status": "draft",
            }
        )
        return {
            "success": True,
            "error": None,
            "content": article,
            "draft_id": draft_id,
            "status": "draft",
        }

    @mcp.tool(
        name="generate_technical_post",
        description="Generate a technical LinkedIn post about engineering/ML/data topics.",
    )
    def generate_technical_post(
        topic: str,
        tech_stack: str | None = None,
        audience_level: str = "intermediate",
    ) -> dict[str, Any]:
        context = (
            f"Topic: {topic}\n"
            f"Tech stack: {tech_stack or 'unspecified'}\n"
            f"Audience level: {audience_level}\n"
        )
        post = AI.generate(
            "Write a technical LinkedIn post based on the following context:\n"
            + context,
            system_prompt=SYSTEM_PROMPTS["post"],
        )
        draft_id = db.save_content_draft(
            {
                "title": topic,
                "content_type": "technical_post",
                "content": post,
                "status": "draft",
            }
        )
        return {
            "success": True,
            "error": None,
            "content": post,
            "draft_id": draft_id,
            "status": "draft",
        }

    @mcp.tool(
        name="generate_project_showcase",
        description="Generate a LinkedIn post showcasing a project.",
    )
    def generate_project_showcase(
        project_name: str,
        description: str,
        technologies: str | None = None,
        outcomes: str | None = None,
    ) -> dict[str, Any]:
        context = (
            f"Project name: {project_name}\n"
            f"Description: {description}\n"
            f"Technologies: {technologies or 'unspecified'}\n"
            f"Outcomes: {outcomes or 'unspecified'}\n"
        )
        post = AI.generate(
            "Write a LinkedIn post showcasing a project based on the "
            "following context:\n" + context,
            system_prompt=SYSTEM_PROMPTS["post"],
        )
        draft_id = db.save_content_draft(
            {
                "title": project_name,
                "content_type": "project_showcase",
                "content": post,
                "status": "draft",
            }
        )
        return {
            "success": True,
            "error": None,
            "content": post,
            "draft_id": draft_id,
            "status": "draft",
        }

    @mcp.tool(
        name="generate_career_update",
        description="Generate a LinkedIn post announcing a career update.",
    )
    def generate_career_update(
        update_type: str,
        company: str | None = None,
        role: str | None = None,
        details: str | None = None,
    ) -> dict[str, Any]:
        context = (
            f"Update type: {update_type}\n"
            f"Company: {company or 'unspecified'}\n"
            f"Role: {role or 'unspecified'}\n"
            f"Details: {details or 'none'}\n"
        )
        post = AI.generate(
            "Write a LinkedIn post announcing a career update based on the "
            "following context:\n" + context,
            system_prompt=SYSTEM_PROMPTS["post"],
        )
        draft_id = db.save_content_draft(
            {
                "title": f"{update_type} update",
                "content_type": "career_update",
                "content": post,
                "status": "draft",
            }
        )
        return {
            "success": True,
            "error": None,
            "content": post,
            "draft_id": draft_id,
            "status": "draft",
        }

    @mcp.tool(
        name="generate_hashtags",
        description="Generate relevant hashtags for a LinkedIn post.",
    )
    def generate_hashtags(
        topic: str,
        count: int = 5,
    ) -> dict[str, Any]:
        result = AI.generate(
            f"Generate {count} relevant LinkedIn hashtags for the topic: {topic}. "
            "Return them as a space-separated list prefixed with #.",
        )
        hashtags = [h for h in result.split() if h.startswith("#")]
        return {
            "success": True,
            "error": None,
            "hashtags": hashtags[:count],
            "count": len(hashtags[:count]),
        }

    @mcp.tool(
        name="generate_content_calendar",
        description="Generate a weekly LinkedIn content calendar with post ideas.",
    )
    def generate_content_calendar(
        theme: str | None = None,
        posts_per_week: int = 3,
    ) -> dict[str, Any]:
        days = [
            "Monday",
            "Tuesday",
            "Wednesday",
            "Thursday",
            "Friday",
        ][:posts_per_week]
        calendar = []
        for day in days:
            calendar.append(
                {
                    "day": day,
                    "post_type": "text",
                    "topic_idea": f"{theme or 'Professional insight'} - {day}",
                    "status": "planned",
                }
            )
        return {
            "success": True,
            "error": None,
            "calendar": calendar,
            "posts_per_week": posts_per_week,
        }

    @mcp.tool(
        name="rewrite_post",
        description="Rewrite an existing LinkedIn post to improve tone, clarity, or engagement.",
    )
    def rewrite_post(
        original_post: str,
        target_tone: str = "professional",
    ) -> dict[str, Any]:
        context = f"Original post:\n{original_post}\nTarget tone: {target_tone}\n"
        rewritten = AI.generate(
            "Rewrite the following LinkedIn post to improve its tone, clarity, "
            "and engagement while preserving the core message:\n" + context,
            system_prompt=SYSTEM_PROMPTS["post"],
        )
        draft_id = db.save_content_draft(
            {
                "title": "Rewritten post",
                "content_type": "rewritten_post",
                "content": rewritten,
                "status": "draft",
            }
        )
        return {
            "success": True,
            "error": None,
            "content": rewritten,
            "draft_id": draft_id,
            "status": "draft",
        }

    @mcp.tool(
        name="analyze_post_quality",
        description="Analyze a LinkedIn post draft for quality, tone, and engagement potential.",
    )
    def analyze_post_quality(post_text: str) -> dict[str, Any]:
        analysis = AI.generate(
            "Analyze the following LinkedIn post draft. Provide feedback on "
            "quality, tone, length, engagement potential, and suggestions for "
            "improvement:\n" + post_text,
        )
        return {
            "success": True,
            "error": None,
            "analysis": analysis,
            "post_length": len(post_text),
        }

    @mcp.tool(
        name="save_content_calendar",
        description="Persist a weekly content calendar to the local database as "
        "planned drafts (status='planned') so posts are never duplicated and the "
        "calendar survives across sessions.",
    )
    def save_content_calendar(
        theme: str | None = None,
        posts_per_week: int = 3,
        start_day: str = "Monday",
    ) -> dict[str, Any]:
        days = [
            "Monday",
            "Tuesday",
            "Wednesday",
            "Thursday",
            "Friday",
            "Saturday",
            "Sunday",
        ]
        start_idx = days.index(start_day) if start_day in days else 0
        saved = []
        for i in range(posts_per_week):
            day = days[(start_idx + i) % 7]
            topic_idea = f"{theme or 'Professional insight'} - {day}"
            # Avoid duplicating an existing draft with the same title.
            existing = [
                d for d in db.list_content_drafts()
                if d.get("title") == topic_idea and d.get("content_type") == "calendar"
            ]
            if existing:
                continue
            draft_id = db.save_content_draft(
                {
                    "title": topic_idea,
                    "content_type": "calendar",
                    "content": f"Planned post for {day}: {topic_idea}",
                    "status": "planned",
                }
            )
            saved.append({"day": day, "topic_idea": topic_idea, "draft_id": draft_id})
        return {
            "success": True,
            "error": None,
            "theme": theme,
            "posts_per_week": posts_per_week,
            "saved": saved,
            "saved_count": len(saved),
        }

    @mcp.tool(
        name="verify_post_publication",
        description="Verify that a published post record is present in the local "
        "database and report its verification status. Never invent analytics.",
    )
    def verify_post_publication(post_id: int) -> dict[str, Any]:
        posts = db.list_published_posts(limit=1000)
        post = next((p for p in posts if p["id"] == post_id), None)
        if not post:
            return {
                "success": False,
                "error": f"Published post {post_id} not found.",
                "post": None,
            }
        return {
            "success": True,
            "error": None,
            "post": post,
            "verified": bool(post.get("verified")),
            "verification_details": post.get("verification_details"),
            "status": post.get("status"),
            "linkedin_post_urn": post.get("linkedin_post_urn"),
        }

    @mcp.tool(
        name="list_content_drafts",
        description="List saved content drafts from the local database. Optionally "
        "filter by content type and status.",
    )
    def list_content_drafts(
        content_type: str | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        drafts = db.list_content_drafts()
        if content_type:
            drafts = [d for d in drafts if d.get("content_type") == content_type]
        if status:
            drafts = [d for d in drafts if d.get("status") == status]
        drafts = drafts[:limit]
        return {
            "success": True,
            "error": None,
            "count": len(drafts),
            "drafts": drafts,
        }

    @mcp.tool(
        name="save_content_draft",
        description="Save a content draft (post, article, carousel, etc.) to the "
        "local database. Returns the draft id for use in publishing flows.",
    )
    def save_content_draft(
        title: str,
        content_type: str,
        content: str,
        status: str = "draft",
    ) -> dict[str, Any]:
        draft_id = db.save_content_draft(
            {
                "title": title,
                "content_type": content_type,
                "content": content,
                "status": status,
            }
        )
        return {
            "success": True,
            "error": None,
            "draft_id": draft_id,
            "title": title,
            "content_type": content_type,
            "status": status,
            "message": "Draft saved. Use publish_draft to publish after approval.",
        }

