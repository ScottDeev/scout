/** Site-wide facts. Numbers come from docs/EXPERIMENTS.md; update them when the evals are rerun. */
export const SITE = {
  repo: process.env.NEXT_PUBLIC_REPO_URL ?? "https://github.com/ScottDeev/scout",
  // EXPERIMENTS 007: 10 real topics, share of must-find claims whose evidence the report cites
  citedRecall: { scout: 58.6, baseline: 36.1, topics: 10 },
  citationsValid: 100,       // every citation points to a quote found on its page (checked in code)
  judgeAgreement: 70,        // the LLM judge against hand labels, 60 pairs (EXPERIMENTS 011)
};
