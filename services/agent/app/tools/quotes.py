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
    method: Literal["exact", "fuzzy", "fragments"] | None
    score: float              # 100 for exact matches
    offset: int | None        # where the match starts in the normalized page text


ELLIPSIS = "..."              # NFKC turns "…" into "..." during normalize()
MIN_FRAGMENT_CHARS = 12       # shorter pieces around an ellipsis prove nothing on their own


def verify_quote(quote: str, page_text: str, threshold: float = FUZZY_THRESHOLD) -> QuoteMatch:
    """Exact match, then fuzzy. A quote shortened with "..." passes only if every substantial piece
    is in the page, in order: the model is allowed to cut a passage, not to stitch new text into it."""
    needle = normalize(quote)
    if ELLIPSIS in needle:
        pieces = [p.strip() for p in needle.split(ELLIPSIS) if len(p.strip()) >= MIN_FRAGMENT_CHARS]
        if len(pieces) > 1 or (pieces and needle.strip() != pieces[0]):
            return verify_fragments(pieces, page_text, threshold)
    return verify_whole(quote, page_text, threshold)


def verify_fragments(pieces: list[str], page_text: str, threshold: float) -> QuoteMatch:
    if not pieces:
        return QuoteMatch(False, None, 0.0, None)
    matches = [verify_whole(piece, page_text, threshold) for piece in pieces]
    offsets = [m.offset for m in matches]
    if all(m.verified for m in matches) and offsets == sorted(offsets):
        return QuoteMatch(True, "fragments", min(m.score for m in matches), offsets[0])
    return QuoteMatch(False, None, min(m.score for m in matches), None)


def verify_whole(quote: str, page_text: str, threshold: float = FUZZY_THRESHOLD) -> QuoteMatch:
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
