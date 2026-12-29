"""Calibrate the claim-support judge against hand labels before trusting it (TECH_SPEC §12.3).

    uv run -m evaluation.calibrate sample              # free: picks 20 pairs, writes the worksheet
    (label every pair in evaluation/calibration/claim_support.md)
    uv run -m evaluation.calibrate judge --dry-run     # free: shows the calls
    uv run -m evaluation.calibrate judge               # 4 Groq calls; refuses until every pair is labelled
    uv run -m evaluation.calibrate score               # free: agreement, kappa, disagreements
    uv run -m evaluation.calibrate sample --new-round  # archive this round, sample 20 pairs never used before
    uv run -m evaluation.calibrate pooled              # free: agreement over every round, and which way the judge errs

Labels are written before the judge runs, so the person labelling never sees its verdicts.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

from app.agent.report import Report
from app.llm.models import chat_model, model_id
from app.observability.tracing import flush, tracing_config
from evaluation.claims import ClaimPair, extract_pairs
from evaluation.judge import PROMPT_VERSION, VERDICTS, JudgedPair, judge_batch

HERE = Path(__file__).parent
CAL_DIR = HERE / "calibration"
REPORTS_DIR = HERE / "results" / "reports"
PAIRS = CAL_DIR / "claim_support.jsonl"
SHEET = CAL_DIR / "claim_support.md"
JUDGED = CAL_DIR / "claim_support.judge.jsonl"
SUMMARY = CAL_DIR / "claim_support.summary.json"
POOLED_SUMMARY = CAL_DIR / "judge_agreement.json"
SHORTHAND = {"s": "supported", "p": "partial", "u": "unsupported", "yes": "supported", "partly": "partial",
             "no": "unsupported"}
HEADER = re.compile(r"^## (p\d+) ·", re.M)
LABEL = re.compile(r"^label:[ \t]*(\S*)", re.M)
ACCEPT = {"agreement": 0.8, "kappa": 0.6}


def report_pairs(path: Path) -> list[ClaimPair]:
    latest: dict[str, Report] = {}
    for line in path.read_text().splitlines():
        record = json.loads(line)
        if record.get("status") == "ok" and record.get("report"):
            latest[record["topic_id"]] = Report.model_validate(record["report"])
    return [p for topic_id, report in latest.items() for p in extract_pairs(topic_id, report)]


def rounds_done() -> list[Path]:
    return sorted(p for p in CAL_DIR.glob("round-*") if p.is_dir())


def used_pair_ids() -> set[str]:
    """Pairs from earlier rounds: a new round never reuses them, so a tuned prompt meets fresh sentences."""
    ids: set[str] = set()
    for folder in rounds_done():
        path = folder / PAIRS.name
        if path.exists():
            ids |= {ClaimPair.model_validate_json(line).id for line in path.read_text().splitlines() if line.strip()}
    return ids


def archive_round() -> Path:
    folder = CAL_DIR / f"round-{len(rounds_done()) + 1}"
    folder.mkdir(parents=True)
    for path in (PAIRS, SHEET, JUDGED, SUMMARY):
        if path.exists():
            path.rename(folder / path.name)
    return folder


def sample(pairs: list[ClaimPair], n: int, seed: int, exclude: set[str] | None = None) -> list[ClaimPair]:
    """The same number from every topic (spread evenly), chosen at random with a fixed seed."""
    rng = random.Random(seed)
    by_topic: dict[str, list[ClaimPair]] = {}
    for pair in pairs:
        if exclude and pair.id in exclude:
            continue
        by_topic.setdefault(pair.topic_id, []).append(pair)
    topics = sorted(by_topic)
    chosen: list[ClaimPair] = []
    for i in range(n):
        pool = [p for p in by_topic[topics[i % len(topics)]] if p not in chosen]
        if pool:
            chosen.append(rng.choice(pool))
    return chosen


def worksheet(pairs: list[ClaimPair], source: str) -> str:
    lines = ["# Claim support: hand labels", "",
             f"{len(pairs)} sentences picked at random from `{source}`.", "",
             "After `label:` write **supported**, **partial** or **unsupported** (or s / p / u).",
             "Judge only from the quotes shown, not from what you know about the topic.", "",
             "- **supported**: everything the sentence says is in the quotes, or follows directly from them.",
             "- **partial**: the main point is there, but the sentence adds something: a number, a stronger word,",
             "  a wider scope, a cause or a detail.",
             "- **unsupported**: the quotes don't back the main point, or contradict it.", "",
             "Check every detail, not just the main point. Each of these makes a sentence **partial**:",
             "- a place, date, organisation, programme or acronym no quote mentions (e.g. \"in Benin City\");",
             "- a label the quotes don't give: \"peer-reviewed\", \"cost-effective\", \"improved\";",
             "- a wider scope: \"all sources\", \"across Nigeria\", \"consistently\";",
             "- a stronger claim: \"strongly determine\", \"significantly\", when the quotes show an association;",
             "- a conclusion or recommendation the quotes don't make (\"supports reducing the dose\");",
             "- a cause or consequence the quotes don't state.",
             "Rewording is fine. If you know a detail is true but no quote says it, it is still partial.", "",
             "`note:` is optional: a few words on why, useful when you disagree with the judge later.", ""]
    for i, pair in enumerate(pairs, 1):
        lines += ["---", "", f"## p{i:02d} · {pair.topic_id} · {pair.section}", "",
                  f"**Sentence:** {pair.sentence}", "", "**Quotes:**", ""]
        lines += [f"> [{c.number}] ({c.domain}) {c.quote}\n" for c in pair.citations]
        lines += ["label: ", "note: ", ""]
    return "\n".join(lines)


def read_labels(text: str) -> dict[str, str | None]:
    """p01 -> verdict, or None when the label is empty or not understood."""
    labels: dict[str, str | None] = {}
    heads = list(HEADER.finditer(text))
    for i, head in enumerate(heads):
        block = text[head.end(): heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        match = LABEL.search(block)
        raw = (match.group(1) if match else "").strip().lower()
        raw = SHORTHAND.get(raw, raw)
        labels[head.group(1)] = raw if raw in VERDICTS else None
    return labels


def kappa(a: list[str], b: list[str]) -> float | None:
    """Cohen's kappa: agreement corrected for what chance alone would give."""
    n = len(a)
    if not n:
        return None
    observed = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[k] * cb[k] for k in VERDICTS) / (n * n)
    return 1.0 if expected == 1 else round((observed - expected) / (1 - expected), 3)


