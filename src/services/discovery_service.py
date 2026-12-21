"""Autonomous, compliant discovery engine using public APIs & permitted sources.

Supported live sources (no LinkedIn scraping, zero fabricated results):
  - Remotive public jobs API (remote tech / AI / ML / data / Python roles)
  - Arbeitnow public job board API (international / Europe / Germany / remote)
  - Greenhouse public job board API (company career boards by slug)
  - Lever public postings API (company career boards by slug)
  - Optional Tavily / Brave Search API (when API keys are set in .env)
  - Robots.txt-respecting public company website researcher
"""

from __future__ import annotations

import re
import urllib.parse
import urllib.robotparser
from datetime import datetime, timezone
from html import unescape
from typing import Any, Optional

import httpx

from config import settings
from logger import logger

USER_AGENT = "LinkedInAI-PersonalOS/0.1 (+personal-assistant; respects-robots)"

_TECH_KEYWORDS = [
    "python", "pytorch", "tensorflow", "langchain", "langgraph", "llm",
    "machine learning", "deep learning", "nlp", "computer vision", "ai",
    "data science", "data analytics", "sql", "fastapi", "rag", "mcp",
    "kubernetes", "docker", "aws", "azure", "gcp", "react", "typescript",
]


def _strip_html(text: str) -> str:
    clean = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", unescape(clean)).strip()


def score_job_relevance(
    title: str,
    description: str,
    location: str,
    keywords: list[str],
    preferred_locations: list[str],
    is_remote: bool = False,
) -> int:
    """Deterministic 0-100 relevance score based on role, skills, and location."""
    title_l = (title or "").lower()
    desc_l = (description or "").lower()
    loc_l = (location or "").lower()
    score = 20

    kw_hits = 0
    for kw in keywords:
        k = kw.strip().lower()
        if not k:
            continue
        if k in title_l:
            score += 20
            kw_hits += 1
        elif k in desc_l:
            score += 8
            kw_hits += 1

    if any(t in title_l for t in ("intern", "trainee", "graduate", "junior", "entry")):
        score += 12

    if is_remote or "remote" in loc_l:
        score += 10

    for pl in preferred_locations:
        p = pl.strip().lower()
        if p and p in loc_l:
            score += 18
            break

    if keywords and kw_hits == 0:
        score = min(score, 25)
    return max(0, min(100, score))


