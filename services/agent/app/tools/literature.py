"""PubMed and PubMed Central through NCBI's official E-utilities API, not by scraping (TECH_SPEC §6.2).

NCBI serves bot-check pages to scrapers, but publishes these papers through E-utilities for programs like ours:
full text for open-access PMC articles, and the abstract for PubMed records. Free; 3 requests a second without a key.
"""
import asyncio
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx

from app.core.config import Settings
from app.models.sources import PageResult
from app.tools.reader import PageReader, ok_page
from app.tools.urlguard import UrlGuard

EFETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
NCBI_TOOL = "scout_research_agent"
REQUEST_GAP_SECONDS = 0.4                           # stays under NCBI's 3 requests a second

PMC_PATH = re.compile(r"/(?:pmc/)?articles/(PMC\d+)", re.I)
PUBMED_PATH = re.compile(r"^/(?:pubmed/)?(\d+)/?$")


def ncbi_record(url: str) -> tuple[str, str] | None:
    """("pmc", "8462442") or ("pubmed", "26938766") for NCBI article URLs, otherwise None."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host not in {"pmc.ncbi.nlm.nih.gov", "www.ncbi.nlm.nih.gov", "ncbi.nlm.nih.gov", "pubmed.ncbi.nlm.nih.gov"}:
        return None
    if match := PMC_PATH.search(parts.path):
        return "pmc", match.group(1).upper().removeprefix("PMC")
    if host == "pubmed.ncbi.nlm.nih.gov" or parts.path.startswith("/pubmed/"):
        if match := PUBMED_PATH.match(parts.path):
            return "pubmed", match.group(1)
    return None


def text_of(element: ET.Element | None) -> str:
    return " ".join(" ".join(element.itertext()).split()) if element is not None else ""


def parse_pmc(xml: str) -> tuple[str, str]:
    """(title, abstract + body text) from a PMC efetch response."""
    root = ET.fromstring(xml)
    title = text_of(root.find(".//article-meta//article-title"))
    sections = [text_of(node) for node in root.findall(".//abstract") + root.findall(".//body/*")]
    return title, "\n\n".join(section for section in sections if section)


def parse_pubmed(xml: str) -> tuple[str, str]:
    """(title, abstract) from a PubMed efetch response. Labelled abstract sections keep their labels."""
    root = ET.fromstring(xml)
    title = text_of(root.find(".//ArticleTitle"))
    parts = []
    for node in root.findall(".//Abstract/AbstractText"):
        label = node.get("Label")
        parts.append(f"{label}: {text_of(node)}" if label else text_of(node))
    return title, "\n\n".join(parts)


class NcbiReader:
    def __init__(self, guard: UrlGuard, settings: Settings, client: httpx.AsyncClient | None = None):
        self._guard = guard
        self._settings = settings
        self._client = client or httpx.AsyncClient(timeout=settings.page_timeout_seconds * 2,
                                                   headers={"User-Agent": settings.user_agent})
        self._lock = asyncio.Lock()                  # one request at a time, spaced out

    async def read(self, url: str) -> PageResult:
        retrieved_at = datetime.now(UTC)
        record = ncbi_record(url)
        if not self._guard.is_allowed(url):
            return PageResult(url=url, status="blocked", reason="not returned by a search in this run",
                              retrieved_at=retrieved_at)
        if record is None:
            return PageResult(url=url, status="failed", reason="not an NCBI article URL", retrieved_at=retrieved_at)
        database, record_id = record
        try:
            async with self._lock:
                response = await self._client.get(EFETCH_URL, params={
                    "db": database, "id": record_id, "retmode": "xml", "tool": NCBI_TOOL})
                await asyncio.sleep(REQUEST_GAP_SECONDS)
            response.raise_for_status()
            title, text = (parse_pmc if database == "pmc" else parse_pubmed)(response.text)
        except httpx.HTTPStatusError as error:
            return PageResult(url=url, status="failed", reason=f"HTTP {error.response.status_code}",
                              retrieved_at=retrieved_at)
        except (httpx.HTTPError, ET.ParseError) as error:
            return PageResult(url=url, status="failed", reason=error.__class__.__name__, retrieved_at=retrieved_at)
        if not text.strip():
            return PageResult(url=url, status="failed", reason="no readable text", title=title or None,
                              retrieved_at=retrieved_at)
        return ok_page(url, text, max_chars=self._settings.page_max_chars, title=title or None,
                       fetched_via="ncbi")

    async def aclose(self) -> None:
        await self._client.aclose()


class RoutingReader:
    """NCBI article URLs go to the official API; everything else to the general reader."""

    def __init__(self, ncbi: NcbiReader, general: PageReader):
        self._ncbi = ncbi
        self._general = general

    async def read(self, url: str) -> PageResult:
        if ncbi_record(url):
            return await self._ncbi.read(url)
        return await self._general.read(url)
