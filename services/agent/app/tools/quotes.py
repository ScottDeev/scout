"""Quote verification: is a quoted passage really in the page? Code, not an LLM (TECH_SPEC §4.5).

Used by the agent before evidence can be cited, by the eval metrics, and by the topic validator.
"""
import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from rapidfuzz import fuzz

SOFT_HYPHEN = re.compile("\u00ad\\s*")              # PDFs break words as "treat\u00ad ment"
QUOTE_CHARS = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-"})

FUZZY_THRESHOLD = 92          # rapidfuzz partial_ratio; tolerates a changed word or a dropped comma
FUZZY_MIN_CHARS = 25          # shorter quotes must match exactly: fuzzy matching them proves little


def normalize(text: str) -> str:
    """Compare text the way a reader sees it: any whitespace, straight quotes, no soft hyphens."""
    text = SOFT_HYPHEN.sub("", unicodedata.normalize("NFKC", text)).translate(QUOTE_CHARS)
    return " ".join(text.split())


@dataclass(frozen=True)
class QuoteMatch:
    verified: bool
    method: Literal["exact", "fuzzy"] | None
    score: float              # 100 for exact matches
    offset: int | None        # where the match starts in the normalized page text


def verify_quote(quote: str, page_text: str, threshold: float = FUZZY_THRESHOLD) -> QuoteMatch:
    needle, haystack = normalize(quote), normalize(page_text)
    if not needle:
        return QuoteMatch(False, None, 0.0, None)
    offset = haystack.find(needle)
    if offset >= 0:
        return QuoteMatch(True, "exact", 100.0, offset)
    if len(needle) < FUZZY_MIN_CHARS:
        return QuoteMatch(False, None, 0.0, None)
    alignment = fuzz.partial_ratio_alignment(needle.lower(), haystack.lower())
    if alignment is not None and alignment.score >= threshold:
        return QuoteMatch(True, "fuzzy", alignment.score, alignment.dest_start)
    return QuoteMatch(False, None, alignment.score if alignment else 0.0, None)
