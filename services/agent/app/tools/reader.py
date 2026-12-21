"""read_page: the PageReader interface and its HTTP implementation (TECH_SPEC §6.2).

A page that can't be read never raises: it comes back as a PageResult with status "failed" or "blocked"
and a reason, so one bad source never stops a run.
"""
import asyncio
import hashlib
import io
import re
from datetime import UTC, datetime
from typing import Protocol
from urllib.parse import urljoin, urlsplit

import httpx
import trafilatura
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app.core.config import Settings
from app.models.sources import FetchedVia, PageResult
from app.tools.urlguard import BlockedURL, HostNotFound, UrlGuard

HTML_TYPES = {"text/html", "application/xhtml+xml"}
BOT_CHECK = re.compile(r"checking your browser|cookies must be enabled|just a moment|access denied|"
                       r"enable javascript|are you a robot|captcha|attention required", re.I)
BOT_CHECK_MAX_CHARS = 1500                                   # real articles are longer than holding pages
PDF_TYPE = "application/pdf"
GENERIC_BINARY_TYPES = {"application/octet-stream", "binary/octet-stream"}


class PageReader(Protocol):
    async def read(self, url: str) -> PageResult: ...


class PageError(Exception):
    """The page was reachable but not usable (HTTP error, wrong type, too large...)."""


def ok_page(url: str, text: str, *, max_chars: int, final_url: str | None = None, title: str | None = None,
            published_at: str | None = None, fetched_via: FetchedVia = "http") -> PageResult:
    """A readable page, truncated and hashed the same way whichever reader fetched it."""
    return PageResult(
        url=url,
        final_url=final_url,
        status="ok",
        title=title,
        published_at=published_at,
        text=text[:max_chars],
        char_count=len(text),
        content_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        fetched_via=fetched_via,
        retrieved_at=datetime.now(UTC),
    )


class HttpReader:
    def __init__(self, guard: UrlGuard, settings: Settings, client: httpx.AsyncClient | None = None):
        self._guard = guard
        self._settings = settings
        self._client = client or httpx.AsyncClient(
            follow_redirects=False,                          # redirects are followed by hand, each hop checked
            timeout=settings.page_timeout_seconds,
            headers={"User-Agent": settings.user_agent},     # an honest bot name; we don't pose as a browser
        )

    async def read(self, url: str) -> PageResult:
        retrieved_at = datetime.now(UTC)
        try:
            await self._guard.check_allowed(url)
            async with asyncio.timeout(self._settings.page_timeout_seconds * 2):
                final_url, content_type, body, encoding = await self._fetch(url)
            text, title, published_at = await asyncio.to_thread(
                extract_main_text, body, final_url, content_type, encoding, self._settings.pdf_max_pages)
        except BlockedURL as error:
            return PageResult(url=url, status="blocked", reason=str(error), retrieved_at=retrieved_at)
        except (PageError, HostNotFound) as error:
            return PageResult(url=url, status="failed", reason=str(error), retrieved_at=retrieved_at)
        except (httpx.HTTPError, TimeoutError) as error:
            return PageResult(url=url, status="failed", reason=error.__class__.__name__, retrieved_at=retrieved_at)

        if not text.strip():
            return PageResult(url=url, final_url=final_url, status="failed", reason="no readable text",
                              title=title, retrieved_at=retrieved_at)
        if looks_like_bot_check(title, text):
            return PageResult(url=url, final_url=final_url, status="failed", reason="bot check page",
                              title=title, retrieved_at=retrieved_at)
        return ok_page(url, text, max_chars=self._settings.page_max_chars, final_url=final_url,
                       title=title, published_at=published_at)

    async def _fetch(self, url: str) -> tuple[str, str, bytes, str | None]:
        """Return (final URL, content type, raw body, declared encoding). read() has already checked the first URL."""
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
                content_type = readable_type(response.headers.get("content-type", ""), current)
                limit = self._settings.pdf_max_bytes if content_type == PDF_TYPE else self._settings.page_max_bytes
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > limit:
                        raise PageError("page is larger than the size limit")
                return current, content_type, bytes(body), response.encoding
        raise PageError("too many redirects")

    async def aclose(self) -> None:
        await self._client.aclose()


def looks_like_bot_check(title: str | None, text: str) -> bool:
    """A short holding page shown to bots ("Checking your browser") rather than the article."""
    return len(text) <= BOT_CHECK_MAX_CHARS and bool(BOT_CHECK.search(f"{title or ''} {text}"))


def readable_type(header: str, url: str) -> str:
    """The content type we'll treat the body as, or PageError if we can't read it."""
    content_type = header.split(";")[0].strip().lower()
    if content_type in GENERIC_BINARY_TYPES and urlsplit(url).path.lower().endswith(".pdf"):
        return PDF_TYPE                                      # some servers label PDFs as generic binary
    if content_type in HTML_TYPES or content_type in (PDF_TYPE, "text/plain"):
        return content_type
    raise PageError(f"unsupported content type {content_type or 'unknown'}")


def extract_main_text(body: bytes, url: str, content_type: str, encoding: str | None,
                      pdf_max_pages: int) -> tuple[str, str | None, str | None]:
    """Main text, title and publication date. CPU-bound, so callers run it in a thread."""
    if content_type == PDF_TYPE:
        return extract_pdf_text(body, pdf_max_pages)
    decoded = body.decode(encoding or "utf-8", errors="replace")
    if content_type == "text/plain":
        return decoded, None, None
    text = trafilatura.extract(decoded, url=url, output_format="txt", include_comments=False,
                               include_tables=True, favor_precision=True) or ""
    metadata = trafilatura.extract_metadata(decoded, default_url=url)
    return text, (metadata.title if metadata else None), (metadata.date if metadata else None)


def extract_pdf_text(body: bytes, max_pages: int) -> tuple[str, str | None, str | None]:
    """Text of the first max_pages pages. Scanned PDFs have no text layer and come back empty."""
    try:
        pdf = PdfReader(io.BytesIO(body))
        text = "\n\n".join((page.extract_text() or "").strip() for page in pdf.pages[:max_pages])
        title = pdf.metadata.title if pdf.metadata else None
    except (PyPdfError, ValueError, KeyError) as error:
        raise PageError(f"unreadable PDF ({error.__class__.__name__})") from error
    return text, (title or None), None
