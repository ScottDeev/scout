"""Claim-support pairs: each report sentence with a citation, and the exact quotes it cites.

This is the unit the judge grades (TECH_SPEC §12.3, "claim support"). Pure code, no model call.
"""
from __future__ import annotations

import re

from pydantic import BaseModel

from app.agent.report import Report
from app.tools.urls import domain_of
from evaluation.reports import CitedReport

JUDGED_SECTIONS = ("executive summary", "key findings", "detailed analysis",
                   "conflicting evidence and limitations", "conclusions")
MARKER = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\"'“[])")
LEADING_MARKERS = re.compile(r"^((?:\[[\d,\s]+\])+)\s*")


class CitedQuote(BaseModel):
    number: int
    quote: str
    domain: str


class ClaimPair(BaseModel):
    id: str
    topic_id: str
    section: str
    sentence: str                     # the sentence with its citation markers removed
    citations: list[CitedQuote]


def split_sentences(text: str) -> list[str]:
    """Split a paragraph into sentences; a marker placed after the full stop stays with its sentence."""
    out: list[str] = []
    for piece in SENTENCE_END.split(text.strip()):
        lead = LEADING_MARKERS.match(piece)
        if lead and out:
            out[-1] += " " + lead.group(1)
            piece = piece[lead.end():]
        if piece.strip():
            out.append(piece.strip())
    return out


def units(markdown: str, sections: tuple[str, ...] = JUDGED_SECTIONS) -> list[tuple[str, str]]:
    """(section, sentence) for every sentence in the judged sections; headings are skipped."""
    section, result = "", []
    for line in markdown.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            section = stripped[3:].strip()
            continue
        if not stripped or stripped.startswith("#") or not section.lower().startswith(sections):
            continue
        text = re.sub(r"^[-*]\s+", "", stripped)
        result += [(section, s) for s in split_sentences(text)]
    return result


def extract_pairs(topic_id: str, report: Report,
                  sections: tuple[str, ...] = JUDGED_SECTIONS) -> list[ClaimPair]:
    by_number = {c.number: c for c in report.citations}
    pairs: list[ClaimPair] = []
    for section, sentence in units(report.markdown, sections):
        numbers: list[int] = []
        for match in MARKER.finditer(sentence):
            for n in match.group(1).split(","):
                if int(n) in by_number and int(n) not in numbers:
                    numbers.append(int(n))
        if not numbers:
            continue
        clean = re.sub(r"\s+([.,;:])", r"\1", MARKER.sub("", sentence)).strip()
        pairs.append(ClaimPair(
            id=f"{topic_id}#{len(pairs) + 1}", topic_id=topic_id, section=section, sentence=clean,
            citations=[CitedQuote(number=n, quote=by_number[n].quote, domain=by_number[n].domain) for n in numbers]))
    return pairs


def baseline_pairs(topic_id: str, report: CitedReport, sources: list[str]) -> list[ClaimPair]:
    """B0's findings as pairs: each finding with the quotes it cites (any page number it got wrong is skipped)."""
    pairs: list[ClaimPair] = []
    for finding in report.findings:
        cited = [CitedQuote(number=c.source, quote=c.quote, domain=domain_of(sources[c.source - 1]))
                 for c in finding.citations if 1 <= c.source <= len(sources)]
        if cited:
            pairs.append(ClaimPair(id=f"{topic_id}#{len(pairs) + 1}", topic_id=topic_id, section="Findings",
                                   sentence=finding.statement, citations=cited))
    return pairs
