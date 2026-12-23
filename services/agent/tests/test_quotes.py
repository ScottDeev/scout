import pytest

from app.tools.quotes import normalize, verify_quote

PAGE = "Results: Of the 600 samples, 96 failed HPLC testing.\nVeriPill correctly flagged 71% of falsified samples."


def test_normalize_unifies_quotes_dashes_whitespace_and_soft_hyphens():
    assert normalize("\u201cIt\u2019s\u201d  a\u00ad test \u2013 done") == "\"It's\" atest - done"


def test_exact_match_ignores_line_breaks_and_reports_offset():
    match = verify_quote("96 failed HPLC testing. VeriPill correctly", PAGE)
    assert match.verified and match.method == "exact" and match.offset == normalize(PAGE).find("96 failed")


def test_a_small_wording_change_in_a_long_quote_passes_as_fuzzy():
    match = verify_quote("VeriPill correctly flagged 71 % of falsified samples", PAGE)
    assert match.verified and match.method == "fuzzy" and match.score >= 92


@pytest.mark.parametrize("quote", [
    "VeriPill correctly flagged 97% of falsified samples and all substandard ones",   # changed facts
    "71 percent",                                                                     # short: exact only
    "",
])
def test_quotes_not_in_the_page_fail(quote):
    assert not verify_quote(quote, PAGE).verified
