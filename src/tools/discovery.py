"""Autonomous discovery MCP tools for professionals, recruiters, companies,
and job opportunities using public, authorized sources only.

Tools:
  - discover_public_web_leads
  - discover_recruiters
  - discover_companies
  - search_public_web
  - save_discovered_professional
  - list_source_records

All discovery relies on authorized APIs (Remotive, Arbeitnow, Greenhouse,
Lever, Tavily/Brave search when configured) and robots.txt-respecting public
website fetching. No scraping of restricted LinkedIn content is performed.
"""

from __future__ import annotations

from typing import Any

from services.discovery_service import DiscoveryService

DISCOVERY = DiscoveryService()


def register(mcp, db=None) -> None:
    """Register all autonomous discovery tools with the FastMCP server."""

    @mcp.tool(
        name="discover_public_web_leads",
        description="Autonomously discover professionals, recruiters, companies, "
        "or leads from the public web via a configured search API (Tavily or "
        "Brave). Results are de-duplicated against existing CRM records.",
    )
    def discover_public_web_leads(
        query: str,
        entity_type: str = "professional",
        max_results: int = 10,
        save_to_db: bool = False,
    ) -> dict[str, Any]:
        svc = DiscoveryService(db=db) if db is not None else DISCOVERY
        return svc.discover_public_web_leads(
            query=query,
            entity_type=entity_type,
            max_results=max_results,
            save_to_db=save_to_db,
        )

    @mcp.tool(
        name="discover_recruiters",
        description="Autonomously discover AI/ML/data/engineering recruiters and "
        "hiring managers in target locations via public web search. Optionally "
        "saves qualified results to the local networking CRM.",
    )
    def discover_recruiters(
        location: str,
        keywords: str | None = None,
        max_results: int = 15,
        save_to_db: bool = True,
    ) -> dict[str, Any]:
        kw = keywords or "AI machine learning data engineering recruiter hiring manager"
        query = f"site:linkedin.com/in {kw} recruiter {location}"
        svc = DiscoveryService(db=db) if db is not None else DISCOVERY
        return svc.discover_public_web_leads(
            query=query,
            entity_type="recruiter",
            max_results=max_results,
            save_to_db=save_to_db,
        )

    @mcp.tool(
        name="discover_companies",
        description="Autonomously discover technology companies and startups in a "
        "location via public web search, with optional public website research "
        "and CRM/company record creation.",
    )
    def discover_companies(
        location: str,
        focus: str | None = None,
        max_results: int = 15,
        research_websites: bool = False,
    ) -> dict[str, Any]:
        kw = focus or "AI startup technology company"
        query = f"{kw} {location} careers hiring"
        svc = DiscoveryService(db=db) if db is not None else DISCOVERY
        result = svc.discover_public_web_leads(
            query=query,
            entity_type="company",
            max_results=max_results,
            save_to_db=False,
        )
        if not result["success"]:
            return result

        companies = []
        for item in result["results"]:
            title = item["title"]
            url = item["url"]
            record = {
                "entity_type": item,
                "title": title,
                "url": url,
                "snippet": item.get("snippet", ""),
            }
            if research_websites and db is not None:
                research = svc.research_public_company(title, url, city=location)
                record["research"] = research
                if research.get("success"):
                    companies.append(research["company"])
            else:
                companies.append(record)

        return {
            "success": True,
            "status": "completed",
            "query": query,
            "qualified_count": len(companies),
            "companies": companies,
        }

    @mcp.tool(
        name="search_public_web",
        description="Run a public web search via a configured Tavily or Brave Search "
        "API key. Returns raw results with URLs and snippets for evidence.",
    )
    def search_public_web(query: str, max_results: int = 10) -> dict[str, Any]:
        svc = DiscoveryService(db=db) if db is not None else DISCOVERY
        return svc.web_search(query=query, max_results=max_results)

    @mcp.tool(
        name="save_discovered_professional",
        description="Save a discovered professional/recruiter to the local networking "
        "CRM, skipping duplicates by name + company. Stage is set to 'researched'.",
    )
    def save_discovered_professional(
        name: str,
        company: str,
        city: str | None = None,
        role: str | None = None,
        linkedin_url: str | None = None,
        shared_context: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        svc = DiscoveryService(db=db) if db is not None else DISCOVERY
        if db is None:
            return {
                "success": False,
                "status": "failed",
                "error": "Database handle required to save professionals.",
            }
        existing = db.find_network_contact(name, company)
        if existing:
            return {
                "success": True,
                "status": "completed",
                "created": False,
                "contact": existing,
                "message": "Professional already in CRM (duplicate skipped).",
            }
        contact_id = db.add_network_contact(
            {
                "name": name.strip(),
                "company": company.strip(),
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
            "status": "completed",
            "created": True,
            "contact": db.get_network_contact(contact_id),
            "message": "Professional saved to networking CRM.",
        }

    @mcp.tool(
        name="list_source_records",
        description="List source evidence records (discovery provenance) for jobs, "
        "companies, professionals, or leads.",
    )
    def list_source_records(
        entity_type: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        svc = DiscoveryService(db=db) if db is not None else DISCOVERY
        if db is None:
            return {
                "success": False,
                "status": "failed",
                "error": "Database handle required to list source records.",
            }
        records = db.list_source_records(entity_type=entity_type, limit=limit)
        return {
            "success": True,
            "status": "completed",
            "entity_type": entity_type,
            "count": len(records),
            "records": records,
        }
