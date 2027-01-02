import { describe, expect, it } from "vitest";

import { linkCitations } from "./citations";

describe("citation links", () => {
  it("links numbered citations in the body but leaves the references list alone", () => {
    const md = "Claim [1][2].\n\n## References\n\n1. \"quote\" (a.org, <https://a.org>)";
    const out = linkCitations(md);
    expect(out).toContain("[1](#cite-1)[2](#cite-2)");
    expect(out).toContain("## References\n\n1. \"quote\"");
  });
  it("splits the writer's evidence ids while the report streams", () => {
    expect(linkCitations("Fact [q1-e1, q2-e3].")).toBe("Fact [q1-e1](#ev-q1-e1)[q2-e3](#ev-q2-e3).");
  });
  it("doesn't touch markdown links", () => {
    expect(linkCitations("see [1](https://x.org)")).toBe("see [1](https://x.org)");
  });
});
