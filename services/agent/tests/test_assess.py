"""The coverage check: code keeps only usable follow-ups and real conflicts. No network."""
from app.agent.assess import Assessment, ConflictClaim, QuestionCoverage, apply_assessment
from app.agent.evidence import Evidence
from app.agent.plan import ResearchQuestion


def question(qid: str) -> ResearchQuestion:
    return ResearchQuestion(id=qid, question=qid, why="w", queries=["x"], expected_evidence="e")


def ev(eid: str, url: str, verified: bool = True) -> Evidence:
    return Evidence(id=eid, question_id=eid.split("-")[0], round=0, claim="c", source_url=url, quote="q",
                    verdict="verified" if verified else "quote_not_found")


QUESTIONS = [question("q1"), question("q2"), question("q3")]
EVIDENCE = [ev("q1-e1", "https://a.org/1"), ev("q1-e2", "https://b.org/2"), ev("q2-e1", "https://a.org/1"),
            ev("q2-e2", "https://c.org/3", verified=False)]


def cover(qid, coverage, query="more evidence search"):
    return QuestionCoverage(question_id=qid, coverage=coverage, follow_up_query=query, looking_for="x")


def test_follow_ups_only_for_known_questions_that_need_them():
    assessment = Assessment(questions=[cover("q1", "sufficient"), cover("q2", "partial"), cover("q9", "missing"),
                                       cover("q2", "missing"), cover("q3", "missing")])
    follow_ups, _, notes = apply_assessment(assessment, QUESTIONS, EVIDENCE, max_follow_ups=5)
    assert [f.question_id for f in follow_ups] == ["q3", "q2"]              # missing before partial
    assert any("unknown question q9" in n for n in notes) and any("only the first" in n for n in notes)


def test_a_question_without_verified_evidence_is_missing_whatever_the_model_says():
    assessment = Assessment(questions=[cover("q1", "sufficient"), cover("q2", "sufficient"),
                                       cover("q3", "sufficient")])
    follow_ups, _, notes = apply_assessment(assessment, QUESTIONS, EVIDENCE, max_follow_ups=5)
    assert [f.question_id for f in follow_ups] == ["q3"]                    # q3 has no evidence at all
    assert any("treated as missing" in n for n in notes)


def test_a_question_the_model_forgot_gets_a_follow_up_from_the_plan():
    follow_ups, _, notes = apply_assessment(Assessment(questions=[]), QUESTIONS, EVIDENCE, max_follow_ups=5)
    assert [(f.question_id, f.query) for f in follow_ups] == [("q3", "x")]
    assert any("one was added" in n for n in notes)


def test_a_repeated_follow_up_is_replaced_or_dropped():
    assessment = Assessment(questions=[cover("q2", "partial", query="WHO Nigeria falsified medicines survey")])
    tried = {"q2": ["WHO Nigeria substandard falsified medicines survey report"]}
    follow_ups, _, notes = apply_assessment(assessment, QUESTIONS[:2], EVIDENCE, 5, tried)
    assert [f.query for f in follow_ups] == ["x"] and any("repeats" in n for n in notes)
    tried["q2"].append("x")
    assert apply_assessment(assessment, QUESTIONS[:2], EVIDENCE, 5, tried)[0] == []


def test_follow_ups_are_capped_by_the_search_budget_missing_first():
    assessment = Assessment(questions=[cover("q1", "partial"), cover("q2", "partial"), cover("q3", "missing")])
    follow_ups, _, notes = apply_assessment(assessment, QUESTIONS, EVIDENCE, max_follow_ups=2)
    assert [f.question_id for f in follow_ups] == ["q3", "q1"] and "search budget" in notes[-1]
    assert apply_assessment(assessment, QUESTIONS, EVIDENCE, max_follow_ups=0)[0] == []


def test_a_conflict_needs_two_verified_items_from_different_sources():
    assessment = Assessment(questions=[], conflicts=[
        ConflictClaim(evidence_ids=["q1-e1", "q1-e2"], summary="they disagree"),        # kept
        ConflictClaim(evidence_ids=["q1-e1", "q2-e1"], summary="same page"),            # same source
        ConflictClaim(evidence_ids=["q1-e1", "q2-e2"], summary="one unverified"),       # unverified
        ConflictClaim(evidence_ids=["q1-e1", "q7-e1"], summary="invented id")])         # unknown id
    _, conflicts, notes = apply_assessment(assessment, QUESTIONS, EVIDENCE, max_follow_ups=0)
    assert [c.evidence_ids for c in conflicts] == [["q1-e1", "q1-e2"]]
    assert sum("dropped conflict" in n for n in notes) == 3