def score(pairs: list[ClaimPair], labels: dict[str, str | None], judged: dict[str, JudgedPair]) -> dict:
    rows = []
    for i, pair in enumerate(pairs, 1):
        key, verdict = f"p{i:02d}", judged.get(pair.id)
        if labels.get(key) and verdict:
            rows.append((key, labels[key], verdict.verdict, verdict.reason))
    human, judge = [r[1] for r in rows], [r[2] for r in rows]
    n = len(rows)
    binary = sum((h == "supported") == (j == "supported") for h, j in zip(human, judge, strict=True))
    agreement = round(sum(h == j for h, j in zip(human, judge, strict=True)) / n, 3) if n else None
    k = kappa(human, judge)
    return {
        "pairs": len(pairs), "compared": n,
        "agreement": agreement,
        "agreement_supported_vs_not": round(binary / n, 3) if n else None,
        "kappa": k,
        "accepted": bool(n and agreement >= ACCEPT["agreement"] and k is not None and k >= ACCEPT["kappa"]),
        "accept_rule": f"agreement >= {ACCEPT['agreement']} and kappa >= {ACCEPT['kappa']}",
        "human": dict(Counter(human)), "judge": dict(Counter(judge)),
        "confusion": {f"{h}->{j}": c for (h, j), c in sorted(Counter(zip(human, judge, strict=True)).items())},
        "disagreements": [{"pair": key, "human": h, "judge": j, "judge_reason": reason}
                          for key, h, j, reason in rows if h != j],
    }


def load_pairs(path: Path | None = None) -> list[ClaimPair]:
    path = path or PAIRS
    return [ClaimPair.model_validate_json(line) for line in path.read_text().splitlines() if line.strip()]


def load_judged(path: Path | None = None) -> dict[str, JudgedPair]:
    path = path or JUDGED
    if not path.exists():
        return {}
    out: dict[str, JudgedPair] = {}
    for line in path.read_text().splitlines():
        record = json.loads(line)
        out.update({v["pair_id"]: JudgedPair.model_validate(v) for v in record["verdicts"]})
    return out


