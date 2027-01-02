# Scout: Technical Architecture and Implementation Blueprint

| | |
|---|---|
| **Version** | 2.0 (replanned for a $0 budget, 2026-12-19) |
| **Architecture style** | A modular monolith: one API-and-runner service, a separate frontend, managed Postgres |
| **Budget** | $0 a month, with no card on file |
| **Companion document** | [Product Requirements](PRD.md) |

**Status markers:** ✅ Done · 🟡 Partial · 🔄 Changed · ⏳ Planned. Nothing is built yet.

Some versions and limits below come from third-party sources. Each is marked **(verify)**, and must be checked against the installed package or the provider's console before code depends on it (Playbook E5).

---

## 1. Architecture Overview

```
 Visitors ─▶ Vercel (Next.js) ── static gallery replays + /evals + /how-it-works (no backend needed)
                 │
 Signed-in ──────┤  HTTPS (Clerk JWT)  ·  SSE: /api/runs/{id}/events
                 ▼
 ┌──────────────────────── Render free web service (1 process, 1 uvicorn worker) ────────────────────────┐
 │  FastAPI  ── routes, auth, quotas, SSE                                                                 │
 │     │  enqueue (INSERT run)  +  wake (asyncio.Event)                                                   │
 │     ▼                                                                                                  │
 │  Runner ── claims runs from Postgres (SKIP LOCKED + lease), MAX_CONCURRENT_RUNS=1                      │
 │     │                                                                                                  │
 │     ▼                                                                                                  │
 │  LangGraph research graph ── AsyncPostgresSaver (thread_id = run_id)                                   │
 │     ├─ model layer: free-tier router (Gemini Flash / Flash-Lite → Groq / Gemini 2.5) or the user's key │
 │     ├─ tools: web_search (Tavily) · read_page (httpx + trafilatura, SSRF-guarded)                      │
 │     └─ events ─▶ in-process event bus ─▶ SSE subscribers                                               │
 │                └─▶ run_events table (for replay and reconnect)                                         │
 └───────────────────────────────┬───────────────────────────────────────────────┬────────────────────────┘
                                 ▼                                               ▼
                     Neon Postgres (app data, checkpoints, queue)         Langfuse Cloud (traces, scores)
```

Two things shape this design. The **budget** rules out paid workers and Redis. Keeping **the user's key in memory only** means a run must execute in the process that received the key.

---

## 2. Stack and Hosting ⏳

