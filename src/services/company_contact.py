"""Finds shared contact addresses that a company publishes on its own website.

Only role mailboxes such as careers@ are returned. Addresses that look like they
belong to one person are left out.
"""

from __future__ import annotations

import re
import urllib.parse
from html import unescape
from typing import Any

import httpx

from net import why_blocked
from services.discovery_service import DiscoveryService

MAX_PAGES = 6
MAX_REDIRECTS = 4
_ROLE_RE = re.compile(
    r"^(careers?|jobs?|hr|hiring|recruit(ing|ment|er|ers)?|talent(acquisition)?|people|internships?|interns?|campus|"
    r"resumes?|cv|apply|applications?|contact(us)?|info|hello|hi|team|office|enquir(y|ies)|inquir(y|ies)|support)"
    r"([._-]?(india|in|us|uk|global|team|hr|jobs|careers))?$"
)
_HIRING_RE = re.compile(r"career|job|hr|hiring|recruit|talent|people|intern|campus|resume|cv|appl")
_EMAIL_RE = re.compile(r"\b([A-Za-z0-9][A-Za-z0-9._%+-]{0,63})@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})\b")
_PAGE_RE = re.compile(r'href=["\']([^"\'#]*(?:career|job|contact|join|about|hiring)[^"\'#]*)["\']', re.I)


def _site(host: str) -> str:
    return host.lower().removeprefix("www.")


def _get(client: httpx.Client, url: str) -> httpx.Response | None:
    """Fetch a page. Every redirect is checked too."""
    for _ in range(MAX_REDIRECTS):
        if why_blocked(url):
            return None
        response = client.get(url, follow_redirects=False)
        if not response.is_redirect:
            return response
        url = urllib.parse.urljoin(url, response.headers.get("location", ""))
    return None


def find_company_contact(website_url: str, discovery: DiscoveryService | None = None) -> dict[str, Any]:
    discovery = discovery or DiscoveryService()
    start = website_url.strip() if "://" in website_url else f"https://{website_url.strip()}"
    blocked = why_blocked(start)
    if blocked:
        return {"success": False, "message": blocked}
    root = urllib.parse.urlsplit(start)
    queue = [start] + [f"{root.scheme}://{root.netloc}/{p}" for p in ("careers", "contact", "jobs", "contact-us")]
    seen: set[str] = set()
    found: dict[str, str] = {}
    problem = "The website could not be reached."
    with discovery._client() as client:
        while queue and len(seen) < MAX_PAGES:
            url = queue.pop(0)
            if url.rstrip("/") in seen:
                continue
            seen.add(url.rstrip("/"))
            if not discovery._robots_allows(url):
                problem = "The website asks programs not to read these pages."
                continue
            try:
                response = _get(client, url)
            except httpx.HTTPError:
                continue
            if response is None or response.status_code >= 400:
                continue
            problem = ""
            html = unescape(response.text[:2_000_000])
            site = _site(response.url.host)
            for local, domain in _EMAIL_RE.findall(urllib.parse.unquote(html)):
                domain = domain.lower()
                if _ROLE_RE.match(local.lower()) and (domain == site or site.endswith("." + domain)):
                    found.setdefault(f"{local.lower()}@{domain}", str(response.url))
            links = []
            for href in _PAGE_RE.findall(html):
                link = urllib.parse.urljoin(str(response.url), href)
                if _site(urllib.parse.urlsplit(link).hostname or "") == site:
                    links.append(link)
            queue = links[:4] + queue
    if problem:
        return {"success": False, "message": problem}
    contacts = [
        {"email": e, "found_on": u, "for_hiring": bool(_HIRING_RE.search(e.split("@")[0]))}
        for e, u in found.items()
    ]
    contacts.sort(key=lambda c: not c["for_hiring"])
    return {
        "success": True,
        "contacts": contacts,
        "message": None if contacts else "This website shows no shared email address. Use its application form instead.",
    }