def pooled() -> dict:
    """Agreement over every labelled round (archived ones plus the current one), as the judge's error bar.

    Rounds used different rubric versions, so this mixes them: the conservative choice, since early rounds
    scored worse. `lenient` counts pairs a person did not call supported but the judge did: the direction
    that would make Scout's reports look more faithful than they are.
    """
    folders = [*rounds_done(), CAL_DIR]
    pairs: list[ClaimPair] = []
    labels: dict[str, str | None] = {}
    judged: dict[str, JudgedPair] = {}
    per_round = []
    for n, folder in enumerate(folders, 1):
        if not (folder / PAIRS.name).exists() or not (folder / JUDGED.name).exists():
            continue
        round_pairs = load_pairs(folder / PAIRS.name)
        round_labels = read_labels((folder / SHEET.name).read_text())
        round_judged = load_judged(folder / JUDGED.name)
        result = score(round_pairs, round_labels, round_judged)
        per_round.append({"round": n, "agreement": result["agreement"], "kappa": result["kappa"]})
        for i, pair in enumerate(round_pairs, 1):
            key = f"r{n}-p{i:02d}"
            pairs.append(pair.model_copy(update={"id": key}))
            labels[f"p{len(pairs):02d}"] = round_labels.get(f"p{i:02d}")
            if pair.id in round_judged:
                judged[key] = round_judged[pair.id].model_copy(update={"pair_id": key})
    result = score(pairs, labels, judged)
    rows = [(labels[f"p{i:02d}"], judged[p.id].verdict) for i, p in enumerate(pairs, 1)
            if labels.get(f"p{i:02d}") and p.id in judged]
    lenient = sum(h != "supported" and j == "supported" for h, j in rows)
    strict = sum(h == "supported" and j != "supported" for h, j in rows)
    human_rate = sum(h == "supported" for h, _ in rows) / len(rows) if rows else None
    judge_rate = sum(j == "supported" for _, j in rows) / len(rows) if rows else None
    return {"rounds": per_round, "compared": result["compared"], "agreement": result["agreement"],
            "agreement_supported_vs_not": result["agreement_supported_vs_not"], "kappa": result["kappa"],
            "judge_too_lenient": lenient, "judge_too_strict": strict,
            "supported_rate_human": round(human_rate, 3) if rows else None,
            "supported_rate_judge": round(judge_rate, 3) if rows else None,
            "confusion": result["confusion"]}


async def run_judge(pairs: list[ClaimPair], batch: int, model) -> None:
    done = load_judged()
    todo = [p for p in pairs if p.id not in done]
    for start in range(0, len(todo), batch):
        chunk = todo[start:start + batch]
        config = tracing_config("judge-calibration", session_id="judge-calibration", tags=["eval", "judge"])
        verdicts, usage = await judge_batch(model, chunk, config)
        with JUDGED.open("a") as f:
            f.write(json.dumps({"model": model_id("judge"), "prompt_version": PROMPT_VERSION,
                                "pair_ids": [p.id for p in chunk],
                                "verdicts": [v.model_dump() for v in verdicts.values()], "usage": usage}) + "\n")
        missing = len(chunk) - len(verdicts)
        print(f"batch {start // batch + 1}: {len(verdicts)} verdicts" + (f", {missing} skipped" if missing else "")
              + f" · {usage['input_tokens']} in / {usage['output_tokens']} out")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("sample")
    s.add_argument("--reports", type=Path, default=REPORTS_DIR / "2026-12-28-report-gemini-3.6-flash.jsonl")
    s.add_argument("--n", type=int, default=20)
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--force", action="store_true", help="overwrite a worksheet that already has labels")
    s.add_argument("--new-round", action="store_true", help="archive the current round and sample unused pairs")
    j = sub.add_parser("judge")
    j.add_argument("--batch", type=int, default=5)
    j.add_argument("--dry-run", action="store_true")
    sub.add_parser("score")
    sub.add_parser("pooled")
    args = parser.parse_args(argv)

    if args.command == "pooled":
        result = pooled()
        POOLED_SUMMARY.write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "sample":
        if args.new_round and PAIRS.exists():
            print(f"archived the current round to {archive_round().name}")
        elif SHEET.exists() and any(read_labels(SHEET.read_text()).values()) and not args.force:
            print(f"{SHEET.name} already has labels; use --new-round to start a fresh round, or --force to replace it.")
            return 1
        rounds = len(rounds_done())
        pairs = sample(report_pairs(args.reports), args.n, args.seed + rounds, exclude=used_pair_ids())
        CAL_DIR.mkdir(exist_ok=True)
        PAIRS.write_text("".join(p.model_dump_json() + "\n" for p in pairs))
        SHEET.write_text(worksheet(pairs, args.reports.name))
        JUDGED.unlink(missing_ok=True)
        print(f"round {rounds + 1}: {len(pairs)} pairs from {len({p.topic_id for p in pairs})} topics -> {SHEET}")
        return 0

    pairs = load_pairs()
    labels = read_labels(SHEET.read_text())
    if args.command == "judge":
        unlabelled = [k for k, v in labels.items() if v is None]
        if unlabelled or len(labels) != len(pairs):
            print(f"Label every pair first (blind calibration). Missing or unclear: {', '.join(unlabelled) or 'count'}")
            return 1
        todo = len([p for p in pairs if p.id not in load_judged()])
        calls = -(-todo // args.batch)
        print(f"{todo} pairs to judge in {calls} call(s) to {model_id('judge')}")
        if args.dry_run or not todo:
            return 0
        try:
            asyncio.run(run_judge(pairs, args.batch, chat_model("judge")))
        finally:
            flush()

    result = score(pairs, labels, load_judged())
    result["round"] = len(rounds_done()) + 1
    result["prompt_version"] = sorted({json.loads(line).get("prompt_version", "unknown")
                                       for line in JUDGED.read_text().splitlines()}) if JUDGED.exists() else []
    SUMMARY.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
