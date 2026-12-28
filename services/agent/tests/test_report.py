"""The report writer and the citation check: scripted writer, no network."""
from langchain_core.messages import AIMessage

from app.agent.assess import Conflict
from app.agent.evidence import Evidence
from app.agent.plan import ResearchQuestion
from app.agent.report import NOTICE, RunFacts, build_report, write_draft, writer_messages
from tests.fakes import ScriptedChatModel

OBJECTIVE = "How are antibiotics sold in Ebomi State?"


def evidence(eid: str, verdict: str = "verified", url: str = "https://watch.example/report") -> Evidence:
    return Evidence(id=eid, question_id=eid.split("-")[0], round=0, claim=f"claim {eid}", source_url=url,
                    quote=f"quote for {eid}", verdict=verdict)


def facts(items: list[Evidence] | None = None, conflicts: list[Conflict] | None = None) -> RunFacts:
    questions = [ResearchQuestion(id="q1", question="How common are sales?", why="w", queries=["a"],
                                  expected_evidence="e", status="done"),
                 ResearchQuestion(id="q2", question="What does the law say?", why="w", queries=["b"],
                                  expected_evidence="e", status="insufficient")]
    items = items if items is not None else [
        evidence("q1-e1"), evidence("q1-e2", url="https://law.example/act"), evidence("q2-e1", "quote_not_found")]
    return RunFacts(objective=OBJECTIVE, questions=questions, evidence=items, conflicts=conflicts or [],
                    rounds=2, searches=6, pages=5)


GOOD = """## Executive summary
Sales without prescription are common [q1-e1].

## Key findings
- Most pharmacies sold antibiotics without a prescription [q1-e1, q1-e2].
- The law requires a prescription [q1-e2].

## Detailed analysis
### q1
As above [q1-e1].
### q2
The evidence was not enough.

## Conflicting evidence and limitations
None.

## Conclusions
Interpretation: enforcement is weak [q1-e1].
"""


def draft_of(text: str):
    from app.agent.report import Draft
    return Draft(text=text, written_by="model", attempts=1)


def test_the_writer_sees_only_verified_evidence_and_the_objective_only_in_the_human_message():
    system, human = writer_messages(facts())
    assert OBJECTIVE not in system[1] and OBJECTIVE in human[1]
    assert "[q1-e1]" in human[1] and "[q1-e2]" in human[1]
    assert "q2-e1" not in human[1]                                   # its quote wasn't found: never shown
    assert "q2 (insufficient: no verified evidence)" in human[1]
    assert "untrusted data" in human[1] and "<evidence>" in human[1]


def test_conflicts_are_passed_only_when_every_item_is_verified():
    kept = Conflict(evidence_ids=["q1-e1", "q1-e2"], summary="they disagree on numbers")
    dropped = Conflict(evidence_ids=["q1-e1", "q2-e1"], summary="one side is unverified")
    human = writer_messages(facts(conflicts=[kept, dropped]))[1][1]
    assert "they disagree on numbers" in human and "one side is unverified" not in human


def test_ids_become_numbered_citations_in_order_of_first_use_with_references():
    report = build_report(draft_of(GOOD), facts())
    assert "Sales without prescription are common [1]." in report.markdown
    assert "without a prescription [1][2]." in report.markdown
    assert "requires a prescription [2]." in report.markdown
    assert [(c.number, c.evidence_id) for c in report.citations] == [(1, "q1-e1"), (2, "q1-e2")]
    assert '1. "quote for q1-e1" (watch.example, <https://watch.example/report>)' in report.markdown
    q = report.quality
    assert (q.citation_markers, q.citations_resolved, q.citation_valid_rate) == (6, 6, 1.0)
    assert (q.key_findings, q.key_findings_cited, q.evidence_given, q.evidence_cited, q.sources_cited) == \
        (2, 2, 2, 2, 2)
    assert q.issues == [] and q.sections_missing == []


def test_code_adds_the_notice_objective_and_method_with_coverage_after_the_summary():
    md = build_report(draft_of(GOOD), facts()).markdown
    assert md.startswith("# Research report") and NOTICE in md
    order = [md.index(h) for h in ("## Executive summary", "## Objective", "## Method", "## Key findings",
                                   "## Conclusions", "## References")]
    assert order == sorted(order)
    assert "| q2: What does the law say? | Not enough evidence | 0 |" in md
    assert "over 2 rounds: 6 web searches and 5 pages read" in md and "2 of 3 were found" in md


