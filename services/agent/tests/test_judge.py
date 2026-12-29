"""Claim pairs, the judge call and the calibration maths. No network: a scripted model plays the judge."""
import asyncio
import json

from langchain_core.messages import AIMessage

from app.agent.report import Citation, Draft, Quality, Report
from evaluation import calibrate
from evaluation.calibrate import kappa, read_labels, sample, score, worksheet
from evaluation.claims import CitedQuote, ClaimPair, extract_pairs, split_sentences
from evaluation.judge import JudgedPair, judge_batch, judge_messages
from tests.fakes import ScriptedChatModel

MARKDOWN = """> Not medical advice.

## Executive summary

The test is accurate [1]. Costs fell. [2]

## Key findings

- Sensitivity was 93% [1][2].
- Unknown citation here [?].

## Method

Searched 6 times [1].

## References

1. a quote [1]
"""


def make_report() -> Report:
    citations = [Citation(number=n, evidence_id=f"q1-e{n}", question_id="q1", claim="c", quote=f"quote {n}",
                          source_url=f"https://example.org/{n}", domain="example.org") for n in (1, 2)]
    return Report(draft=Draft(text="", written_by="model", attempts=1), markdown=MARKDOWN, citations=citations,
                  quality=Quality.model_construct())


def pair(i: int, topic: str = "t1") -> ClaimPair:
    return ClaimPair(id=f"{topic}#{i}", topic_id=topic, section="Key findings", sentence=f"Sentence {i}.",
                     citations=[CitedQuote(number=1, quote="q", domain="example.org")])


def test_marker_after_full_stop_stays_with_its_sentence():
    assert split_sentences("Costs fell. [2] Next one [1].") == ["Costs fell. [2]", "Next one [1]."]


def test_pairs_come_only_from_judged_sections_with_real_citations():
    pairs = extract_pairs("t1", make_report())
    assert [p.sentence for p in pairs] == ["The test is accurate.", "Costs fell.", "Sensitivity was 93%."]
    assert [c.number for c in pairs[2].citations] == [1, 2]
    assert pairs[2].citations[1].quote == "quote 2"
    assert all(p.section in ("Executive summary", "Key findings") for p in pairs)   # Method, References skipped


def test_sample_is_spread_evenly_repeatable_and_has_no_duplicates():
    pairs = [pair(i, t) for t in ("a", "b") for i in range(10)]
    one, two = sample(pairs, 6, seed=7), sample(pairs, 6, seed=7)
    assert one == two
    assert len({p.id for p in one}) == 6
    assert sum(p.topic_id == "a" for p in one) == 3


def test_labels_accept_shorthand_and_flag_blanks():
    sheet = worksheet([pair(1), pair(2), pair(3)], "reports.jsonl")
    sheet = sheet.replace("label: ", "label: s", 1).replace("label: \n", "label: Partial\n", 1)
    assert read_labels(sheet) == {"p01": "supported", "p02": "partial", "p03": None}


def test_kappa_perfect_and_chance():
    assert kappa(["supported", "partial"], ["supported", "partial"]) == 1.0
    assert kappa(["supported", "unsupported"], ["unsupported", "supported"]) < 0


def test_score_reports_agreement_and_disagreements():
    pairs = [pair(i) for i in range(1, 6)]
    labels = {f"p0{i}": v for i, v in enumerate(["supported", "supported", "partial", "unsupported", "supported"], 1)}
    judged = {p.id: JudgedPair(pair_id=p.id, verdict=v, reason="r")
              for p, v in zip(pairs, ["supported", "supported", "partial", "unsupported", "partial"], strict=True)}
    result = score(pairs, labels, judged)
    assert result["agreement"] == 0.8
    assert result["agreement_supported_vs_not"] == 0.8
    assert result["disagreements"] == [{"pair": "p05", "human": "supported", "judge": "partial", "judge_reason": "r"}]
    assert result["accepted"] is (result["kappa"] >= 0.6)


def test_judge_prompt_holds_sentence_and_quotes_only():
    messages = judge_messages([pair(1)])
    assert "Judge ONLY from those quotes" in messages[0].content
    assert "pair id: t1#1" in messages[1].content and '"q"' in messages[1].content