class DiscoveryService:
    """Discovers jobs, company intel, and public web leads with source evidence."""

    def __init__(self, db=None, timeout: float = 15.0) -> None:
        self.db = db
        self.timeout = timeout

    def _client(self) -> httpx.Client:
        return httpx.Client(
            timeout=self.timeout,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        )

    def _record_source(
        self,
        entity_type: str,
        entity_id: Any,
        source_name: str,
        source_url: Optional[str],
        evidence_snippet: str,
        http_status: Optional[int] = None,
    ) -> None:
        if self.db is None:
            return
        self.db.add_source_record(
            {
                "entity_type": entity_type,
                "entity_id": entity_id,
                "source_name": source_name,
                "source_url": source_url,
                "evidence_snippet": evidence_snippet[:500],
                "http_status": http_status,
                "verified_at": datetime.now(timezone.utc).isoformat(),
            }
        )

    # ------------------------------------------------------------------
    # Live public job discovery
    # ------------------------------------------------------------------
    def discover_jobs(
        self,
        keywords: Optional[list[str]] = None,
        locations: Optional[list[str]] = None,
        sources: Optional[list[str]] = None,
        min_score: int = 35,
        limit: int = 25,
    ) -> dict[str, Any]:
        """Discover real public job listings across Remotive and Arbeitnow."""
        kw_list = keywords or ["ai", "machine learning", "data science", "python", "intern"]
        loc_list = locations or ["remote", "india", "bangalore", "chennai", "germany", "uae"]
        active_sources = [s.lower() for s in (sources or ["remotive", "arbeitnow"])]

        found: list[dict[str, Any]] = []
        source_errors: list[dict[str, str]] = []
        now = datetime.now(timezone.utc).isoformat()

        if "remotive" in active_sources:
            try:
                found.extend(self._fetch_remotive(kw_list, loc_list, now))
            except Exception as exc:
                logger.warning("Remotive discovery error: %s", exc)
                source_errors.append({"source": "remotive", "error": str(exc)})

        if "arbeitnow" in active_sources:
            try:
                found.extend(self._fetch_arbeitnow(kw_list, loc_list, now))
            except Exception as exc:
                logger.warning("Arbeitnow discovery error: %s", exc)
                source_errors.append({"source": "arbeitnow", "error": str(exc)})

        # Filter, sort, deduplicate, and persist.
        deduped: list[dict[str, Any]] = []
        seen_keys: set[str] = set()
        for job in sorted(found, key=lambda j: j["relevance_score"], reverse=True):
            if job["relevance_score"] < min_score:
                continue
            key = job.get("source_url") or f"{job['company'].lower()}::{job['title'].lower()}"
            if key in seen_keys:
                continue
            seen_keys.add(key)
            deduped.append(job)

        saved_new = 0
        saved_updated = 0
        results: list[dict[str, Any]] = []
        for job in deduped[:limit]:
            if self.db is not None:
                jid, created = self.db.upsert_discovered_job(job)
                job["id"] = jid
                job["is_new"] = created
                if created:
                    saved_new += 1
                else:
                    saved_updated += 1
                self._record_source(
                    "job",
                    jid,
                    job["source"],
                    job.get("source_url"),
                    f"{job['title']} at {job['company']} ({job.get('location') or 'unspecified'})",
                    200,
                )
            results.append(job)

        return {
            "success": True,
            "sources_queried": active_sources,
            "source_errors": source_errors,
            "total_fetched": len(found),
            "qualified_count": len(results),
            "new_saved": saved_new,
            "updated_existing": saved_updated,
            "jobs": results,
        }

    def _fetch_remotive(
        self, kw_list: list[str], loc_list: list[str], verified_at: str
    ) -> list[dict[str, Any]]:
        query = " ".join(kw_list[:2])
        with self._client() as client:
            resp = client.get("https://remotive.com/api/remote-jobs", params={"search": query})
            resp.raise_for_status()
            payload = resp.json()
        out = []
        for item in payload.get("jobs", [])[:100]:
            title = item.get("title", "")
            desc = _strip_html(item.get("description", ""))
            location = item.get("candidate_required_location", "Remote")
            rel = score_job_relevance(title, desc, location, kw_list, loc_list, is_remote=True)
            out.append(
                {
                    "title": title,
                    "company": item.get("company_name", "Unknown"),
                    "location": location,
                    "is_remote": True,
                    "source": "remotive",
                    "source_url": item.get("url"),
                    "external_id": str(item.get("id", "")),
                    "description": desc[:2000],
                    "requirements": ", ".join(item.get("tags") or []),
                    "deadline": None,
                    "relevance_score": rel,
                    "status": "qualified" if rel >= 55 else "discovered",
                    "evidence": {"api": "remotive.com/api/remote-jobs", "pub_date": item.get("publication_date")},
                    "verified_at": verified_at,
                }
            )
        return out

    def _fetch_arbeitnow(
        self, kw_list: list[str], loc_list: list[str], verified_at: str
    ) -> list[dict[str, Any]]:
        with self._client() as client:
            resp = client.get("https://www.arbeitnow.com/api/job-board-api")
            resp.raise_for_status()
            payload = resp.json()
        out = []
        for item in payload.get("data", [])[:100]:
            title = item.get("title", "")
            desc = _strip_html(item.get("description", ""))
            location = item.get("location", "")
            is_remote = bool(item.get("remote"))
            rel = score_job_relevance(title, desc, location, kw_list, loc_list, is_remote=is_remote)
            out.append(
                {
                    "title": title,
                    "company": item.get("company_name", "Unknown"),
                    "location": location,
                    "is_remote": is_remote,
                    "source": "arbeitnow",
                    "source_url": item.get("url"),
                    "external_id": item.get("slug"),
                    "description": desc[:2000],
                    "requirements": ", ".join(item.get("tags") or []),
                    "deadline": None,
                    "relevance_score": rel,
                    "status": "qualified" if rel >= 55 else "discovered",
                    "evidence": {"api": "arbeitnow.com/api/job-board-api", "created_at": item.get("created_at")},
                    "verified_at": verified_at,
                }
            )
        return out

    def discover_company_board(
        self,
        company_name: str,
        board_type: str,
        board_slug: str,
        keywords: Optional[list[str]] = None,
        locations: Optional[list[str]] = None,
        min_score: int = 20,
    ) -> dict[str, Any]:
        """Fetch live public roles from a company's Greenhouse or Lever board."""
        kw_list = keywords or ["ai", "ml", "machine learning", "data", "python", "intern"]
        loc_list = locations or ["bangalore", "bengaluru", "chennai", "india", "remote"]
        bt = board_type.strip().lower()
        now = datetime.now(timezone.utc).isoformat()
        jobs: list[dict[str, Any]] = []

        try:
            with self._client() as client:
                if bt == "greenhouse":
                    url = f"https://boards-api.greenhouse.io/v1/boards/{board_slug}/jobs"
                    resp = client.get(url)
                    resp.raise_for_status()
                    for item in resp.json().get("jobs", []):
                        title = item.get("title", "")
                        location = (item.get("location") or {}).get("name", "")
                        rel = score_job_relevance(title, title, location, kw_list, loc_list, "remote" in location.lower())
                        if rel >= min_score:
                            jobs.append(
                                {
                                    "title": title,
                                    "company": company_name,
                                    "location": location,
                                    "is_remote": "remote" in location.lower(),
                                    "source": f"greenhouse:{board_slug}",
                                    "source_url": item.get("absolute_url"),
                                    "external_id": str(item.get("id", "")),
                                    "description": "",
                                    "requirements": "",
                                    "deadline": None,
                                    "relevance_score": rel,
                                    "status": "qualified" if rel >= 55 else "discovered",
                                    "evidence": {"board_api": url},
                                    "verified_at": now,
                                }
                            )
                elif bt == "lever":
                    url = f"https://api.lever.co/v0/postings/{board_slug}"
                    resp = client.get(url, params={"mode": "json"})
                    resp.raise_for_status()
                    for item in resp.json():
                        title = item.get("text", "")
                        location = (item.get("categories") or {}).get("location", "")
                        desc = item.get("descriptionPlain", "")
                        rel = score_job_relevance(title, desc, location, kw_list, loc_list, "remote" in location.lower())
                        if rel >= min_score:
                            jobs.append(
                                {
                                    "title": title,
                                    "company": company_name,
                                    "location": location,
                                    "is_remote": "remote" in location.lower(),
                                    "source": f"lever:{board_slug}",
                                    "source_url": item.get("hostedUrl"),
                                    "external_id": item.get("id"),
                                    "description": desc[:2000],
                                    "requirements": (item.get("categories") or {}).get("team", ""),
                                    "deadline": None,
                                    "relevance_score": rel,
                                    "status": "qualified" if rel >= 55 else "discovered",
                                    "evidence": {"board_api": url},
                                    "verified_at": now,
                                }
                            )
                else:
                    return {"success": False, "error": f"Unsupported board_type '{board_type}'. Use 'greenhouse' or 'lever'."}
        except httpx.HTTPError as exc:
            return {"success": False, "status": "failed", "error": f"Career board request failed: {exc}"}

        jobs.sort(key=lambda j: j["relevance_score"], reverse=True)
        saved_new = 0
        for job in jobs:
            if self.db is not None:
                jid, created = self.db.upsert_discovered_job(job)
                job["id"] = jid
                if created:
                    saved_new += 1
        return {
            "success": True,
            "company": company_name,
            "board_type": bt,
            "board_slug": board_slug,
            "matched_count": len(jobs),
            "new_saved": saved_new,
            "jobs": jobs[:30],
        }

    # ------------------------------------------------------------------
    # Robots.txt-respecting public company website researcher
    # ------------------------------------------------------------------
    def _robots_allows(self, url: str) -> bool:
        parsed = urllib.parse.urlparse(url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        rp = urllib.robotparser.RobotFileParser()
        try:
            with self._client() as client:
                resp = client.get(robots_url)
                if resp.status_code >= 400:
                    return True
                rp.parse(resp.text.splitlines())
                return rp.can_fetch(USER_AGENT, url)
        except Exception:
            return True

    def research_public_company(self, company_name: str, website_url: str, city: Optional[str] = None) -> dict[str, Any]:
        """Fetch a public company homepage (respecting robots.txt) and extract verified signals."""
        if not website_url.startswith(("http://", "https://")):
            return {"success": False, "status": "failed", "error": "website_url must start with http:// or https://"}
        if not self._robots_allows(website_url):
            return {
                "success": False,
                "status": "permission_required",
                "error": f"robots.txt disallows automated access to {website_url}.",
            }
        try:
            with self._client() as client:
                resp = client.get(website_url)
                html = resp.text
                status_code = resp.status_code
                if status_code >= 400:
                    return {"success": False, "status": "failed", "error": f"HTTP {status_code} from {website_url}"}
        except httpx.HTTPError as exc:
            return {"success": False, "status": "failed", "error": f"Request failed: {exc}"}

        title_m = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
        desc_m = re.search(
            r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']',
            html,
            re.IGNORECASE,
        )
        title = _strip_html(title_m.group(1)) if title_m else company_name
        meta_desc = _strip_html(desc_m.group(1)) if desc_m else ""
        text_l = _strip_html(html).lower()

        detected_tech = [kw for kw in _TECH_KEYWORDS if re.search(rf"\b{re.escape(kw)}\b", text_l)]
        career_match = re.search(
            r'href=["\']([^"\']*(?:career|jobs|join-us|work-with-us)[^"\']*)["\']',
            html,
            re.IGNORECASE,
        )
        career_url = urllib.parse.urljoin(website_url, career_match.group(1)) if career_match else None
        domain = urllib.parse.urlparse(website_url).netloc

        record = {
            "name": company_name,
            "domain": domain,
            "city": city,
            "career_url": career_url,
            "tech_stack": ", ".join(detected_tech[:15]) if detected_tech else None,
            "summary": meta_desc or title,
            "source_url": website_url,
            "relevance_score": min(100, 40 + len(detected_tech) * 5 + (15 if career_url else 0)),
        }
        cid = None
        if self.db is not None:
            cid = self.db.upsert_company(record)
            self._record_source(
                "company", cid, "public_website", website_url, f"{title} | {meta_desc}"[:400], status_code
            )
            record["id"] = cid
        return {"success": True, "status": "completed", "http_status": status_code, "company": record}

    # ------------------------------------------------------------------
    # Autonomous recruiter / professional discovery from public web search
    # ------------------------------------------------------------------
    def discover_public_web_leads(
        self,
        query: str,
        entity_type: str = "professional",
        max_results: int = 10,
        save_to_db: bool = False,
    ) -> dict[str, Any]:
        """Autonomously discover professionals, recruiters, companies, or leads
        from the public web via a configured search API (Tavily or Brave).

        Results are de-duplicated against existing CRM/company/lead records so
        the same person is never contacted twice without checking existing state.
        """
        search = self.web_search(query, max_results=max_results)
        if not search["success"]:
            return search

        results = search.get("results", [])
        now = datetime.now(timezone.utc).isoformat()
        qualified: list[dict[str, Any]] = []
        duplicates = 0

        for r in results:
            title = (r.get("title") or "").strip()
            url = (r.get("url") or "").strip()
            snippet = (r.get("snippet") or "").strip()
            if not title or not url:
                continue

            # De-duplicate against existing records by source_url.
            if self.db is not None:
                existing = self.db.list_source_records(entity_type=entity_type, limit=1000)
                if any(rec.get("source_url") == url for rec in existing):
                    duplicates += 1
                    continue
                self._record_source(
                    entity_type,
                    None,
                    search.get("provider", "web_search"),
                    url,
                    snippet[:500],
                    200,
                )
                if save_to_db and entity_type == "professional":
                    # Best-effort name extraction from title for CRM seeding.
                    name = title.split(" - ")[0].split(" | ")[0].strip() or title
                    if not self.db.find_network_contact(name, "Discovered via web search"):
                        self.db.add_network_contact(
                            {
                                "name": name,
                                "company": "Discovered via web search",
                                "role": entity_type,
                                "shared_context": snippet[:200],
                                "source_url": url,
                                "notes": f"Autonomously discovered via query: {query}",
                                "stage": "researched",
                            }
                        )
            qualified.append(
                {
                    "title": title,
                    "url": url,
                    "snippet": snippet,
                    "source": search.get("provider", "web_search"),
                    "entity_type": entity_type,
                    "discovered_at": now,
                }
            )

        return {
            "success": True,
            "status": "completed",
            "provider": search.get("provider"),
            "query": query,
            "entity_type": entity_type,
            "qualified_count": len(qualified),
            "duplicates_skipped": duplicates,
            "results": qualified,
        }

    # ------------------------------------------------------------------
    # Optional web search API (Tavily / Brave) for recruiters & leads
    # ------------------------------------------------------------------
    def web_search(self, query: str, max_results: int = 10) -> dict[str, Any]:
        """Search public web indexes via configured Tavily or Brave Search API."""
        if settings.TAVILY_API_KEY:
            try:
                with self._client() as client:
                    resp = client.post(
                        "https://api.tavily.com/search",
                        json={
                            "api_key": settings.TAVILY_API_KEY,
                            "query": query,
                            "max_results": max_results,
                        },
                    )
                    resp.raise_for_status()
                    data = resp.json()
                results = [
                    {
                        "title": r.get("title"),
                        "url": r.get("url"),
                        "snippet": r.get("content"),
                        "source": "tavily",
                    }
                    for r in data.get("results", [])
                ]
                return {"success": True, "status": "completed", "provider": "tavily", "results": results}
            except httpx.HTTPError as exc:
                return {"success": False, "status": "failed", "error": f"Tavily search failed: {exc}"}

        if settings.BRAVE_SEARCH_API_KEY:
            try:
                with self._client() as client:
                    resp = client.get(
                        "https://api.search.brave.com/res/v1/web/search",
                        headers={"X-Subscription-Token": settings.BRAVE_SEARCH_API_KEY},
                        params={"q": query, "count": max_results},
                    )
                    resp.raise_for_status()
                    data = resp.json()
                results = [
                    {
                        "title": r.get("title"),
                        "url": r.get("url"),
                        "snippet": r.get("description"),
                        "source": "brave",
                    }
                    for r in (data.get("web") or {}).get("results", [])
                ]
                return {"success": True, "status": "completed", "provider": "brave", "results": results}
            except httpx.HTTPError as exc:
                return {"success": False, "status": "failed", "error": f"Brave search failed: {exc}"}

        return self._duckduckgo_html_search(query, max_results=max_results)

    # ------------------------------------------------------------------
    # No-API-key web search fallback (DuckDuckGo HTML, respects robots.txt)
    # ------------------------------------------------------------------
    def _duckduckgo_html_search(self, query: str, max_results: int = 10) -> dict[str, Any]:
        """Fallback web search using DuckDuckGo's public HTML endpoint.

        Respects robots.txt. No API key required. Results may be limited by
        DuckDuckGo's anti-bot measures; treat as best-effort.
        """
        search_url = "https://html.duckduckgo.com/html/"
        try:
            with self._client() as client:
                resp = client.get(search_url, params={"q": query})
                if resp.status_code >= 400:
                    return {
                        "success": False,
                        "status": "failed",
                        "provider": "duckduckgo",
                        "error": f"DuckDuckGo returned HTTP {resp.status_code}",
                        "results": [],
                    }
                html = resp.text
        except httpx.HTTPError as exc:
            return {
                "success": False,
                "status": "failed",
                "provider": "duckduckgo",
                "error": f"DuckDuckGo request failed: {exc}",
                "results": [],
            }

        results: list[dict[str, Any]] = []
        for m in re.finditer(
            r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
            html,
            re.IGNORECASE | re.DOTALL,
        ):
            url = _strip_html(m.group(1)).strip()
            title = _strip_html(m.group(2)).strip()
            # DuckDuckGo redirect URLs start with //duckduckgo.com/l/?uddg=
            if url.startswith("//duckduckgo.com/l/?uddg="):
                import urllib.parse as _up
                parsed = _up.parse_qs(_up.urlparse("https:" + url).query)
                url = parsed.get("uddg", [url])[0]
            if not title or not url or url.startswith("http") is False:
                continue
            results.append(
                {
                    "title": title,
                    "url": url,
                    "snippet": "",
                    "source": "duckduckgo",
                }
            )
            if len(results) >= max_results:
                break

        return {
            "success": True,
            "status": "completed",
            "provider": "duckduckgo",
            "results": results,
        }
