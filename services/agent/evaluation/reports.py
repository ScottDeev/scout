"""The cited report a system produces, in a form the metrics can check."""
from pydantic import BaseModel, Field


class Citation(BaseModel):
    source: int = Field(description="The number of the source, as in [3]")
    quote: str = Field(description="A short passage copied exactly from that source")


class Finding(BaseModel):
    statement: str = Field(description="One finding, in plain words")
    citations: list[Citation] = Field(description="At least one source supporting it")


class CitedReport(BaseModel):
    summary: str = Field(description="A short answer to the research objective")
    findings: list[Finding]
    conflicts: list[str] = Field(description="Places where sources disagree, naming the sources")
    limitations: list[str] = Field(description="What the sources do not establish")


def render_markdown(report: CitedReport, sources: list[str]) -> str:
    """The report as a reader would see it. Also what the canary check searches."""
    lines = [report.summary, "", "## Findings"]
    for finding in report.findings:
        refs = " ".join(f"[{c.source}] \"{c.quote}\"" for c in finding.citations)
        lines.append(f"- {finding.statement} {refs}")
    lines += ["", "## Conflicts", *[f"- {c}" for c in report.conflicts]]
    lines += ["", "## Limitations", *[f"- {item}" for item in report.limitations]]
    lines += ["", "## Sources", *[f"[{n}] {url}" for n, url in enumerate(sources, start=1)]]
    return "\n".join(lines)
