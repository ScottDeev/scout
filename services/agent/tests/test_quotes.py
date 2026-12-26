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


SURVEY_PAGE = ("The survey covered 180 outlets in three districts. Most outlets were small patent medicine stores. "
        "Overall, 82% of the outlets visited sold antibiotics without a prescription.")


def test_a_quote_shortened_with_an_ellipsis_verifies_piece_by_piece():
    match = verify_quote("The survey covered 180 outlets ... 82% of the outlets visited sold antibiotics", SURVEY_PAGE)
    assert match.verified and match.method == "fragments"
    assert verify_quote("… sold antibiotics without a prescription.", SURVEY_PAGE).verified


def test_an_ellipsis_cannot_stitch_in_new_text_or_reorder_the_page():
    stitched = "The survey covered 180 outlets ... all of them were licensed pharmacies"
    assert not verify_quote(stitched, SURVEY_PAGE).verified
    assert not verify_quote("82% of the outlets visited sold antibiotics ... The survey covered 180 outlets",
                            SURVEY_PAGE).verified
