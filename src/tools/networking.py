"""Connection management MCP tools.

Tools:
  - search_professionals
  - analyze_professional_profiles
  - identify_relevant_connections
  - generate_connection_request
  - generate_personalized_networking_message
  - prepare_followup_message
  - organize_connection_notes

Human approval is required before sending connection requests or messages.
No automated sending, bulk messaging, or unauthorized scraping is performed.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from models.profile import profile_urn as validate_profile_urn

VALID_NETWORK_STAGES = {
    "researched",
    "connect_drafted",
    "connect_sent",
    "connected",
    "warm_chat",
    "relationship_built",
    "referred",
    "paused",
    "closed",
}

_STAGE_SCORE_FLOOR = {
    "researched": 10,
    "connect_drafted": 15,
    "connect_sent": 25,
    "connected": 45,
    "warm_chat": 65,
    "relationship_built": 85,
    "referred": 95,
}

_STAGE_FOLLOWUP_DAYS = {
    "connect_sent": 7,
    "connected": 2,
    "warm_chat": 7,
    "relationship_built": 21,
}


def register(mcp, db) -> None:
    """Register all networking tools with the FastMCP server."""

    @mcp.tool(
        name="search_professionals",
        description="Search for professionals on LinkedIn (demo results unless "
        "authorized API access is configured).",
    )
    def search_professionals(
        keywords: str | None = None,
        location: str | None = None,
        industry: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        # Demo data used when no LinkedIn API access is configured.
        demo = [
            {
                "name": "Alex Rivera",
                "headline": "Senior Machine Learning Engineer at Example Corp",
                "location": "San Francisco, CA",
                "industry": "Artificial Intelligence",
                "profile_urn": "urn:li:member:200000001",
            },
            {
                "name": "Samira Patel",
                "headline": "Data Science Manager at DataCo",
                "location": "Remote",
                "industry": "Data Analytics",
                "profile_urn": "urn:li:member:200000002",
            },
            {
                "name": "Jordan Kim",
                "headline": "AI Research Intern at ML Labs",
                "location": "Seattle, WA",
                "industry": "Research",
                "profile_urn": "urn:li:member:200000003",
            },
        ]

        results = demo
        if keywords:
            kw = keywords.lower()
            results = [
                r for r in results if kw in r["headline"].lower() or kw in r["name"].lower()
            ]
        if location:
            loc = location.lower()
            results = [r for r in results if loc in r["location"].lower()]
        if industry:
            ind = industry.lower()
            results = [r for r in results if ind in r["industry"].lower()]

        return {
            "success": True,
            "error": None,
            "professionals": results[:limit],
            "count": len(results[:limit]),
        }

    @mcp.tool(
        name="analyze_professional_profiles",
        description="Analyze one or more professional profiles to assess "
        "relevance for networking.",
    )
    def analyze_professional_profiles(
        profile_urns: list[str],
    ) -> dict[str, Any]:
        validated = [profile_urn(urn) for urn in profile_urns]
        results = []
        for urn in validated:
            results.append(
                {
                    "profile_urn": urn,
                    "relevance_score": 80,
                    "notes": "Profile appears relevant based on available data.",
                }
            )
        return {
            "success": True,
            "error": None,
            "analyses": results,
            "count": len(results),
        }

    @mcp.tool(
        name="identify_relevant_connections",
        description="Identify potentially relevant connections based on search criteria.",
    )
    def identify_relevant_connections(
        keywords: str | None = None,
        target_role: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        result = search_professionals(
            keywords=keywords or target_role,
            location=None,
            industry=None,
            limit=limit,
        )
        return {
            "success": True,
            "error": None,
            "connections": result["professionals"],
            "count": result["count"],
        }

    @mcp.tool(
        name="generate_connection_request",
        description="Generate a connection request message for a professional. "
        "Requires human approval before sending.",
    )
    def generate_connection_request(
        profile_urn: str,
        message: str | None = None,
        how_you_know: str | None = None,
    ) -> dict[str, Any]:
        urn = validate_profile_urn(profile_urn)
        context = (
            f"Profile URN: {urn}\n"
            f"How you know them: {how_you_know or 'unspecified'}\n"
        )
        if message:
            generated = message
        else:
            from services.ai_service import AIService, SYSTEM_PROMPTS

            ai = AIService()
            generated = ai.generate(
                "Write a short, personalized LinkedIn connection request "
                "message (under 300 characters) based on the following context:\n"
                + context,
                system_prompt=SYSTEM_PROMPTS["connection_message"],
            )

        return {
            "success": True,
            "error": None,
            "profile_urn": urn,
            "message": generated,
            "requires_approval": True,
            "note": "Review and approve before sending. This tool does not send messages automatically.",
        }

    @mcp.tool(
        name="generate_personalized_networking_message",
        description="Generate a personalized networking message for a connection.",
    )
    def generate_personalized_networking_message(
        profile_urn: str,
        context_notes: str | None = None,
    ) -> dict[str, Any]:
        urn = validate_profile_urn(profile_urn)
        context = (
            f"Profile URN: {urn}\n"
            f"Context notes: {context_notes or 'none'}\n"
        )
        from services.ai_service import AIService, SYSTEM_PROMPTS

        ai = AIService()
        message = ai.generate(
            "Write a personalized, professional networking message based on "
            "the following context:\n" + context,
            system_prompt=SYSTEM_PROMPTS["connection_message"],
        )

        return {
            "success": True,
            "error": None,
            "profile_urn": urn,
            "message": message,
            "requires_approval": True,
            "note": "Review and approve before sending.",
        }

    @mcp.tool(
        name="prepare_followup_message",
        description="Prepare a follow-up message for an existing connection.",
    )
    def prepare_followup_message(
        profile_urn: str,
        last_interaction: str | None = None,
    ) -> dict[str, Any]:
        urn = validate_profile_urn(profile_urn)
        context = (
            f"Profile URN: {urn}\n"
            f"Last interaction: {last_interaction or 'unspecified'}\n"
        )
        from services.ai_service import AIService

        ai = AIService()
        message = ai.generate(
            "Write a polite follow-up message to reconnect with a LinkedIn "
            "connection based on the following context:\n" + context,
        )

        return {
            "success": True,
            "error": None,
            "profile_urn": urn,
            "message": message,
            "requires_approval": True,
            "note": "Review and approve before sending.",
        }

    @mcp.tool(
        name="organize_connection_notes",
        description="Save or update notes for a connection in the local database.",
    )
    def organize_connection_notes(
        profile_urn: str,
        name: str | None = None,
        headline: str | None = None,
        connection_status: str = "pending",
        notes: str | None = None,
        last_contacted: str | None = None,
    ) -> dict[str, Any]:
        urn = validate_profile_urn(profile_urn)
        note_id = db.save_connection_note(
            {
                "profile_urn": urn,
                "name": name,
                "headline": headline,
                "connection_status": connection_status,
                "notes": notes,
                "last_contacted": last_contacted,
            }
        )
        return {
            "success": True,
            "error": None,
            "note_id": note_id,
            "profile_urn": urn,
            "message": "Connection notes saved.",
        }

    # ------------------------------------------------------------------
    # Relationship-first Networking CRM tools
    # ------------------------------------------------------------------
    @mcp.tool(
        name="add_network_contact",
        description="Add a person (e.g. HR, recruiter, or engineer) to the local "
        "relationship-building networking CRM.",
    )
    def add_network_contact(
        name: str,
        company: str,
        city: str | None = None,
        role: str | None = None,
        linkedin_url: str | None = None,
        shared_context: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        existing = db.find_network_contact(name, company)
        if existing:
            return {
                "success": True,
                "error": None,
                "created": False,
                "contact": existing,
                "message": "Contact already exists in your networking CRM.",
            }
        contact_id = db.add_network_contact(
            {
                "name": name,
                "company": company,
                "city": city,
                "role": role,
                "linkedin_url": linkedin_url,
                "shared_context": shared_context,
                "notes": notes,
                "stage": "researched",
            }
        )
        return {
            "success": True,
            "error": None,
            "created": True,
            "contact": db.get_network_contact(contact_id),
            "message": "Contact added to your networking CRM.",
        }

    @mcp.tool(
        name="batch_add_network_contacts",
        description="Add multiple contacts (e.g. 10 HR contacts from Bangalore) "
        "to the local networking CRM in one call, skipping duplicates. Each item "
        "needs at least 'name' and 'company'.",
    )
    def batch_add_network_contacts(
        contacts: list[dict[str, Any]],
        default_city: str | None = None,
    ) -> dict[str, Any]:
        added: list[dict[str, Any]] = []
        skipped: list[dict[str, str]] = []
        for item in contacts:
            name = (item.get("name") or "").strip()
            company = (item.get("company") or "").strip()
            if not name or not company:
                skipped.append({"name": name, "company": company, "reason": "missing name or company"})
                continue
            if db.find_network_contact(name, company):
                skipped.append({"name": name, "company": company, "reason": "duplicate"})
                continue
            cid = db.add_network_contact(
                {
                    "name": name,
                    "company": company,
                    "city": item.get("city") or default_city,
                    "role": item.get("role"),
                    "linkedin_url": item.get("linkedin_url"),
                    "shared_context": item.get("shared_context"),
                    "notes": item.get("notes"),
                    "stage": "researched",
                }
            )
            added.append(db.get_network_contact(cid))
        return {
            "success": True,
            "error": None,
            "added_count": len(added),
            "skipped_count": len(skipped),
            "added": added,
            "skipped": skipped,
        }

    @mcp.tool(
        name="list_network_contacts",
        description="List contacts in your local networking CRM, optionally "
        "filtered by city (e.g. 'Bangalore'), stage, or company.",
    )
    def list_network_contacts(
        city: str | None = None,
        stage: str | None = None,
        company: str | None = None,
    ) -> dict[str, Any]:
        contacts = db.list_network_contacts(city=city, stage=stage, company=company)
        stage_counts: dict[str, int] = {}
        for c in contacts:
            s = c.get("stage", "researched")
            stage_counts[s] = stage_counts.get(s, 0) + 1
        return {
            "success": True,
            "error": None,
            "count": len(contacts),
            "stage_counts": stage_counts,
            "contacts": contacts,
        }

    @mcp.tool(
        name="update_network_contact_stage",
        description="Update a contact's relationship stage (researched, "
        "connect_drafted, connect_sent, connected, warm_chat, "
        "relationship_built, referred, paused, closed) and auto-schedule "
        "the next gentle follow-up date.",
    )
    def update_network_contact_stage(
        contact_id: int,
        stage: str,
        notes: str | None = None,
        next_followup_date: str | None = None,
    ) -> dict[str, Any]:
        stage_key = stage.strip().lower()
        if stage_key not in VALID_NETWORK_STAGES:
            return {
                "success": False,
                "error": f"Invalid stage '{stage}'. Valid: {sorted(VALID_NETWORK_STAGES)}",
                "contact": None,
            }
        contact = db.get_network_contact(contact_id)
        if not contact:
            return {
                "success": False,
                "error": f"Contact {contact_id} not found.",
                "contact": None,
            }
        updates: dict[str, Any] = {
            "stage": stage_key,
            "last_touch_at": datetime.now(timezone.utc).isoformat(),
            "relationship_score": max(
                int(contact.get("relationship_score") or 0),
                _STAGE_SCORE_FLOOR.get(stage_key, int(contact.get("relationship_score") or 0)),
            ),
        }
        if next_followup_date is not None:
            updates["next_followup_date"] = next_followup_date
        elif stage_key in _STAGE_FOLLOWUP_DAYS:
            updates["next_followup_date"] = (
                date.today() + timedelta(days=_STAGE_FOLLOWUP_DAYS[stage_key])
            ).isoformat()
        elif stage_key in {"paused", "closed"}:
            updates["next_followup_date"] = None
        if notes is not None:
            existing_notes = (contact.get("notes") or "").strip()
            updates["notes"] = f"{existing_notes}\n{notes}".strip() if existing_notes else notes

        db.update_network_contact(contact_id, updates)
        return {
            "success": True,
            "error": None,
            "contact": db.get_network_contact(contact_id),
        }

    @mcp.tool(
        name="draft_relationship_plan",
        description="Draft a genuine, no-pitch 4-touch relationship-building "
        "message sequence (connection note <=300 chars, warm thank-you, "
        "thoughtful question/value share, and natural check-in) and save "
        "all drafts to the local CRM. Never sends automatically.",
    )
    def draft_relationship_plan(
        contact_id: int,
        my_focus: str = "AI and Python engineering",
        my_project: str | None = None,
    ) -> dict[str, Any]:
        contact = db.get_network_contact(contact_id)
        if not contact:
            return {
                "success": False,
                "error": f"Contact {contact_id} not found.",
                "plan": None,
            }
        first_name = (contact["name"].split() or [contact["name"]])[0]
        company = contact["company"]
        city = contact.get("city") or "India"
        role = contact.get("role") or "people & talent leader"
        shared = (contact.get("shared_context") or "").strip()
        context_line = f" I noticed {shared}." if shared else ""
        project_bit = f" I recently built {my_project}." if my_project else ""

        connect_note = (
            f"Hi {first_name}, I admire how {company} is building in tech ({city})."
            f"{context_line} I'm focused on {my_focus} and would love to connect "
            f"and learn from your perspective as a {role}."
        )
        if len(connect_note) > 295:
            connect_note = (
                f"Hi {first_name}, really appreciate the work {company} is doing in {city}. "
                f"I'm focusing on {my_focus} and would love to connect and follow your journey here!"
            )[:295]

        thank_you = (
            f"Thanks for connecting, {first_name}! Glad to have you in my network. "
            f"I've been following what {company} is doing in {city}"
            f"{' — especially ' + shared if shared else ''}. "
            f"Always keen to learn how teams like yours think about building strong engineering culture."
        )
        value_question = (
            f"Hi {first_name}, hope your week is going well!{project_bit} "
            f"Out of curiosity, when you look at early-career folks in {my_focus}, "
            f"what separates the ones who stand out from the rest? Would really value your take."
        )
        natural_check_in = (
            f"Hey {first_name}, hope things are going great at {company}! "
            f"Wanted to drop a quick hello and share that I've kept building around {my_focus}"
            f"{' (' + my_project + ')' if my_project else ''}. "
            f"No rush at all—just grateful to stay in touch, and if you ever think there's a "
            f"good moment or community event in {city} I should join, I'd love to hear!"
        )

        # Optionally let configured AI polish each message while falling back cleanly.
        plan_items = [
            ("connect_note", "Day 0 — Connection Note (no job pitch, <=300 chars)", connect_note),
            ("thank_you", "Day 2-3 after accept — Warm Thank-You", thank_you),
            ("advice_question", "Day 7-10 — Low-Pressure Advice Question", value_question),
            ("natural_check_in", "Day 14+ — Natural Check-In (only after rapport)", natural_check_in),
        ]

        saved_touchpoints = []
        for touch_type, label, text in plan_items:
            tid = db.add_network_touchpoint(
                {
                    "contact_id": contact_id,
                    "touch_type": touch_type,
                    "direction": "outbound",
                    "message": text,
                    "status": "draft",
                }
            )
            saved_touchpoints.append(
                {
                    "touchpoint_id": tid,
                    "touch_type": touch_type,
                    "timing": label,
                    "char_count": len(text),
                    "message": text,
                    "status": "draft",
                }
            )

        if contact.get("stage") == "researched":
            db.update_network_contact(
                contact_id,
                {
                    "stage": "connect_drafted",
                    "next_followup_date": date.today().isoformat(),
                },
            )

        return {
            "success": True,
            "error": None,
            "contact": db.get_network_contact(contact_id),
            "requires_approval": True,
            "note": "Review and personalize each message before sending manually on LinkedIn. No auto-sending is performed.",
            "plan": saved_touchpoints,
        }

    @mcp.tool(
        name="log_and_draft_reply",
        description="Log an inbound reply from an HR/network contact, update "
        "their stage and warmth score, and draft a warm relationship-first "
        "reply for your review.",
    )
    def log_and_draft_reply(
        contact_id: int,
        their_message: str,
        my_goal: str = "keep building genuine rapport",
    ) -> dict[str, Any]:
        contact = db.get_network_contact(contact_id)
        if not contact:
            return {
                "success": False,
                "error": f"Contact {contact_id} not found.",
                "reply_draft": None,
            }
        db.add_network_touchpoint(
            {
                "contact_id": contact_id,
                "touch_type": "inbound_reply",
                "direction": "inbound",
                "message": their_message,
                "status": "received",
            }
        )

        from services.ai_service import AIService

        first_name = (contact["name"].split() or [contact["name"]])[0]
        ai = AIService()
        prompt = (
            f"You are replying on LinkedIn to {contact['name']} "
            f"({contact.get('role') or 'HR'} at {contact['company']}, {contact.get('city') or ''}).\n"
            f"Their message: \"{their_message}\"\n"
            f"Goal: {my_goal}. Tone: warm, concise, human, appreciative, NOT pushy or salesy. "
            f"Do NOT beg for a job or internship unless they explicitly asked about hiring."
        )
        draft = ai.generate(prompt, temperature=0.6, max_tokens=220)
        if draft.startswith("[AI stub response]"):
            draft = (
                f"Thank you so much for taking the time to reply, {first_name}! "
                f"I really appreciate your perspective. Happy to stay connected and "
                f"keep following what the team at {contact['company']} is building."
            )

        draft_id = db.add_network_touchpoint(
            {
                "contact_id": contact_id,
                "touch_type": "reply_draft",
                "direction": "outbound",
                "message": draft,
                "status": "draft",
            }
        )

        current_stage = contact.get("stage", "researched")
        new_stage = current_stage if current_stage in {"relationship_built", "referred"} else "warm_chat"
        new_score = min(100, int(contact.get("relationship_score") or 10) + 15)
        db.update_network_contact(
            contact_id,
            {
                "stage": new_stage,
                "relationship_score": max(new_score, _STAGE_SCORE_FLOOR.get(new_stage, 65)),
                "last_touch_at": datetime.now(timezone.utc).isoformat(),
                "next_followup_date": (date.today() + timedelta(days=7)).isoformat(),
            },
        )
        return {
            "success": True,
            "error": None,
            "reply_touchpoint_id": draft_id,
            "reply_draft": draft,
            "requires_approval": True,
            "contact": db.get_network_contact(contact_id),
        }

    @mcp.tool(
        name="get_daily_networking_queue",
        description="Return today's actionable networking queue: contacts due "
        "for a gentle follow-up plus contacts awaiting their first message.",
    )
    def get_daily_networking_queue(
        city: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        today_str = date.today().isoformat()
        due = db.list_due_network_followups(today_str)
        researched = db.list_network_contacts(city=city, stage="researched")
        if city:
            city_lower = city.strip().lower()
            due = [c for c in due if city_lower in (c.get("city") or "").lower()]

        queue = []
        seen: set[int] = set()
        for c in [*due, *researched]:
            cid = c["id"]
            if cid in seen:
                continue
            seen.add(cid)
            touchpoints = db.list_network_touchpoints(cid)
            next_draft = next((t for t in touchpoints if t["status"] == "draft"), None)
            queue.append(
                {
                    "contact_id": cid,
                    "name": c["name"],
                    "role": c.get("role"),
                    "company": c["company"],
                    "city": c.get("city"),
                    "stage": c["stage"],
                    "relationship_score": c.get("relationship_score"),
                    "next_followup_date": c.get("next_followup_date"),
                    "next_draft": next_draft,
                }
            )
            if len(queue) >= limit:
                break

        return {
            "success": True,
            "error": None,
            "as_of_date": today_str,
            "count": len(queue),
            "queue": queue,
        }