def test_citations_that_do_not_resolve_are_flagged_and_never_numbered():
    text = GOOD.replace("As above [q1-e1].", "As above [q2-e1] and [q9-e9] and [3].")
    report = build_report(draft_of(text), facts())
    kinds = [(i.kind, i.detail) for i in report.quality.issues]
    assert ("unverified_id", "q2-e1") in kinds and ("unknown_id", "q9-e9") in kinds
    assert ("bare_number", "[3]") in kinds
    assert "As above [?] and [?] and [?]." in report.markdown
    assert report.quality.citation_valid_rate == round(5 / 7, 3)    # the bare [3] is not an id: not counted
    assert all(c.evidence_id != "q2-e1" for c in report.citations)


def test_an_uncited_key_finding_and_a_missing_section_are_flagged():
    text = GOOD.replace("- The law requires a prescription [q1-e2].", "- The law requires a prescription.")
    text = text.replace("## Conclusions\nInterpretation: enforcement is weak [q1-e1].\n", "")
    report = build_report(draft_of(text), facts())
    assert report.quality.key_findings_cited_rate == 0.5
    assert "- The law requires a prescription. *(no citation)*" in report.markdown
    assert report.quality.sections_missing == ["Conclusions"]
    assert {i.kind for i in report.quality.issues} == {"uncited_finding", "missing_section"}


def test_a_references_list_written_by_the_writer_is_dropped_and_flagged():
    report = build_report(draft_of(GOOD + "\n## References\n1. https://made-up.example\n"), facts())
    assert "made-up.example" not in report.markdown
    assert [i.kind for i in report.quality.issues] == ["writer_references"]


def test_a_markdown_link_is_not_mistaken_for_a_bare_citation():
    report = build_report(draft_of(GOOD.replace("None.", "See [1](https://x.example).")), facts())
    assert report.quality.issues == []


async def test_the_draft_is_kept_exactly_as_written():
    writer = ScriptedChatModel(replies=[AIMessage(content=GOOD)])
    draft = await write_draft(writer, facts())
    assert draft.text == GOOD and draft.written_by == "model" and draft.attempts == 1
    assert build_report(draft, facts()).draft.text == GOOD


async def test_a_draft_citing_nothing_usable_is_retried_once_with_the_problem_described():
    writer = ScriptedChatModel(replies=[AIMessage(content="## Executive summary\nNo ids here [1]."),
                                        AIMessage(content=GOOD)])
    draft = await write_draft(writer, facts())
    assert draft.attempts == 2 and draft.text == GOOD
    assert draft.problems == ["it cited no evidence id from the evidence list."]
    retry = writer.calls[1][-1].content
    assert "could not be used" in retry and "No ids here" not in retry          # the bad draft isn't replayed


async def test_after_two_unusable_drafts_the_last_is_kept_and_flagged_not_retried_again():
    writer = ScriptedChatModel(replies=[AIMessage(content="nothing"), AIMessage(content="still nothing")])
    draft = await write_draft(writer, facts())
    assert draft.attempts == 2 and draft.text == "still nothing" and len(writer.calls) == 2
    report = build_report(draft, facts())
    assert report.quality.citation_valid_rate is None and len(report.quality.sections_missing) == 5


async def test_with_no_verified_evidence_code_writes_the_report_and_no_model_is_called():
    writer = ScriptedChatModel(replies=[])
    draft = await write_draft(writer, facts([evidence("q1-e1", "page_not_read")]))
    assert draft.written_by == "code" and writer.calls == []
    report = build_report(draft, facts([evidence("q1-e1", "page_not_read")]))
    assert "no verified evidence" in report.markdown and report.citations == []
    assert report.quality.issues == []


def test_the_same_quote_from_the_same_page_gets_one_reference_not_two():
    twin = evidence("q2-e1").model_copy(update={"quote": "quote for q1-e1"})    # q2 verified the same sentence
    items = [evidence("q1-e1"), twin, evidence("q1-e2", url="https://law.example/act")]
    text = GOOD.replace("As above [q1-e1].", "As above [q2-e1].").replace("[q1-e1, q1-e2]", "[q1-e1, q2-e1, q1-e2]")
    report = build_report(draft_of(text), facts(items))
    assert [(c.number, c.evidence_ids) for c in report.citations] == [(1, ["q1-e1", "q2-e1"]), (2, ["q1-e2"])]
    assert "without a prescription [1][2]." in report.markdown and "As above [1]." in report.markdown
    assert report.markdown.count('"quote for q1-e1"') == 1
    assert report.quality.evidence_cited == 3 and report.quality.sources_cited == 2


def test_the_same_quote_from_different_pages_stays_two_references():
    other = evidence("q2-e1", url="https://other.example/copy").model_copy(update={"quote": "quote for q1-e1"})
    text = GOOD.replace("As above [q1-e1].", "As above [q2-e1].")
    report = build_report(draft_of(text), facts([evidence("q1-e1"), other, evidence("q1-e2", url="https://law.example/act")]))
    assert len({c.number for c in report.citations}) == 3
