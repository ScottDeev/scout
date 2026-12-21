"""read_page: the PageReader interface and its HTTP implementation (TECH_SPEC §6.2).

A page that can't be read never raises: it comes back as a PageResult with status "failed" or "blocked"
and a reason, so one bad source never stops a run.
"""
import asyncio
import hashlib
from datetime import UTC, datetime
from typing import Protocol
from urllib.parse import urljoin

import httpx
import trafilatura

from app.core.config import Settings
from app.models.sources import PageResult
from app.tools.urlguard import BlockedURL, UrlGuard

READABLE_TYPES = {"text/html", "application/xhtml+xml", "text/plain"}


class PageReader(Protocol):
    async def read(self, url: str) -> PageResult: ...


class PageError(Exception):
    """The page was reachable but not usable (HTTP error, wrong type, too large...)."""


class HttpReader:
    def __init__(self, guard: UrlGuard, settings: Settings, client: httpx.AsyncClient | None = None):
        self._guard = guard
        self._settings = settings
        self._client = client or httpx.AsyncClient(
            follow_redirects=False,                          # redirects are followed by hand, each hop checked
            timeout=settings.page_timeout_seconds,
            headers={"User-Agent": settings.user_agent},
        )

    async def read(self, url: str) -> PageResult:
        retrieved_at = datetime.now(UTC)
        try:
            await self._guard.check_allowed(url)
            async with asyncio.timeout(self._settings.page_timeout_seconds * 2):
                final_url, content_type, body = await self._fetch(url)
        except BlockedURL as error:
            return PageResult(url=url, status="blocked", reason=str(error), retrieved_at=retrieved_at)
        except PageError as error:
            return PageResult(url=url, status="failed", reason=str(error), retrieved_at=retrieved_at)
        except (httpx.HTTPError, TimeoutError) as error:
            return PageResult(url=url, status="failed", reason=error.__class__.__name__, retrieved_at=retrieved_at)

        text, title, published_at = await asyncio.to_thread(extract_main_text, body, final_url, content_type)
        if not text.strip():
            return PageResult(url=url, final_url=final_url, status="failed", reason="no readable text",
                              title=title, retrieved_at=retrieved_at)
        return PageResult(
            url=url,
            final_url=final_url,
            status="ok",
            title=title,
            published_at=published_at,
            text=text[: self._settings.page_max_chars],
            char_count=len(text),
            content_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
            retrieved_at=retrieved_at,
        )

    async def _fetch(self, url: str) -> tuple[str, str, str]:
        """Return (final URL, content type, decoded body). The first URL is already checked by read()."""
        current = url
        for hop in range(self._settings.page_max_redirects + 1):
            if hop > 0:
                await self._guard.check_destination(current)
            async with self._client.stream("GET", current) as response:
                if response.is_redirect:
                    location = response.headers.get("location")
                    if not location:
                        raise PageError("redirect without a location")
                    current = urljoin(current, location)
                    continue
                if response.status_code >= 400:
                    raise PageError(f"HTTP {response.status_code}")
                content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
                if content_type not in READABLE_TYPES:
                    raise PageError(f"unsupported content type {content_type or 'unknown'}")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > self._settings.page_max_bytes:
                        raise PageError("page is larger than the size limit")
                return current, content_type, body.decode(response.encoding or "utf-8", errors="replace")
        raise PageError("too many redirects")

    async def aclose(self) -> None:
        await self._client.aclose()


def extract_main_text(body: str, url: str, content_type: str) -> tuple[str, str | None, str | None]:
    """Main text, title and publication date. CPU-bound, so callers run it in a thread."""
    if content_type == "text/plain":
        return body, None, None
    text = trafilatura.extract(body, url=url, output_format="txt", include_comments=False,
                               include_tables=True, favor_precision=True) or ""
    metadata = trafilatura.extract_metadata(body, default_url=url)
    return text, (metadata.title if metadata else None), (metadata.date if metadata else None)
