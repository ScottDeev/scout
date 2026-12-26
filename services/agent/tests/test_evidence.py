"""Every quote is checked by code; problems are flagged next to the model's words, never patched."""
from app.agent.evidence import check_findings
from app.agent.tools import ResearchLog
from app.agent.worker import EvidenceItem, QuestionFindings
from app.models.sources import PageResult

URL = "https://example.org/study"
TEXT = "In the field study, the test had a sensitivity of 93.4% and a specificity of 99.9% against HPLC."


def log() -> ResearchLog:
    page = PageResult(url=URL, status="ok", text=TEXT, retrieved_at="2026-12-26T00:00:00Z")
    return ResearchLog(pages={URL: page})


def test_each_finding_gets_a_verdict_and_a_stable_id():
    findings = QuestionFindings(gaps=[], findings=[
        EvidenceItem(claim="Sensitivity was 93.4%.", source_url=URL, quote="a sensitivity of 93.4%"),
        EvidenceItem(claim="Invented.", source_url=URL, quote="sensitivity of 100% in every study"),
        EvidenceItem(claim="Unread.", source_url="https://example.org/other", quote="anything"),
    ])
    items = check_findings(findings, "q2", 0, log())
    assert [e.id for e in items] == ["q2-e1", "q2-e2", "q2-e3"]
    assert [e.verdict for e in items] == ["verified", "quote_not_found", "page_not_read"]
    assert items[0].match == "exact" and items[1].quote == "sensitivity of 100% in every study"  # kept as written
