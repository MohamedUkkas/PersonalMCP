"""Checks for web addresses that Claude may open."""

from __future__ import annotations

import ipaddress
import socket
import urllib.parse

# LinkedIn bans automated use of its site, and that can cost the user the account.
LINKEDIN_HOSTS = ("linkedin.com", "lnkd.in", "licdn.com")


def is_linkedin(host: str) -> bool:
    host = host.lower().rstrip(".")
    return any(host == h or host.endswith("." + h) for h in LINKEDIN_HOSTS)


def _is_public_ip(value: str) -> bool:
    return ipaddress.ip_address(value.split("%")[0]).is_global


def why_blocked(url: str, resolve: bool = True) -> str | None:
    """Return the reason a URL may not be opened, or None if it is fine."""
    try:
        parts = urllib.parse.urlsplit(url)
        host = (parts.hostname or "").lower().rstrip(".")
    except ValueError:
        return "That is not a valid web address."
    if parts.scheme not in {"http", "https"} or not host:
        return "Only http and https web addresses can be opened."
    if is_linkedin(host):
        return (
            "LinkedIn is blocked here on purpose. It bans automated use of its site, "
            "and that could cost the user their account."
        )
    private = "Addresses on this computer or the home network are blocked."
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".lan")):
        return private
    try:
        return None if _is_public_ip(host) else private
    except ValueError:
        pass  # A name, not a number.
    if not resolve:
        return None
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except OSError:
        return None  # The browser reports unknown names itself.
    return None if all(_is_public_ip(a) for a in addresses) else private