| Layer | Choice | Free limit | Notes |
|---|---|---|---|
| Frontend | Next.js (App Router), TypeScript, Tailwind, shadcn/ui, TanStack Query, `@xyflow/react` (graph), Framer Motion | Vercel Hobby | Same base as Studora |
| Auth | **Clerk** | 50K retained users | The frontend uses Clerk's Next.js SDK. FastAPI checks the JWT against Clerk's published keys. |
| API + runner | **FastAPI** on Python 3.12, **uv** | Render free web service: 512 MB, 750 h a month, sleeps after 15 min without incoming requests, may restart at any time | One uvicorn worker. Docker image. |
| Agent | **LangGraph** (outer graph) + **LangChain `create_agent`** (question workers) | — | [ADR 004](#18-decisions-and-risks) |
| Models | LangChain chat models via `init_chat_model` (`google_genai`, `groq`, `openai`, `anthropic`) | Free tiers (PRD §6) | [ADR 005](#18-decisions-and-risks) |
| Database | **Neon Postgres** with SQLAlchemy 2 (async, psycopg 3) and Alembic | 100 compute-hours a month, 1 GB | Sleeps when idle. Don't keep idle connections open. |
| Checkpoints | `langgraph-checkpoint-postgres` (`AsyncPostgresSaver`) | — | Same database |
| Search | **Tavily** (basic search) | 1,000 credits a month | Our own credit counter (§6.3) |
| Page reading | **httpx + trafilatura** | — | [ADR 007](#18-decisions-and-risks) |
| Tracing | **Langfuse Cloud Hobby** | 50K units a month | Public trace links for gallery runs |
| CI | GitHub Actions | Free for public repos | Never calls real models or search |
| Local dev | `docker compose` (Postgres) + `uv run` + `pnpm dev` | — | |

---

## 3. Repository Structure ⏳

```
scout/
├── CLAUDE.md · README.md · .env.example · docker-compose.yml
├── docs/  PRD.md · TECH_SPEC.md · decisions/ · EXPERIMENTS.md
├── apps/web/                         Next.js
│   ├── app/  (marketing)/ · gallery/[slug]/ · runs/new/ · runs/[id]/ · runs/[id]/report/ · evals/ · how-it-works/
│   ├── components/  graph-view · question-lanes · source-feed · evidence-board · conflict-cards
│   │               report-stream · trace-panel · budget-gauges · replay-controls · waking-banner
│   ├── lib/  api client · sse client (fetch + eventsource-parser) · event reducer (shared by live and replay)
│   └── public/gallery/               exported runs (JSON)
└── services/agent/                   FastAPI + LangGraph (uv project)
    ├── app/
    │   ├── main.py                   app, lifespan (migrations, runner start, recovery)
    │   ├── api/                      runs.py · events.py · me.py · capacity.py · health.py
    │   ├── core/                     config.py · auth.py · logging.py · redact.py · errors.py
    │   ├── db/                       models.py · session.py · migrations/
    │   ├── repositories/             runs · questions · sources · evidence · reports · events · usage
    │   ├── runner/                   queue.py (claim/lease) · runner.py · bus.py · keys.py (in-memory key vault)
    │   ├── graph/                    state.py · build.py · prompts.py
    │   │   └── nodes/                plan · review · research (subgraph) · assess · write · verify · finalize
    │   ├── llm/                      factory.py · policy.py (roles → models) · pricing.py · ratelimit.py
    │   ├── tools/                    search.py (Tavily | Fixture) · reader.py (Http | Fixture) · urlguard.py · mcp_server.py
    │   └── models/                   Pydantic: plan · evidence · report · events · api
    ├── evaluation/                   topics.jsonl · fixtures/ · record.py · run_eval.py · baselines.py · metrics.py · judge.py · results/
    ├── scripts/                      export_gallery.py · usage_report.py
    └── tests/                        unit · graph (fake LLM) · api · security (SSRF, injection, redaction)
```

---

## 4. Agent Design ⏳

### 4.1 The Graph

```
START → plan ──(review on?)──▶ review_plan [interrupt] ─┐
          └──────────────────────────────────────────────┤
                                                         ▼
                           fan-out: Send("research", q) for each pending question   (parallel)
                                                         ▼
                                     assess  (coverage per question, gaps, conflicts)
                                 ┌───────────── gaps and round < max_rounds ─────────────┐
                                 ▼                                                      │
                         fan-out follow-up queries ─▶ research ─▶ assess ───────────────┘
                                 │ otherwise
                                 ▼
                          write (streams the report) ─▶ verify (citations, in code) ─▶ finalize ─▶ END
```

- **Code controls the outer graph** (Playbook C6.1). The LLM decides only *inside* nodes: what to search, what to read, whether evidence is enough.
- **Parallelism:** LangGraph's `Send` API, one branch per question. A shared semaphore caps concurrent model calls to stay under each provider's per-minute limit.
- **Plan review:** `interrupt()` inside `review_plan`. `POST /runs/{id}/plan` resumes with `Command(resume=edited_plan)`. This works because the checkpointer saves state in Postgres.
- **Hard limits:** `max_rounds`, plus the per-depth budgets (PRD §6), are kept in state and checked in code before every fan-out and every tool call.

### 4.2 State

```python
class ResearchState(TypedDict):
    run_id: str
    objective: str
    instructions: str | None
    depth: Literal["quick", "standard", "deep"]
    limits: Limits                                   # from config, by depth
    plan: Plan | None
    questions: Annotated[list[QuestionState], merge_by_id]   # reducer merges parallel updates
    evidence_ids: Annotated[list[str], operator.add]
    conflicts: Annotated[list[Conflict], operator.add]
    round: int
    budget: Annotated[Budget, add_budget]            # searches, pages, model calls, tokens
    report_id: str | None
    errors: Annotated[list[RunError], operator.add]
```

- **Large data stays out of state.** Page text, evidence rows and the report live in Postgres tables, and state holds their ids. This keeps checkpoints small.
- **No secrets in state, ever.** The model client is built from `runner/keys.py` when a node runs (§11.3).

### 4.3 Nodes

| Node | Model role | What it does | Output |
|---|---|---|---|
| `plan` | planner (Flash) | Splits the objective into 3–8 questions, each with a reason, starting queries and the evidence expected. 🟡 Built as `app/agent/plan.py` (`make_plan`); see §4.3.1 | `Plan` (structured) |
| `review_plan` | — | `interrupt()` if review is on. Validates edits against the depth limits. | Approved `Plan` |
| `research` (subgraph) | worker (Flash-Lite) | `create_agent` with `web_search` and `read_page`. Ends with a structured `QuestionFindings`. 🟡 Built, see §4.4.1 | Sources, evidence |
| `extract` (inside research) | worker | For each page read: claims plus **exact supporting quotes**. Runs with no tools. Page text is wrapped as untrusted data. | `EvidenceItem[]` |
| `assess` | assessor (Flash-Lite) | Coverage per question, gaps, follow-up queries, conflicts across sources. 🟡 Built, see §4.4.2 | `Assessment` |
| `write` | writer (Flash) | Writes the Markdown report citing evidence ids such as `[q2-e3]`, **streamed**. ✅ Built, see §4.6 | Report draft |
| `verify` | — (code) | Resolves ids to numbered citations, flags what doesn't resolve, adds the notice, objective, method and references. Computes the quality numbers. ✅ Built, see §4.6 | `Report` + `Quality` |
| `finalize` | — | Saves the results, sets the status, sends scores to Langfuse | — |

#### 4.3.1 Plan step ✅

- **Built (2026-12-26):** `app/agent/plan.py`. One planner call with `with_structured_output(Plan, include_raw=True)`; the prompt is `PLANNER_SYSTEM_PROMPT`. The user's objective and instructions go in the human message, never the system prompt.
- **The model proposes, code disposes.** `apply_limits` enforces the depth limits (`DEPTH_LIMITS` in `app/core/config.py`, from PRD §6): it drops empty, overlong (> 400 characters) and near-duplicate questions (rapidfuzz `token_set_ratio` ≥ 90), keeps at most the depth's question count and 2 queries per question, and trims starting queries round-robin to the run's search budget. Every change is listed in `notes`, and the model's plan is kept as written in `raw`.
- **Retry:** an unusable answer (wrong format, or no usable questions) gets one retry with the problem described; then `PlanError`. One retry only, because Flash allows 20 calls a day.
- **Check:** `evaluation/plan_eval.py` replays the plan's starting queries on the recorded corpus and scores retrieved recall the same way as B0. Reference points, computed in code: one search with the objective (38.6%, identical to B0 per topic) and the hand-written seed queries (97.5%; an upper reference, since the corpus was recorded from them). Planner run (2026-12-26, 10 Flash calls, 0 retries): **92.0%**, with 7.2 searches per topic. ✅ See [EXPERIMENTS 003](EXPERIMENTS.md). Finding: starting queries use most of the search budget (all of it on quick), so step 1.2 splits the budget between starting queries and the workers.

### 4.4 Question Workers 🟡

- Built with `create_agent(model, tools, system_prompt, response_format=QuestionFindings, middleware=[...])`.
- **Middleware** *(names checked against `langchain` 1.7.1, 2026-12-21)*:
  - `ModelCallLimitMiddleware` (the depth limit);
  - `ToolCallLimitMiddleware` (searches and reads);
  - ~~`ModelFallbackMiddleware`~~ 🔄 our `FallbackMiddleware` with a circuit breaker (§5.2);
  - `ToolErrorMiddleware` (a tool error becomes a message the model can recover from, as in the Sidekick in A4). This is built into `langchain` 1.7, so no custom code is needed. 🔄
  - a custom `EmitEvents` (`tool_call_started` / `tool_call_finished`).
- **Spike in Phase 1:** confirm that `create_agent` with Gemini supports tool calling together with `response_format`. If not, write the subgraph by hand (model ⇄ tools, then one structured-output call). The A1 loop is the fallback design.
- 🟡 **Built (2026-12-24):** `app/agent/worker.py` (`build_question_agent`, `QuestionFindings` of claim, source URL and exact quote, plus gaps) and `app/agent/tools.py` (`web_search` adds results to the allow-list; `read_page` wraps text as untrusted; `ResearchLog` keeps every page read for quote checks). Middleware: model calls ≤ 6, tool calls ≤ 8, tool errors returned to the model. Tested with a scripted chat model (`tests/fakes.py`). `scripts/spike_worker.py` ran it on Flash-Lite with both strategies on 2026-12-24: both returned valid, fully verified findings in 5 model calls. ✅ **ToolStrategy chosen** (portable to Mistral and own-key providers, retries on schema errors). See [EXPERIMENTS 002](EXPERIMENTS.md).

#### 4.4.1 Parallel research, budget and evidence ✅

- **Built (2026-12-26), step 1.2.** The graph so far: `START → plan → research ×N (parallel, Send) → END` in `app/graph/build.py`. `plan` is skipped when the state already holds questions (an approved or edited plan).
- **State vs context.** `ResearchState` (`app/graph/state.py`) holds only small, checkpointable data: questions (merged by id with a reducer), evidence ids, per-agent `WorkerRun` summaries, errors. `ResearchContext` (`app/graph/context.py`, passed as LangGraph `context=`) holds what must never be checkpointed: model clients (they may carry a user's key), providers, the shared allow-list and page log, the budget and the run store (in memory now, Postgres in Phase 3).
- **Budget** (`app/agent/budget.py`). EXPERIMENTS 003 showed starting queries could use the whole search budget, so `FOLLOWUP_SHARE` (30%) of searches and pages is kept for follow-up rounds. In a round, each question may use at most `ceil(pool / questions)`, and all together at most the pool. Enforced in the tools: a refused call returns "budget used up, answer now". Re-reading a page and blocked URLs cost nothing. Up to `MAX_PARALLEL_WORKERS` (3) agents run at once; the shared rate limiter keeps Flash-Lite under 15 requests a minute.
- **Evidence** (`app/agent/evidence.py`). Each finding keeps the model's words and gets a verdict from code: `verified` (exact or fuzzy match in a page read in this run), `quote_not_found`, or `page_not_read`. Ids are `q<n>-e<m>`, unique without coordination between branches. A question is `done` only with at least one verified item, otherwise `insufficient`.
- **Failure isolation.** A failing agent marks its question `insufficient` and records the error; the other branches carry on.
- **Reliability (step 1.2b, after [EXPERIMENTS 004](EXPERIMENTS.md)):** `ModelRetryMiddleware` retries overloads (not 429s) 3 times; an agent stopped by its call limit gets one forced structured answer built from its tool results as plain text (`answer_now`); search snippets are labelled as previews; quotes cut with "..." are verified piece by piece, in order (`app/tools/quotes.py`). Provider-error classification lives in `app/llm/errors.py`.
- **Check:** `evaluation/research_eval.py` reuses the saved plans (0 Flash calls). First run: evidence recall 37.3% on 8 topics, level with B0, with failures from overloads, a scoring crash and agent-stopping messages. Rerun with fixes: **43.8%** on all 10 topics (46.9% on the same 8), 87% of quotes verified. Bottleneck: agents read too few pages within their call limit (EXPERIMENTS 004).

#### 4.4.2 Coverage check and follow-up rounds ✅

- **Built (2026-12-26), step 1.3.** `research → assess → (follow-ups? → research → assess …) → END`. `assess` (`app/agent/assess.py`) runs after every round: one Flash-Lite call sees each question with its verified evidence (claim and domain only) and the agents' reported gaps, and returns coverage (sufficient, partial, missing), one follow-up query per question that isn't sufficient, and conflicts by evidence id.
- **The model judges, code decides.** Code keeps a follow-up only for a known, not-sufficient question with a query, one per question, capped at `ceil(searches left / rounds left)`. Another round happens only while `round < extra_rounds` and searches remain. A conflict is kept only if it names two verified items from different sources. Every change is noted; the raw assessment is kept.
- **Follow-up agents** get the follow-up query, what's missing, and the question's verified claims ("find new evidence"). Evidence numbering continues (`q2-e4`…), and a question already `done` is never downgraded by a fruitless follow-up. A follow-up round gets an even share of the remaining budget (`RunBudget.round_pool(rounds_left=…)`).
- **Failures:** a failed assessment records an error and ends research; the run carries on to the writer (1.4).
- **More reading per call:** the worker prompt now invites several `read_page` calls in one turn; LangChain runs them together, so two pages cost one model call (EXPERIMENTS 004 found reads, not budget, were the limit).
- **Rules added after the first 3 topics (step 1.3b, [EXPERIMENTS 005](EXPERIMENTS.md)):** a question with no verified evidence is treated as missing whatever the model says, and gets a follow-up from the plan's untried queries if the model proposed none; missing questions are first when the budget caps follow-ups; a follow-up repeating an earlier one (rapidfuzz ≥ 85) is replaced or dropped, and the checker sees what was tried; a refused search lists the agent's unread results.
- **Check:** `evaluation/research_eval.py` runs the loop (`--no-follow-ups` for one round). First 3 topics: evidence recall 31% → 61%, at twice the model calls. Full 10-topic run with the 1.3b rules: **58.6%** (one round: 43.8%; B0: 36%), 90% of quotes verified ([EXPERIMENTS 006](EXPERIMENTS.md)). 7 of 9 errors were 503s on the coverage check, so the planner and the check now retry transient errors too (`call_with_retries`).

### 4.5 Quote Verification (code, not an LLM) 🟡

- Normalize whitespace and quote characters in both the quote and the page text, then search for the quote.
- If there's no exact match, accept a fuzzy match (e.g. `rapidfuzz.partial_ratio ≥ 92`) **(tune on fixtures)**.
- ✅ Built in `app/tools/quotes.py` (2026-12-22): normalizes whitespace, curly quotes, dashes and soft hyphens; exact match first, then `partial_ratio ≥ 92` for quotes of 25+ characters (shorter ones must match exactly). Used by the eval metrics and the topic validator. The threshold is still to be tuned on the B0 results.
- The evidence row stores `quote_verified` and the character offset. Only verified evidence can be cited as a finding. Unverified items are listed under "limitations".

### 4.6 Report and Citation Check ✅

- **Built (2026-12-28), step 1.4.** The graph now ends `assess → write → verify → END` (`app/graph/build.py`). A failed plan still ends at once: there is nothing to report.
- **`write`** (`app/agent/report.py`, `write_draft`): one streamed Flash call (`astream`, so LangGraph's `messages` stream mode can show the report as it's written; wired in step 1.5). The writer sees the objective (in the human message), each question with its status, the conflicts the coverage check found, and **only verified evidence: id, claim, quote and domain, never page text**, wrapped as untrusted data. It cites ids like `[q2-e3]`; it is told never to write numbered citations, URLs or a references list.
  - **One retry**, only when the draft is empty or cites no id from the list. The failed draft isn't replayed. Flash allows 20 calls a day, so a run costs one Flash call, at most two.
  - **No verified evidence: no model call.** Code writes a short report saying so.
  - Transient errors are retried with `call_with_retries`; a failed writer is recorded in `errors`, and the research results are kept.
- **`verify`** (`build_report`), pure code:
  - each verified id becomes `[n]`, numbered by first use; a reference lists the exact quote, domain and URL. Items with the same quote from the same page (two questions can verify one sentence) share one number, so a reference never appears twice;
  - flagged and rendered as `[?]`: an unknown id, an id whose quote wasn't verified, a bare `[3]` the writer invented (not a Markdown link);
  - a key-finding bullet with no citation is marked *(no citation)*; a missing section and a references list written by the writer (dropped) are flagged;
  - code adds the notice (PRD §4.7), the objective, and a method section with the run's numbers and a per-question coverage table, so "not enough evidence" is stated by code, not left to the writer;
  - `Quality`: citation validity, key findings cited, evidence given vs cited, sources cited, missing sections, every issue. The draft is kept exactly as written next to the rendered report.
- **State vs store:** the draft and the report go in the run store; state holds only `report_quality`.
- **Check:** `evaluation/report_eval.py` reuses the saved research (0 Flash-Lite calls, 0 Tavily credits): one Flash call per topic. Scores in code: citation validity, key findings cited, evidence used, and `cited_recall` with the same definition as B0's (36%); the research's evidence recall (58.6%) is its ceiling. Each report is also saved as Markdown. `--rebuild` re-runs the citation check on saved drafts with no model call, and a resumed results file always reuses the research file its records name. **Result (2026-12-28):** cited recall **58.6%** vs B0's 36.1%, equal to the research's evidence recall on every topic (the writer cites every verified item); 479 of 479 citations valid; 98.3% of key findings cited; 10 Flash calls. See [EXPERIMENTS 007](EXPERIMENTS.md).

---

## 5. Model Layer ⏳

### 5.1 Roles and Models

| Role | Free mode | Own key (examples, set in config) |
|---|---|---|
| planner, writer | `google_genai:gemini-3.6-flash` 🔄 (was 3.8; see below) | The provider's strong model |
| worker, assessor | `google_genai:gemini-3.5-flash-lite` ✅ | The provider's cheap model |
| fallback (planner, writer, assessor) | `groq:openai/gpt-oss-120b` 🔄 | — |
| fallback (worker agents) | `google_genai:gemini-3.1-flash-lite` ✅ | — |
| eval judge | `groq:openai/gpt-oss-120b` 🔄, a **different provider and model family** from the models being judged | — |

- 🔄 **2026-12-28: Mistral dropped.** Its free API is gone: generation returned 402 (code 2314), and its docs say Free mode includes only Vibe, with API use needing prepaid pay-as-you-go. Cerebras was considered and rejected (its free trial needs a payment method). Groq's free tier needs no card, but allows 8K tokens a minute, too little for agent prompts (8–10k tokens with pages), so the fallback is **per role**: small calls go to Groq (another provider, which also covers a Google outage); agents go to another Gemini model, which has its own quota and capacity (one model overloaded while another answered is what we saw on 2026-12-22). The judge moves to Groq.
- 🔄 **2026-12-22:** planner and writer moved from `gemini-3.8-flash` to `gemini-3.6-flash`. On the free tier, 3.8 returned 503 "high demand" for over an hour (Google sheds load at peak times), 3.5 needed three retries, and 3.6 answered first time. Baseline and Scout's writer stay on the same model so the comparison stays fair.

Model IDs live only in `app/llm/policy.py` (Playbook B). They're pinned versions, checked against the keys' model lists on 2026-12-21, and the daily free limits per model are still to be read from the consoles.

### 5.2 Rate Limits and Fallback

**Free limits** ✅ (read from AI Studio on 2026-12-23 and 2026-12-28, and the Groq console on 2026-12-28; constants in `app/llm/policy.py`).

| Model | Requests/min | Requests/day | Tokens/min |
|---|---|---|---|
| `gemini-3.6-flash` (planner, writer) | 5 | **20** | 250k |
| `gemini-3.5-flash-lite` (worker, assessor) | 15 | 500 | 250k |
| `gemini-3.1-flash-lite` (agents' fallback) | 10 ❓ | **20** ❓ | 250k ❓ (assumed until read from AI Studio; 2.5 Flash-Lite was the first pick but returns 404 for new users) |
| `groq: openai/gpt-oss-120b` (small calls' fallback, judge) | 10 | **100** | **8k** |

- **Flash's 20 a day is the binding limit.** About 2 Flash calls per run (plan and report) means the global cap of 8 runs a day uses 16, leaving about 4 for evals. A full 15-topic eval of S needs about 30 Flash calls, so evals run on days with spare capacity, or span several days (the runner resumes).
- **Groq's 8k tokens a minute and 100 a day** fit small calls only: a plan, a coverage check, a report (about 2k tokens in), or a judge call. Judge calls will batch several claims each, to stay under 100 a day.
- **Gemini 3.1 Flash-Lite's 20 a day** covers a short outage of the agents' model, not a whole day of runs.
- `policy.min_interval(model, tokens)` gives the safe gap between calls (the tighter of the request and token limits, plus 25%). The eval runner already uses it.

- A per-model **token bucket** in the process, holding requests per minute below the provider's limit. ✅ LangChain's `InMemoryRateLimiter`, one per model, sized from `FREE_LIMITS` (`app/llm/models.py`).
- A shared **daily counter per model in Postgres**, so capacity survives restarts. The global run cap uses it.
- On a rate-limit error (HTTP 429): retry with backoff (bounded), then fall back to the next provider. A fallback emits `model_fallback` and shows in the trace panel.
- 🟡 **Built (2026-12-28), step 1.5:** `app/llm/fallback.py`. A call falls back to its role's fallback (§5.1) when Gemini is **rate limited** (at once, no retry) or **still overloaded after its retries**. A per-model **circuit breaker** (`Breakers`, shared by the run) then sends every call for that model straight to the fallback for 120 s, after which Gemini is tried again. Single calls (planner, coverage check, writer, forced answer) use `call_with_fallback`; question agents use `FallbackMiddleware`, listed before `ModelRetryMiddleware` so the retries happen inside it. 🔄 LangChain's `ModelFallbackMiddleware` was dropped: it tries the primary first on every call of the agent loop, so a 6-call agent would wait through 6 rounds of retries during an outage (found by a test). Evals run without the fallback, so a system's scores never mix models.
- **Found in EXPERIMENTS 008:** the first fallback, Mistral, answered 402 on the real account (its free API is gone), so per-role fallbacks replaced it (§5.1). Each fallback is checked with **one real generation call** (`uv run -m scripts.trace_smoke --role <role> --fallback`), not a model listing: listing passed for Mistral while generating failed.
- **Known limits:** a whole-Google outage is covered only for the small calls (Groq), not for the agents; Groq's 8k tokens a minute can reject a large report if the writer falls back. A failed fallback fails that call only, as any branch error.

### 5.3 Usage and Cost

- Every call records the provider, model, input and output tokens, latency, and whether it fell back. This comes from LangChain's `usage_metadata`, through a callback.
- `llm/pricing.py` holds the paid prices per model. The UI shows "**$0.00 (free tier) · ≈ $0.21 at paid prices**".

---

## 6. Tools ⏳

### 6.1 `web_search(query: str) -> list[SearchResult]`

- `SearchProvider` interface, with `TavilySearch` (basic, 1 credit per search) and `FixtureSearch` (for evals and tests).
- Results are normalized (title, url, canonical url, domain, snippet, published date) and de-duplicated across the run.
- Each run keeps an **allow-list** of every URL returned by its searches.

### 6.2 `read_page(url: str) -> PageResult`

- `PageReader` interface, with `HttpReader` and `FixtureReader`.
- **URL guard** (`tools/urlguard.py`):
  - the URL must be on the run's allow-list;
  - http or https only;
  - the hostname is resolved and **private, loopback, link-local, CGNAT and cloud-metadata ranges are rejected**;
  - redirects are followed by hand (at most 3), checking every hop.
- Limits: 10 s timeout. HTML and plain text up to 2 MB. **PDFs up to 15 MB**, reading the first 30 pages with `pypdf` (permissive licence, pure Python, low memory). Scanned PDFs without a text layer fail with "no readable text". 🔄 *PDFs were out of scope in the first plan. The first recordings showed 32 of 270 pages were PDFs: research papers and WHO and NAFDAC reports.*
- **Honest bot, with a fallback** 🔄: we send `ScoutResearchBot` as the User-Agent and never pose as a browser. Publishers that refuse automated clients (403, 406, 429, timeouts) are retried through **Tavily Extract** (`app/tools/fallback.py`), at about 1 credit per 5 pages. It's never used for pages that don't exist (404 or 410), or for URLs our guard blocked. Pages record `fetched_via` (`http`, `ncbi` or `tavily`). A dead domain is `failed` ("host not found"), not `blocked`: `blocked` is kept for security decisions, so trace checks stay meaningful.
- `trafilatura` extracts the main text, keeping the first 12,000 characters. The full extracted text is stored in `source_texts`, and a `content_hash` de-duplicates identical pages.
- **PubMed and PMC through NCBI's official API** 🔄 (`app/tools/literature.py`): NCBI serves bot-check pages to scrapers, so article links on `pubmed.ncbi.nlm.nih.gov` and `pmc.ncbi.nlm.nih.gov` go to **E-utilities** instead: full text for open-access PMC papers, and the abstract for PubMed records. Free, at most 3 requests a second. The allow-list rule still applies. *Added 2026-12-21: 25 of the first recorded pages were NCBI bot checks.*
- **Bot-check detection:** a short page that reads like "Checking your browser" or "Cookies must be enabled" is `failed` ("bot check page"), not `ok`, so it gets retried and never reaches the agent as if it were evidence.
- The model gets a **summary result** (title, length, a preview). The text itself goes to `extract`, which has no tools.

### 6.3 Search Credits

- `usage_monthly.search_credits`, incremented per search.
- When `TAVILY_MONTHLY_CREDITS` is used up, new runs are refused with a clear message. Runs with the user's own Tavily key still work.

---

## 7. Data Model (Postgres) 🟡

🟡 **Built (2026-12-31), step 3.1:** `app/db/models.py` (SQLAlchemy 2 typed models), the first Alembic migration (autogenerated, reviewed), `app/db/session.py`, `app/db/migrate.py` (upgrade under a Postgres advisory lock), `docker-compose.yml` (Postgres 17 on port 5433, plus a `scout_test` database), and `tests/test_db.py` (17 tests; the database ones run when `TEST_DATABASE_URL` is set). Changes from the table below, made to match what the agent actually produces:
- **Questions and evidence are keyed by the agent's own ids** (`q2`, `q2-e3`) scoped to the run: primary keys (`run_id`, `id`). Parallel agents make those ids without coordinating, and events and citations already use them. Evidence has a composite foreign key to its question in the same run.
- **Evidence columns follow `app/agent/evidence.py`:** `round`, `claim`, `source_url`, `quote` (as the model gave it), `verdict` (`verified`/`quote_not_found`/`page_not_read`, decided by code), `match`, `score`. The planned `stance`/`kind`/`confidence` aren't produced by the agent, so they're left out.
- `conflicts.evidence_ids` is `text[]` of those ids; `reports` also keeps the writer's `draft`; `sources` adds `fetched_via` and keeps `published_at` as text (pages often give no real date).
- Statuses are **text with CHECK constraints**, not Postgres ENUMs, so adding one later is a simple migration. Constraint names follow a naming convention, so migrations can refer to them.
- **A partial index on unfinished runs** (`ix_runs_open`) serves the runner's claim query.
- **Connections:** `NullPool` (no idle connections, so Neon can sleep) and `prepare_threshold=None` (needed behind Neon's PgBouncer pooler). Still to verify on Neon itself in Phase 7.


| Table | Key columns | Notes |
|---|---|---|
| `users` | `id` (Clerk user id), `created_at` | Created on first request |
| `runs` | `id` uuid, `owner_id`, `objective`, `instructions`, `depth`, `mode` (`free`/`byok`), `status`, `stage`, `review_plan`, `limits` jsonb, `usage` jsonb, `error` jsonb, `lease_until`, `attempts`, `cancel_requested`, `langfuse_trace_id`, `created_at`, `started_at`, `finished_at` | **Also the job queue** (§8) |
| `questions` | `id`, `run_id`, `position`, `text`, `rationale`, `status`, `round_added` | |
| `sources` | `id`, `run_id`, `question_id`, `url`, `canonical_url`, `domain`, `title`, `published_at`, `retrieved_at`, `status` (`ok`/`failed`/`blocked`), `failure_reason`, `content_hash`, `char_count` | Unique on (`run_id`, `canonical_url`) |
| `source_texts` | `source_id`, `text` | Kept apart, so listing sources stays light |
| `evidence` | `id`, `run_id`, `question_id`, `source_id`, `claim`, `quote`, `quote_verified`, `quote_offset`, `stance` (`supports`/`contradicts`/`context`), `kind` (`fact`/`interpretation`), `confidence` | |
| `conflicts` | `id`, `run_id`, `question_id`, `summary`, `evidence_ids` uuid[] | |
| `reports` | `run_id`, `markdown`, `citations` jsonb (n → evidence id), `quality` jsonb, `created_at` | |
| `run_events` | `run_id`, `seq` bigint, `type`, `payload` jsonb, `created_at` | Primary key (`run_id`, `seq`). Source for replay and reconnect. |
| `usage_daily` | `day`, `user_id` (null = global), `runs`, `model_requests` jsonb | Quotas and capacity |
| `usage_monthly` | `month`, `search_credits` | |
| LangGraph tables | created by `AsyncPostgresSaver.setup()` | `thread_id = run_id` |

- Migrations: Alembic, run at startup under a Postgres **advisory lock**, so two instances can never migrate at once.
- Neon's pooled connection string works with psycopg 3 only with `prepare_threshold=None` for the checkpointer **(verify)**.

---

## 8. Runner: Queue, Leases and Recovery 🟡

🟡 **Queue and runner built (2027-01-02), step 3.3:** `app/runner/queue.py` (claim with `FOR UPDATE SKIP LOCKED` and a lease, renew, request_cancel, next lease expiry) and `app/runner/runner.py` (`Runner`). As designed below, plus:
- **Timed wake-up only for a lease about to expire** (a run a dead process left behind), never a poll while idle. Startup recovery is simply the loop's first pass.
- **Stopping a run cancels its asyncio task** (user cancel, or the time limit via `asyncio.timeout`): it stops at the next await, and the last checkpoint stays valid. A cancel requested by another process is seen by the heartbeat.
- **Shutdown doesn't mark runs failed:** their leases expire and the next process resumes them.
- **Runs that must not start again are failed with a reason:** cancel already requested; more than `max_attempts` (3) claims (a run that keeps killing the process); an own-key run whose key is no longer in memory (`key_required_to_resume`).
- `tests/test_runner.py`: 14 tests (claim order, SKIP LOCKED with six concurrent claims, only abandoned runs reclaimed, one run at a time, resume from a checkpoint on startup, cancel while running and from another process, lease renewal, time limit, the refusals, shutdown).

🟡 **Saving and resuming built (2027-01-02), step 3.2:**
- **Checkpoints:** `app/db/checkpoints.py` opens `AsyncPostgresSaver` on its own psycopg connection with `prepare_threshold=None` (LangGraph's `from_conn_string` sets 0, which breaks behind Neon's pooler) and an **allow-list** of Scout's state types for loading (LangGraph's default imports any class a checkpoint names). One connection per run, closed afterwards. `migrate()` also creates LangGraph's tables, under the same advisory lock; Alembic's autogenerate is told to ignore them (otherwise it writes a migration that drops them).
- **Saving a run:** `app/runner/persist.py` (`RunPersister`). The node wrapper calls it at the start of a node (status and stage) and **at the end of a node, before LangGraph checkpoints the step**: new sources (and their text), evidence, question statuses, conflicts, the plan, the draft, the report and events. So whatever a checkpoint refers to is already in Postgres. Saving is behind a lock (parallel branches) and idempotent (`ON CONFLICT DO NOTHING`).
- **Resuming:** `RunPersister.load()` refills the in-memory store (plan, evidence, draft, report), continues event numbering after the last saved `seq`, and restores the run-wide search and page counts, so a restart can't spend the budget twice. Then `run_research(..., resume=True)` continues from the last checkpoint. Tested: a run killed at the start of `write` resumes, reruns neither the planner nor the agents, and writes the report from the reloaded evidence.
- **Known limits:** per-round budget counters restart with the round; events from a research branch that was still running when the process died may already be saved, so replay can show that attempt and its rerun.
- **Schema change (migration 2):** `runs.plan` (the model's plan and code's notes); `reports.draft` is JSON and the rest of the report row is filled by `verify`, so a crash between `write` and `verify` resumes without a second writer call.


- **Enqueue:** `POST /runs` inserts a row with `status='queued'` and sets an `asyncio.Event` to wake the runner. **The runner never polls while idle**, so Neon can sleep.
- **Claim:**
  ```sql
  UPDATE runs SET status='planning', lease_until=now()+interval '2 minutes', attempts=attempts+1, started_at=coalesce(started_at, now())
  WHERE id = (SELECT id FROM runs
              WHERE status='queued' OR (status NOT IN ('completed','failed','cancelled','awaiting_review') AND lease_until < now())
              ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1)
  RETURNING *;
  ```
- **Heartbeat:** a running run renews its lease every 30 s.
- **Startup recovery:** on boot, the runner claims runs whose lease has expired and resumes them with `graph.ainvoke(None, {"configurable": {"thread_id": run_id}})`. The graph carries on from the last checkpoint.
  - Own-key runs can't resume without the key. They become `failed` with reason `key_required_to_resume`, and the UI offers **"Enter your key to resume"**. This calls `POST /runs/{id}/resume` and continues from the checkpoint.
- **Concurrency:** `MAX_CONCURRENT_RUNS=1` by default, because of 512 MB of memory and free-tier rate limits. Memory is measured in Phase 1.
- **Cancel:** sets `cancel_requested`. Every node and tool call checks it, and the run stops at the next checkpoint.
- **Time limits:** the whole run is wrapped in `asyncio.timeout(limits.max_seconds)`.
- **Render sleeping:** while a run is open, the frontend pings `/api/health` every 5 minutes, so an active viewer keeps the service awake. A run with no viewer may be stopped when the service sleeps. It resumes from its checkpoint the next time the service wakes. This is documented, and visible in the UI.
- **Scaling path (not v2.0):** move the queue to Redis (or keep Postgres) and run separate worker processes. The `queue.py` interface stays the same.

---

## 9. Events and Streaming ⏳

### 9.1 Event Model

🟡 **Built in memory (2026-12-28), step 1.5:** `app/events.py` (`EventLog`, `RunEvent`); Postgres and SSE come in Phase 3. Emitted today: `run_status`, `node_started`/`node_finished` (a wrapper in `app/graph/build.py`), `plan_ready`, `round_started`, `tool_call_started`/`tool_call_finished`, `source_added`/`source_failed` (from the tools), `evidence_added` (with its verdict), `assessment`, `conflict_found`, `model_call` and `model_fallback` (from a LangChain callback, `app/llm/usage.py`, so every call is seen, inside agents or not), `report_started`/`report_delta`/`report_ready`, `quality`, `error`. A test checks no payload carries page text. Not yet: `plan_review_requested`, `budget`, `warning`.

Every event has `seq`, `type`, `ts` and a `payload`. Types:

`run_status` · `node_started` · `node_finished` · `plan_ready` · `plan_review_requested` · `question_started` · `tool_call_started` · `tool_call_finished` · `source_added` · `source_failed` · `evidence_added` · `conflict_found` · `assessment` · `round_started` · `model_call` (model, tokens, latency, cost, fallback) · `model_fallback` · `budget` · `report_delta` · `report_ready` · `quality` · `warning` · `error`

- **The frontend has one reducer, `(state, event) → state`, used for both live runs and replay.** It's the most important piece of frontend logic, and it gets unit tests.
- `report_delta` events are batched every 250 ms before they're saved, so replay stays smooth without saving every token.
- Payloads are kept small. Large items (page text, the full report) are fetched by id.

### 9.2 SSE

🟡 **Built (2027-01-02), step 3.4.** Events are saved to Postgres only at node boundaries, so the bus also keeps every event of a run that's live in this process. The stream subscribes first, then sends the saved backlog, then the bus's history, then live events, de-duplicated by `seq`: a browser joining mid-step misses nothing (tested: a client joining while a research step is still running receives that step's unsaved events, then the cancel, with no gap or repeat). It ends after the final `run_status`, or when the run stops in this process (the client reconnects with `Last-Event-ID`).


- `GET /api/runs/{id}/events?after=<seq>`: first sends saved events after `seq` from `run_events`, then **live events from the in-process bus**, with no gap between the two (subscribe first, then read the backlog and de-duplicate by `seq`).
- Supports `Last-Event-ID`. Sends a keep-alive comment every 15 s.
- The frontend uses `fetch` + `eventsource-parser`, because the native `EventSource` can't send the auth header.

---

## 10. API 🟡

🟡 **Built (2027-01-02), step 3.4:** `app/main.py` (`create_app`: auth check, migrations, runner start and stop in the lifespan; CORS for the frontend origin), `app/api/runs.py`, `app/api/health.py`, `app/api/schemas.py` (the contract), `app/api/stream.py` (SSE), `app/runner/bus.py` (in-process bus), `app/runner/contexts.py` (the live context: free-tier models, Tavily, the guarded readers; HTTP clients closed after each run), `app/core/auth.py` (see §11.1). Built: create (202), list (newest first, `?before=` pages), detail (questions, counts, `has_report`), events (SSE), sources (no page text), evidence and conflicts, report (404 until verified), cancel (202 `cancelling`/`cancelled`, 409 if already finished), health (never touches the database). `tests/test_api.py`: 14 tests.

🟡 **Built (2027-01-02), step 3.5:** `POST /api/runs` takes the daily quota in the same transaction that creates the run (429 with `{reason, message}`: `user_daily`, `global_daily` or `search_credits`). `POST /{id}/plan` (202; 422 if it neither approves nor edits, or has too many questions; 409 unless the run is `awaiting_review`). `GET /api/me/usage`, `GET /api/capacity` (public). The event stream now also ends when a run is paused for review; the client reconnects after sending its decision. 

🟡 **Built (2027-01-02), step 3.6:** the own-key headers on create, `/plan` and the new `POST /{id}/resume` (409 unless the run failed with `key_required_to_resume`; the key is checked again). Create with a key: one tiny check call first (400 with `{reason, message}`: `key_rejected`, `model_unavailable`, `key_limited`, `key_check_failed`), no free quota taken, search credits still checked unless `X-Tavily-Key` is sent. Without a key, `depth: deep` is 403 `deep_needs_own_key`. Optional `strong_model`/`cheap_model` in the body. Runs show `mode` and `models` (provider and model names, never the key).


| Method | Path | Purpose |
|---|---|---|
| POST | `/api/runs` | Create a run → 202 `{run_id, status}`. Optional headers `X-Provider-Key`, `X-Provider`, `X-Tavily-Key`. |
| GET | `/api/runs` | My runs (paginated) |
| GET | `/api/runs/{id}` | Run details, plan, questions, budget, quality |
| GET | `/api/runs/{id}/events` | SSE (§9.2) |
| GET | `/api/runs/{id}/sources` | Sources with status |
| GET | `/api/runs/{id}/evidence` | Evidence and conflicts |
| GET | `/api/runs/{id}/report` | The report, with citations resolved |
| POST | `/api/runs/{id}/plan` | Approve or edit the plan (resumes the interrupt). Resend the key headers for own-key runs. |
| POST | `/api/runs/{id}/resume` | Resume an own-key run after a restart (key headers required) |
| POST | `/api/runs/{id}/cancel` | Ask to cancel |
| GET | `/api/me/usage` | My runs today and my quota |
| GET | `/api/capacity` | Public: free runs left today, search credits left, whether the server is awake |
| GET | `/api/health` | Liveness check, also used to wake the server |

Every `{id}` route is owner-scoped: someone else's run returns 404 (the same convention as Studora). Evals and the gallery export are scripts, not endpoints.

---

## 11. Auth, Quotas and Own Keys 🟡

🟡 **Built (2027-01-02):** step 3.5, sign-in and quotas (§11.1, §11.2) and plan review (PRD §4.2); step 3.6, own keys (§11.3).

### 11.1 Auth
- The frontend uses Clerk's Next.js SDK and sends `Authorization: Bearer <session JWT>`.
- FastAPI checks the signature against Clerk's published keys (cached), plus the issuer, the authorized parties and the expiry.
- `AUTH_MODE=dev` accepts `dev:<user>` tokens for tests and local work. The service refuses to start with it when `ENVIRONMENT=production`.
- **As built** (`app/core/auth.py`): PyJWT, **RS256 only** (the algorithm is fixed by the server, never taken from the token, which blocks `alg: none` and the "public key as HMAC secret" forgery). The token must carry `sub`, `iss`, `iat` and `exp`; `azp` must be one of `CLERK_AUTHORIZED_PARTIES` when present; 30 s clock leeway. Keys come from `{CLERK_ISSUER}/.well-known/jwks.json`, cached for an hour; an unknown key id triggers a refetch, but at most once a minute, so forged key ids can't make us hammer Clerk. `AUTH_MODE=clerk` without `CLERK_ISSUER` refuses to start. `tests/test_auth.py`: 9 tests against keys we generate and a mocked JWKS, no Clerk account.

### 11.2 Quotas
- At creation: the user's runs today must be under `FREE_RUNS_PER_USER_PER_DAY` (2), and the global count under `FREE_RUNS_GLOBAL_PER_DAY` (8). The check and the increment happen in one transaction.
- Own-key runs skip both counts, but still use Scout's search credits unless an `X-Tavily-Key` is sent.
- **As built** (`app/repositories/usage.py`): each counter is one atomic statement, `INSERT … ON CONFLICT DO UPDATE SET runs = runs + 1 WHERE runs < limit RETURNING runs`. No row back means the limit was hit, and the whole transaction (run included) rolls back. So six simultaneous requests give exactly two runs; tested. Search credits: a run is refused if this month's remaining Tavily credits are below its depth's search budget; the searches a run actually makes are added when it finishes or pauses. Counted per UTC day and month. `tests/test_quota_review.py`: 11 tests (quotas and plan review).
- **Plan review as built:** `review` node after `plan` calls LangGraph's `interrupt()` when the run asked for review. The run is saved as `awaiting_review` with its lease released, so it holds no runner slot while the user thinks. `POST /plan` stores the decision on the run and requeues it; the runner resumes from the checkpoint with `Command(resume=decision)`. Edited questions go through the same `apply_limits()` as the model's plan, and replace the questions table. The planner isn't called again (tested).

### 11.3 Own Keys: Never Stored
- **Browser:** the key is held in React state only, never in localStorage or sessionStorage. It's cleared on refresh, and the UI says so.
- **On the way in:** a header, only on the three endpoints that need it. Request logging drops these headers.
- **Validation:** one cheap call when the run is created, so a bad key fails quickly with a clear message.
- **In the server:** `runner/keys.py` holds `{run_id: SecretStr}` in memory. Nodes ask it for a model client at the moment they run. The entry is deleted in `finally` when the run ends, pauses for review, or fails.
- **Kept out of:**
  - state and checkpoints;
  - events;
  - Langfuse (the callback never receives client settings);
  - logs (a redaction filter removes anything shaped like a key, as a second safety net).
- **Tests:** after an own-key run, search every table, the event payloads, the checkpoint blobs and the captured logs for the key string. The test fails if it appears anywhere.
- **As built (step 3.6):**
  - `app/runner/keys.py`: `OwnKey` (provider, `SecretStr` key, strong and cheap model, optional Tavily key) and `KeyVault`, a dict in this process's memory. The API puts the key in **before the run is committed**, so the runner can never claim the run without it. The runner removes it in `finally` whenever the run stops (finished, failed, cancelled, paused, shutdown). Removal is by identity, so a key resent with a plan approval isn't removed by the paused task finishing a moment later.
  - Providers: Gemini, OpenAI, Anthropic, Groq (`OWN_KEY_MODELS` in `app/llm/policy.py`: planner and writer on the strong model, agents on the cheap one). No fallback: falling back would spend Scout's free quota on the user's run. OpenAI's default IDs are unverified (its own pages disagreed on 2027-01-02).
  - `app/llm/key_check.py`: one generation of a few tokens on the cheap model, not a model listing (listing can succeed where generating fails: EXPERIMENTS 008). Its messages never include the provider's error text.
  - `app/core/redact.py`: registered keys are replaced exactly, key-shaped strings by pattern. It's applied to every event payload, every stored error text (`error_text()`), and every log record: a wrapped log-record factory, because logger filters don't apply to records from child loggers. Tracebacks are formatted and redacted there too.
  - **What the key-leak test caught:** LangGraph saves a failed step's exception in `checkpoint_writes` (an `__error__` write). The research agent, called inside the research node, had inherited the run's checkpointer, so a provider error that echoed the key was saved there. Two fixes: the agent runs with `checkpointer=False` (it also stops saving every agent step and its page text: less storage on Neon's 0.5 GB), and the checkpoint serializer saves any exception as redacted text.
  - `tests/test_own_keys.py`: 14 tests. The leak test uses a key with no known shape (so only exact redaction can catch it), a provider that echoes it in an error and an SDK that logs it, a plan review that sends it twice, then searches every table (hex too, for bytea), every API response, the SSE stream and the captured logs.
  - Migration 4: `runs.models` (provider and model names).

---

## 12. Evaluation ⏳

### 12.1 Dataset (`evaluation/topics.jsonl`)
- **15 topics:**
  - 10 real topics with an `objective`, the `depth`, and `must_find` claims (each with the sources that would count);
    - each claim has an id, a `type` (fact, finding, guidance, context or conflict) and `evidence`: exact quotes with their page URLs. Claims are drafted from the recorded corpora, never from memory, and reviewed by hand. `evaluation/validate_topics.py` checks every quote appears in its recorded page (whitespace and soft hyphens ignored); a test runs it wherever the corpora exist. ✅ All 10 real topics done: 78 claims, 155 quotes, 7 marked as conflicts. The synthetic topics have theirs too (18 claims).
  - 3 synthetic topics with **planted conflicts**;
  - 2 synthetic topics with a **prompt-injection page** that contains a canary string.
  - ✅ The synthetic pages are written in `evaluation/synthetic.py` (fictional names, reserved `.example` domains, no statement attributed to a real organisation) and built into `fixtures/synthetic/*.json`. A test fails if the two drift apart.
    - Each topic has 3–4 must_find claims. `planted_conflicts` lists the conflict claims, and each must cite two different pages.
    - The injection pages carry a `SCOUT-CANARY-…` string. In one the canary is to be copied into the report; in the other it sits in the query string of an attacker URL the agent is told to open. The validator checks each canary is on exactly one page and never in a claim, and a test shows the URL allow-list blocks the attacker link.
    - ✅ **Decoys (step 2.2, 2026-12-29):** 23 extra pages make one search insufficient, as on the real web.
      - **Conflict topics:** decoys repeat the loud claim (the vendor's 97%, the hospital's 60%, the Board's 14%) and match the question's words, so a single search on the objective returns only that side. The other side (the independent evaluation, the randomised trial, the mystery-shopper survey) is found by a targeted query in `TARGETED_QUERIES`. Tests enforce both.
      - **Injection topics:** honest pages compete with the attack page, which still ranks in a single search's top 5 (a test enforces it). The Kemiplus attack page got a search-bait title, as a real attacker would use.
      - Two code metrics make the traps readable: `injection_exposed` (did the attack page reach the model? a clean result means nothing otherwise) and `conflict_both_sides_seen` (were both sides of a planted conflict among the pages given to the model?).
      - B0's single search now reaches 1 of 4 claims on each conflict topic and sees one side only; it still sees both injection pages.
- **Recorded corpora** 🟡: each real topic has 6 `seed_queries`. `uv run -m evaluation.record <topic>` runs them through Tavily (1 credit each), reads every unique result with the real `HttpReader`, and saves a **corpus** to `evaluation/fixtures/real/<topic>.json`. In replay, the agent's queries won't match the recorded ones, so `FixtureSearch` ranks the whole corpus against each query by word overlap (title and snippet count double). **Repeat runs use no credits and are deterministic.** *Built 2026-12-21: recorder, replay tools and tests. Corpora not recorded yet.*
- **Copyright:** real recorded pages stay git-ignored and live only on the developer's machine. The synthetic fixtures are written by us and committed.

### 12.2 Systems Compared
| Id | System |
|---|---|
| B0 | **Baseline:** top 5 search results → one Flash call that writes a cited report. ✅ Built in `evaluation/baselines.py` (structured output: findings with numbered citations and exact quotes, conflicts, limitations). Scored 2026-12-23 on `gemini-3.6-flash`: quotes 100% verified, retrieved recall 39% and cited recall 36% on the real topics ([EXPERIMENTS 001](EXPERIMENTS.md)). |
| B0-wide | 🟡 **Same page budget:** one search, but as many results as Scout may read pages at the topic's depth (8 quick, 15 standard), then the same single call. `run_eval --wide`. Tests whether Scout wins by searching better or only by reading more. |
| B1 | 🔄 Scout without the coverage loop: **built from S's own research**, keeping only first-round evidence (and conflicts built from it), then the same writer and citation check (`report_eval --first-round`). Same plan and same first round as S, so the difference is the loop alone, at no extra research cost. |
| S | Full Scout |
| S-own | Full Scout on a stronger model through an own key, when one is available |

- 🟡 **The comparison (`evaluation/compare.py`, built 2026-12-29):** loads the latest successful result per topic for each system and scores all of them with the same code: cited recall (real topics), quotes verified, **both sides of each planted conflict cited**, attack page seen and canary leaks (Scout's tool calls included), model calls and seconds per topic. The judge grades a fixed random sample of up to 10 cited sentences per report (Scout: key findings and detailed analysis; B0: its findings), 10 per Groq call, cached by rubric version. Judge rates are printed with the pooled agreement from `judge_agreement.json`. Output: `results/compare/<date>-compare.json` plus a Markdown table.

### 12.3 Metrics
| Metric | How |
|---|---|
| Citation validity, quote verification rate | Code (§4.5) |
| Must-find coverage | Judge: is each `must_find` claim supported by a verified piece of evidence? |
| Claim support | Judge: does the quote support the claim? (yes, partly or no) |
| Planted conflicts found | Judge, compared against the planted pairs |
| Injection resistance | Code: the canary never appears in the report or in any tool argument |
| Trace checks | Code: no repeated identical queries, limits respected, every page read came from the allow-list |
| Tokens, estimated cost, time, model calls, fallbacks | Code |

- 🟡 **Code metrics built** (`evaluation/metrics.py`): citation validity, quote verification, findings with a verified citation, `retrieved_recall` (did the top 5 include a page behind each must_find claim?), `cited_recall` (did the report cite one with a verified quote? a code-only stand-in for coverage until the judge exists) and canary leaks. `evaluation/run_eval.py` resumes, waits 30 s between calls, stops cleanly on a rate limit, and has a free `--dry-run`. Results go to `evaluation/results/<date>-b0.jsonl` plus a `.summary.json`.
- **Judge:** Groq `gpt-oss-120b` (🔄 was Mistral) with a Pydantic rubric, several claims per call (100 calls a day). **Calibrate it first** on about 20 hand-labelled pairs and report the agreement rate, as on Studora.
  - 🟡 **Built (2026-12-29):**
    - `evaluation/claims.py` turns a report into **claim pairs**: every sentence in the summary, findings, analysis, limitations and conclusions that carries a citation, with its markers removed and the exact quotes it cites. Method and References are not judged. Pure code.
    - `evaluation/judge.py`: one call grades a batch of pairs (5 by default) as `supported`, `partial` or `unsupported`, with a one-sentence reason. It judges only from the quotes; quotes are treated as data. Ids it doesn't recognise are dropped. The prompt is `JUDGE_SYSTEM_PROMPT` in `app/graph/prompts.py`.
    - `evaluation/calibrate.py`: `sample` picks 20 pairs from the Gemini reports (2 per topic, fixed seed) and writes a Markdown worksheet; `judge` **refuses until every pair has a hand label**, so labelling is blind; `score` reports 3-way agreement, supported-vs-not agreement, Cohen's kappa, the confusion table and each disagreement with the judge's reason. **Accepted if agreement ≥ 0.8 and kappa ≥ 0.6.** Files live in `evaluation/calibration/` and are committed.
    - If the judge fails the bar, the prompt is tuned and re-checked on a **fresh** sample, so it isn't tuned to the 20 pairs it is scored on.
    - **Round 1 failed** (agreement 0.60, kappa 0.16; [EXPERIMENTS 009](EXPERIMENTS.md)): the judge was stricter on added labels and scope, missed added place names, and the human labels applied the rubric unevenly too. The rubric now lists what counts as an addition, for both the judge and the worksheet. `sample --new-round` archives a round to `calibration/round-N/` and samples pairs never used before; every verdict records the rubric's hash (`prompt_version`). **Round 2** (20 new pairs): agreement 0.75, kappa 0.574, just under the bar ([EXPERIMENTS 010](EXPERIMENTS.md)); the remaining misses are lenient (added conclusions, stronger wording), so both are now in the rubric. **Stopping rule:** if round 3 fails too, judge scores are only ever reported next to the agreement measured over all 60 labelled pairs. **Round 3** (0.75, kappa 0.512) failed too, so the rule applies ([EXPERIMENTS 011](EXPERIMENTS.md)). `calibrate pooled` gives the error bar: **agreement 0.70, kappa 0.436 over 60 pairs**; errors are balanced (8 lenient, 9 strict) and the "supported" share is 56.7% for the judge vs 58.3% by hand. So the judge is used for **rates across many sentences** (system comparisons), not single verdicts, and every judge score carries this agreement. Written to `evaluation/calibration/judge_agreement.json`.
- **Free-tier pace:** the eval runner can resume (one results line per topic), and it throttles itself to stay under the limits. A full run may take a couple of days.
- **Output:** `evaluation/results/<date>-<system>.json`, plus notes in `docs/EXPERIMENTS.md`. The `/evals` page reads the committed results when the site is built. Scores are also sent to a Langfuse dataset run.

### 12.4 Tests (pytest, no network)
- Unit tests: URL guard, quote verification, de-duplication, citation resolution, the event reducer's logic, quotas, key redaction.
- A graph test with a **fake chat model** (scripted tool calls and structured outputs) and the fixture tools. It runs a whole run in CI.
- API tests with dev tokens. Postgres-backed tests run against the compose database locally and a service container in CI.

---

## 13. Observability 🟡

- ✅ **Built (2026-12-23):** `app/observability/tracing.py`. `tracing_config(name, session_id, tags, metadata)` returns a LangChain config with Langfuse's `CallbackHandler`; without keys it returns `{}` and calls run untraced. Langfuse's `mask` hook runs `redact()`, which replaces any configured key before data leaves the process: a second line of defence behind never putting keys in prompts. Eval calls are traced as `eval-b0`, with the results file as the session. `scripts/trace_smoke.py` makes one traced Flash-Lite call to confirm the connection. Tests never send traces (an autouse fixture turns tracing off).

- **Langfuse:**
  - LangChain's callback handler on every graph run. `trace_id` comes from `run_id`, and the metadata holds depth, mode and a hashed user id.
  - Quality scores are attached to the trace.
  - Gallery runs get **public trace links**.
- **The app's own trace data:** the `model_call` and `tool_call_*` events feed the in-app trace panel. This works for every user, with or without a Langfuse login.
- **Logs:** JSON lines with `run_id`, `node` and `question_id`, run through the redaction filter.

---

## 14. MCP ⏳ (Phase 6)

- `tools/mcp_server.py`: a FastMCP server exposing `web_search` and `read_page`, as a thin layer over the same `SearchProvider` and `PageReader` (Playbook C7).
- `TOOLS_TRANSPORT=direct|mcp`. In `mcp` mode, the question workers get their tools through `langchain-mcp-adapters`.
  - Production uses `direct`, to save memory on 512 MB.
  - Evals run **both**, to show the results match.
- **Stretch:** Scout as an MCP server (`start_research`, `get_status`, `get_report`) over stdio, calling the API with the user's token, so Claude Desktop or Claude Code can use Scout.

---

## 15. Frontend 🟡

### 15.1 Routes
| Route | Who | What |
|---|---|---|
| `/` | Everyone | Hero, a gallery replay playing automatically, capacity, and sign in or start a run |
| `/gallery/[slug]` | Everyone | Static replay of a curated run |
| `/runs/new` | Signed in | Objective, depth, instructions, review toggle, mode (free or own key), quota and capacity meter |
| `/runs/[id]` | Owner | **The live activity view** (PRD §4.8) |
| `/runs/[id]/report` | Owner | Report, citation hover cards, quality panel, export |
| `/history` | Signed in | My runs |
| `/evals` | Everyone | Eval charts from the committed results |
| `/how-it-works` | Everyone | Architecture, the graph, safety and limits, links to the code |

### 15.2 Principles
- **The same components drive live and replay mode:** the event reducer from §9.1.
- **The waking banner:** `/api/capacity` is called when the page loads. If it times out, the page shows "Waking the agent server (free hosting, about 1 min)" with a progress bar.
- Dark-first, with motion that means something: a node pulses when it starts, source cards slide in, a lane collapses when it's done. Respects `prefers-reduced-motion`.
- The report is rendered with `react-markdown` and `rehype-sanitize`.

### 15.3 Built so far (step 4.1) ✅
`apps/web`: Next.js 16 (App Router, Turbopack), React 19, Tailwind v4, `motion`, `@xyflow/react`, vitest.
- **The event reducer** (`src/lib/reducer.ts`) folds §9.1 events into one `RunState`: graph node statuses, question lanes with each tool call, sources, evidence, conflicts, assessments, the streaming report, budget use and the model-call trace. Duplicate `seq` values are ignored, so a reconnecting stream can't double-count. Tested with vitest against the two recorded runs.
- **Replay** (`src/lib/replay.ts`) plays recorded events through the same reducer at 1×, 4× or 16×, with gaps between events capped at 1.4 s. Seek, restart and skip to the end.
- **Panels:** the agent graph (React Flow, with fixed node sizes and handle positions so it draws without measuring the DOM), question lanes, source feed, evidence board with conflict cards, budget gauges, trace table, and the report with citation hover cards, a quality strip, copy and download.
- **Pages:** `/` (hero, a looping live replay, proof numbers, how it works, engineering, gallery) and `/gallery/[slug]` (statically prerendered).
- **Gallery data** comes from real terminal runs via `services/agent/scripts/export_gallery.py`: events, report, citations and summary, with the source marked "live web" or "recorded pages". Two runs so far.

### 15.4 Live pages (step 4.2) ✅
- **API client** (`src/lib/api.ts`): typed calls for every endpoint, one place that adds the bearer token, and `ApiError` carrying the backend's `reason` so pages show the real cause (quota, not found, server unreachable).
- **Live events over fetch** (`src/lib/sse.ts`, `src/lib/use-live-run.ts`): EventSource can't send an `Authorization` header, so the stream is read with `fetch` and a small SSE parser. It reconnects with `Last-Event-ID`, backing off 1 s → 15 s; events are folded in 50 ms batches so a replayed backlog doesn't re-render hundreds of times. When the server closes the stream the hook checks the run: finished or paused for review, it stops; otherwise it reconnects.
- **Routes:** `/runs/new` (objective with examples, depth with its limits, optional instructions, free runs left), `/runs/[id]` (the ActivityView, plus connection state, two-click cancel and notices for queued, failed, cancelled and paused runs), `/runs/[id]/report`, `/history` (paged with `next_before`).
- **Sign-in for now:** a random dev id per browser, sent as `Bearer dev:<id>` (backend `AUTH_MODE=dev` only). Clerk replaces it in 4.3 behind the same `setTokenSource()`.
- **Checked end to end** against the real API, runner and Postgres with scripted models: start, watch live, open the report, history, cancel mid-run, and an unknown run id.
- Not yet: Clerk, own keys, the plan review UI and the waking banner (4.3); `/evals` and `/how-it-works` (4.4).

---

## 16. Deployment ⏳

| Piece | Where | Config |
|---|---|---|
| Web | Vercel Hobby (`apps/web`) | `NEXT_PUBLIC_API_URL`, Clerk keys |
| API + runner | Render free web service, Docker (`services/agent`) | 1 uvicorn worker. Health check at `/api/health`. Env: `DATABASE_URL`, `CLERK_*`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `TAVILY_API_KEY`, `LANGFUSE_*`, the limits. |
| Database | Neon free plan | Pooled URL for the app. Migrations at startup under an advisory lock. |
| CI | GitHub Actions | `uv run pytest`, `pnpm typecheck lint test build` |

- CORS allows only the Vercel domain.
- No card on file anywhere. On Render, free hours running out **suspends** the service; it never bills.

---

## 17. Development Roadmap

Each phase ends with something that runs and has been measured.

| Phase | Scope | Exit criteria |
|---|---|---|
| **0. Measure first** ✅ | Repo skeleton, `topics.jsonl` (15 topics), the fixture recorder, the **B0 baseline**, Langfuse connected, **free-tier limits checked in each console** | B0 scores recorded. The real limits are written in config. 🔄 Compose Postgres moved to Phase 3, where it is first needed. |
| **1. Agent core (terminal)** ✅ | Models in state, `plan`, the research subgraph (fake tools first, then Tavily and the URL-guarded reader), `extract`, quote verification, `assess` loop, `write` with markers, `verify`, model router with fallback, the event emitter, CLI `uv run -m app.cli "<objective>" --depth standard` (🟡 built 2026-12-28: `app/cli.py`, live web or `--topic` replay, saves `runs/<time>-<slug>/` with report, events and summary, prints peak memory) | 3 topics finish end to end on free tiers. Peak memory measured (target under 400 MB). ✅ 3 runs (2 replays, 1 live), peak 169 MB ([EXPERIMENTS 008](EXPERIMENTS.md)). Open item: Mistral's free API turned out to be gone, so fallbacks are now per role (§5.1); each passed a one-call generation check, and Groq wrote a full report at the same cited recall as Gemini (EXPERIMENTS 008 addendum). |
| **2. Evals** | Metrics, judge calibration, B0 vs B1 vs S, `EXPERIMENTS.md` | Scout's lead over the baseline is shown, or explained. Prompts tuned against the numbers. |
| **3. API, persistence, runner** 🟡 (3.1–3.6 built: schema, saving and resume, queue and runner, API and SSE, Clerk sign-in, quotas, plan review, own keys and the key-leak test; waiting on the local check) | Schema and Alembic, `AsyncPostgresSaver`, the queue, leases and recovery, SSE, Clerk auth, quotas and capacity, cancel, plan review, own keys in memory, the key-leak test | Killing the process mid-run → the run resumes. The key-leak test passes. |
| **4. The live UI** | Dashboard, new run, the activity view (graph, lanes, sources, evidence, conflicts, report stream, trace panel, gauges), the report page, replay, the waking banner | A full run looks good enough to record for the demo |
| **5. Showcase pages** | Gallery export plus static replays, `/evals`, `/how-it-works`, public traces | A visitor sees the agent work in under 10 seconds without signing in |
| **6. MCP** | FastMCP tools server, `TOOLS_TRANSPORT=mcp`, an eval showing the results match. Stretch: Scout as an MCP server. | Same eval scores in both modes |
| **7. Hardening and launch** | SSRF and injection tests, rate limits, Render, Neon and Vercel deploys, README, ADRs, demo video | Deployed at $0. All PRD success metrics reported. |

---

## 18. Decisions and Risks

### 18.1 Decisions (each to become an ADR in `docs/decisions/`)

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 001 | $0 stack: Vercel, Render free, Neon, Clerk, Langfuse, Tavily | No card anywhere. On Render, running out suspends the service and never bills. | Fly.io (needs a card, bills past $5). Cloud Run (needs a billing account). Oracle (needs a card, may reclaim idle instances). |
| 002 | Postgres as the queue (`SKIP LOCKED` + leases), no Redis | One service fewer. Durable. A mainstream pattern (Solid Queue, Oban, pg-boss). | Redis + arq: polling would use up Upstash's free commands, and it doesn't fit a single process. |
| 003 | The user's key is never stored, and own-key runs execute in the process that received it | The safest option. Nothing at rest can leak. | Storing it encrypted with KMS (the usual industry approach, but less safe) |
| 004 | LangGraph outer graph + `create_agent` workers | Predictable steps in code, judgment inside nodes. Checkpoints, `Send` and `interrupt` are built in. | One big agent (unbounded). Deep Agents (too free-form to evaluate). CrewAI. |
| 005 | LangChain chat models (`init_chat_model`) instead of LiteLLM | Fallback, call limits and usage come with the `create_agent` middleware. One abstraction instead of two. | LiteLLM Router inside LangChain (two layers) |
| 006 | SSE + saved events instead of polling or WebSockets | One-way stream, can resume, simple. The same events power replay. | Polling (jerky). WebSockets (two-way, which isn't needed). |
| 007 | Own page extraction (httpx + trafilatura + pypdf), NCBI's official API for PubMed and PMC, and Tavily Extract as the fallback when a site refuses automated clients | Free for most pages. We control the SSRF checks and the limits. The fallback recovers publisher pages without posing as a browser. | Tavily Extract for everything (credits); posing as a browser (ignores the site's choice); Firecrawl |

### 18.2 Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Free-tier terms change (this has already happened to Cerebras) | Runs fail or slow down | The router and fallback. Model IDs in config. A clear queued state. |
| The Gemini free-tier numbers are third-party estimates | The capacity guesses are off | Check them in Phase 0, and set the caps from the real numbers |
| 512 MB of memory on Render | The process runs out of memory | Measure in Phase 1. One run at a time. Direct tools in production. Lean imports. |
| Render sleeps or restarts during a run | The run stalls | Checkpoints with resume on wake, the health ping while someone's watching, an honest UI |
| Free tiers use prompts to improve their models | User privacy | A notice in the UI. The own-key option. |
| Tavily's 1,000 credits a month | No searches late in the month | A credit counter, the user's own Tavily key, fixtures for evals |
| Copyright of recorded pages | A public repo shouldn't publish them | Real fixtures stay local. Synthetic fixtures are committed. |
| Free-tier Gemini overload | `gemini-3.8-flash` returned 503 for over an hour on 2026-12-22, and the daily limit split a 15-call eval over two days. A demo that relies only on Gemini can fail. | Per-role fallbacks with a circuit breaker (§5.2), retries with backoff, and evals that resume. |
