"""Export a finished terminal run as a static gallery replay for the website (PRD §4.9). Free: no API calls.

    uv run -m scripts.export_gallery runs/<run-dir> --slug tb-ai-xray --title "AI chest X-rays for TB in Nigeria"

Writes apps/web/src/gallery/<slug>.json: the run's events (the same ones the live UI receives), the final
report and its citations (parsed from report.md), and the run summary. Events carry short quotes and page
titles, never page text, so the file is safe to commit; this script checks that anyway.
"""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

REPO = Path(__file__).resolve().parents[3]
OUT_DIR = REPO / "apps" / "web" / "src" / "gallery"
REFERENCE = re.compile(r'^(\d+)\. "(.*)" \(([^,]+), <(\S+)>\)$')
MAX_PAYLOAD_CHARS = 4000          # an event this big would mean page text slipped in


def citations(markdown: str, events: list[dict]) -> list[dict]:
    evidence = {e["payload"]["quote"]: e["payload"] for e in events if e["type"] == "evidence_added"}
    out = []
    references = markdown.split("## References", 1)[1] if "## References" in markdown else ""
    for line in references.splitlines():
        match = REFERENCE.match(line.strip())
        if not match:
            continue
        number, quote, domain, url = match.groups()
        item = evidence.get(quote, {})
        out.append({"number": int(number), "quote": quote, "domain": domain, "source_url": url,
                    "evidence_id": item.get("id"), "question_id": item.get("question_id"), "claim": item.get("claim")})
    return out


def export(run_dir: Path, slug: str, title: str) -> Path:
    events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text().splitlines() if line]
    for event in events:
        if len(json.dumps(event["payload"])) > MAX_PAYLOAD_CHARS and event["type"] != "plan_ready":
            raise SystemExit(f"event {event['seq']} ({event['type']}) is too large: page text?")
    markdown = (run_dir / "report.md").read_text()
    summary = json.loads((run_dir / "summary.json").read_text())
    summary.pop("peak_memory_mb", None)
    start = events[0]["payload"]
    data = {"slug": slug, "title": title, "objective": start.get("objective"), "depth": start.get("depth"),
            "recorded_at": events[0]["ts"],
            "source": "live web" if summary.get("tavily_credits") else "recorded pages",
            "events": events, "report": {"markdown": markdown, "citations": citations(markdown, events)},
            "summary": summary,
            "domains": sorted({urlsplit(e["payload"]["url"]).netloc for e in events if e["type"] == "source_added"})}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{slug}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--slug", required=True)
    parser.add_argument("--title", required=True)
    args = parser.parse_args()
    path = export(args.run_dir, args.slug, args.title)
    print(f"wrote {path.relative_to(REPO)}")


if __name__ == "__main__":
    main()