def test_judge_batch_drops_unknown_ids():
    reply = AIMessage(content="", tool_calls=[{"name": "JudgeBatch", "id": "c1", "args": {"items": [
        {"pair_id": "t1#1", "verdict": "partial", "reason": "adds a number"},
        {"pair_id": "made-up", "verdict": "supported", "reason": ""}]}}])
    verdicts, _ = asyncio.run(judge_batch(ScriptedChatModel(replies=[reply]), [pair(1), pair(2)]))
    assert list(verdicts) == ["t1#1"] and verdicts["t1#1"].verdict == "partial"


def test_judge_refuses_until_every_pair_is_labelled(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(calibrate, "PAIRS", tmp_path / "p.jsonl")
    monkeypatch.setattr(calibrate, "SHEET", tmp_path / "s.md")
    monkeypatch.setattr(calibrate, "JUDGED", tmp_path / "j.jsonl")
    pairs = [pair(1), pair(2)]
    calibrate.PAIRS.write_text("".join(p.model_dump_json() + "\n" for p in pairs))
    calibrate.SHEET.write_text(worksheet(pairs, "r").replace("label: ", "label: s", 1))
    assert calibrate.main(["judge"]) == 1
    assert "p02" in capsys.readouterr().out


def test_new_round_archives_and_never_reuses_pairs(tmp_path, monkeypatch):
    monkeypatch.setattr(calibrate, "CAL_DIR", tmp_path)
    for name in ("PAIRS", "SHEET", "JUDGED", "SUMMARY"):
        monkeypatch.setattr(calibrate, name, tmp_path / getattr(calibrate, name).name)
    first = [pair(i, t) for t in ("a", "b") for i in range(3)]
    calibrate.PAIRS.write_text("".join(p.model_dump_json() + "\n" for p in first[:2]))
    calibrate.SHEET.write_text("labelled")
    folder = calibrate.archive_round()
    assert folder.name == "round-1" and (folder / "claim_support.md").exists() and not calibrate.SHEET.exists()
    used = calibrate.used_pair_ids()
    assert used == {first[0].id, first[1].id}
    assert not used & {p.id for p in sample(first, 4, seed=8, exclude=used)}


def test_rubric_names_the_additions_round_one_missed():
    from app.graph.prompts import JUDGE_SYSTEM_PROMPT
    assert "Benin City" in JUDGE_SYSTEM_PROMPT and "peer-reviewed" in JUDGE_SYSTEM_PROMPT
    assert "strongly determine" in JUDGE_SYSTEM_PROMPT and "recommendation" in JUDGE_SYSTEM_PROMPT   # round 2


def test_pooled_counts_every_round_and_the_direction_of_errors(tmp_path, monkeypatch):
    monkeypatch.setattr(calibrate, "CAL_DIR", tmp_path)
    for name in ("PAIRS", "SHEET", "JUDGED", "SUMMARY"):
        monkeypatch.setattr(calibrate, name, tmp_path / getattr(calibrate, name).name)

    def write_round(folder, human, judge):
        folder.mkdir(exist_ok=True)
        pairs = [pair(i, folder.name) for i in range(len(human))]
        (folder / "claim_support.jsonl").write_text("".join(p.model_dump_json() + "\n" for p in pairs))
        sheet = worksheet(pairs, "r")
        for label in human:
            sheet = sheet.replace("label: \n", f"label: {label}\n", 1)
        (folder / "claim_support.md").write_text(sheet)
        verdicts = [{"pair_id": p.id, "verdict": v, "reason": ""} for p, v in zip(pairs, judge, strict=True)]
        (folder / "claim_support.judge.jsonl").write_text(json.dumps({"verdicts": verdicts}) + "\n")

    write_round(tmp_path / "round-1", ["supported", "partial"], ["supported", "supported"])   # one lenient
    write_round(tmp_path, ["supported", "partial"], ["partial", "partial"])                   # one strict
    result = calibrate.pooled()
    assert result["compared"] == 4 and result["agreement"] == 0.5
    assert result["judge_too_lenient"] == 1 and result["judge_too_strict"] == 1
    assert [r["round"] for r in result["rounds"]] == [1, 2]
