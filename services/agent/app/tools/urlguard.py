"""Server-side request forgery (SSRF) guard for read_page (TECH_SPEC §6.2).

Two rules, both enforced in code:
1. The agent may only read URLs that a search in this run returned (the allow-list).
2. Every URL fetched, including each redirect hop, must use http(s) and resolve only to public addresses.

Known limit: the address is checked before httpx connects, and httpx resolves the name again.
A DNS-rebinding attacker could change the answer in between. Pinning the checked IP is a Phase 7 hardening item.
"""
import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from app.tools.urls import canonicalize

Resolver = Callable[[str], Awaitable[list[str]]]


class BlockedURL(Exception):
    """The URL must not be fetched (a security decision). The message says why, in words safe to show the user."""


class HostNotFound(Exception):
    """The host doesn't resolve. Not a security decision: the page simply can't be reached."""


async def resolve_host(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return sorted({info[4][0] for info in infos})


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])        # drop an IPv6 zone id
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


class UrlGuard:
    def __init__(self, resolver: Resolver = resolve_host):
        self._resolver = resolver
        self._allowed: set[str] = set()

    def allow(self, url: str) -> None:
        """Called by web_search for every result URL."""
        self._allowed.add(canonicalize(url))

    def is_allowed(self, url: str) -> bool:
        return canonicalize(url) in self._allowed

    async def check_allowed(self, url: str) -> None:
        """For the URL the agent asked to read."""
        if not self.is_allowed(url):
            raise BlockedURL("not returned by a search in this run")
        await self.check_destination(url)

    async def check_destination(self, url: str) -> None:
        """For every URL actually fetched, including redirect targets."""
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            raise BlockedURL(f"scheme {parts.scheme or '(none)'} is not allowed")
        if not parts.hostname:
            raise BlockedURL("no host in URL")
        try:
            addresses = await self._resolver(parts.hostname)
        except OSError as error:
            raise HostNotFound("host not found") from error
        if not addresses:
            raise HostNotFound("host not found")
        if not all(is_public(address) for address in addresses):
            raise BlockedURL("host resolves to a private or reserved address")
