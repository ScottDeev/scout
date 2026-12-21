# CLAUDE.md

## Project

- **What it does:** Scout, an autonomous research agent. A LangGraph workflow plans the research, runs parallel question agents with search and page-reading tools, checks coverage in a bounded loop, and writes a report in which every citation is checked against the source text. A Next.js UI shows the agent working live, and can replay past runs.
- **Specs:** [docs/PRD.md](docs/PRD.md) and [docs/TECH_SPEC.md](docs/TECH_SPEC.md). Each requirement is marked Done, Partial, Changed or Planned. Update the status when a change lands.
- **Decisions:** `docs/decisions/` (ADRs 001–007 are listed in TECH_SPEC §18). Experiments and results go in `docs/EXPERIMENTS.md`.
- **Success metric:** the eval suite in `services/agent/evaluation/` (TECH_SPEC §12). A change that affects agent output is judged by a run, not by eye.
- **Constraints:**
  - **$0 a month, with no card on file.** Free tiers only: Vercel, Render, Neon, Clerk, Langfuse, Tavily, and the Gemini and Mistral free plans.
  - **Users' keys are never stored or logged.**

## Collaboration mode

- **Claude writes the code**, backend and frontend, then **explains it file by file**: what changed, why, and any trade-offs or deviations from the spec.
- **The developer runs every command:** servers, tests, git, and anything that calls real services or uses free-tier quota. Each change comes with the exact commands and the expected output.
- **Small steps:** one feature at a time, each with tests. Commits use Conventional Commits, `type(scope): summary`, with scopes `agent`, `web`, `eval`, `docs`, `infra`.
- **Never:**
  - run git;
  - read or paste secrets;
  - let tests reach real providers;
  - spend free-tier quota (evals, recording fixtures) without saying how many calls it will make.

## Conventions

- **Follow the Playbook:** `~/Desktop/Dev/AI Engineering/LLM_Engineering_Guide/09_Engineering_Playbook.md`.
- **Agents:** LangGraph is chosen for this project ([ADR 004](docs/TECH_SPEC.md#18-decisions-and-risks)). Use LangChain chat models via `init_chat_model` (ADR 005).
- **Check library APIs against the installed version** before relying on them, especially `langgraph`, `langchain` middleware names and `langchain-google-genai`.
- **Model IDs, limits and prompts are constants** in `app/llm/policy.py`, `app/core/config.py` and `app/graph/prompts.py`.
- **Big data stays out of graph state:** page text, evidence and reports live in Postgres, and state holds their ids.
- **No secrets in graph state, checkpoints, events, traces or logs.** The key-leak test (TECH_SPEC §11.3) must stay green.
- **Limits and safety live in code:** budgets, the URL allow-list, the SSRF guard and quote verification. Prompts are not the safety layer.
- **Every endpoint is owner-scoped:** another user's run returns 404.
- **Model output is stored exactly as written.** Problems are flagged next to it, never patched.
- **One event reducer** drives both live and replay mode in the web app.
