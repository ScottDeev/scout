# Scout: Product Requirements Document

| | |
|---|---|
| **Version** | 2.0 (replanned for a $0 budget on an industry-standard stack, 2026-12-19) |
| **Previous version** | 1.0, the first draft (Firebase, polling, Gemini only) |
| **Product category** | Autonomous AI research agent |
| **Primary objective** | AI engineering portfolio project |
| **Budget** | **$0 a month.** Free tiers only, and no card on file anywhere. |
| **Companion document** | [Technical Specification](TECH_SPEC.md) |

**How to read this document.** Each requirement carries a status:

| Status | Meaning |
|---|---|
| ✅ **Done** | Built, tested and working as written. |
| 🟡 **Partial** | Some of it is built. The note says what's missing. |
| 🔄 **Changed** | Built differently from this plan. The note says what changed and why. |
| ⏳ **Planned** | Not built yet. The note says which phase. |

Nothing is built yet, so every requirement starts as ⏳. The roadmap phases are in [the Technical Specification, §17](TECH_SPEC.md#17-development-roadmap).

### What changed since v1.0

| Area | v1.0 | v2.0 | Why |
|---|---|---|---|
| **Users** | No sign-in | Sign-in with Clerk. Visitors who aren't signed in see the gallery, the evals and "How it works". | Quotas need an identity. Recruiters shouldn't have to sign up to see the agent work. |
| **Models** | Gemini only | Free tiers behind a router (Gemini Flash and Flash-Lite, with Groq and a second Gemini model as fallbacks; 🔄 Mistral dropped 2026-12-28, its free API is gone), or **the user's own key**, which is never stored | $0 budget. Free tiers run out, so falling back to another provider is required. |
| **Data and jobs** | Firestore, a simple worker | **Postgres (Neon)** for app data, **LangGraph checkpoints** and **the job queue** | Firebase isn't the norm for AI work. Checkpoints let runs resume after a crash. |
| **Live updates** | Polling every 5 seconds | **Server-sent events** (SSE), with replay from stored events | The UI exists to show the agent working, and polling looks jerky. |
| **Hosting** | Vercel + Render (API and a separate worker) | Vercel + **one free Render web service** (API and runner in one process) | Free Render instances can't run workers. One process also keeps a user's key in memory only. |
| **Page extraction** | Firecrawl | Our own (httpx + trafilatura) | No credits needed. We control safety against server-side request forgery (SSRF). |
| **Statuses** | searching, extracting, analysing, synthesizing | planning, awaiting_review, researching, assessing, writing, verifying | Questions are researched in parallel, so searching and extracting happen together within each question. |
| **Added** | — | Plan review (human-in-the-loop), replay, a public gallery, a quality panel on every report, an evals page, a "How it works" page | The showcase goals (§1.4) |
| **Evaluation** | Phase 5 | **Phase 0:** the eval set, recorded search results and a baseline come first | The Playbook's rule: evaluation before optimization |

---

## 1. Product Overview

### 1.1 Product Description

Scout is an autonomous research agent. Given a research objective, it:

1. writes a research plan;
2. researches each question in parallel, with a small agent per question that decides what to search and which pages to read;
3. checks whether the evidence covers the plan, and runs a bounded follow-up round if it doesn't;
4. writes a structured report in which every finding cites a source, and every citation points to a quote that really appears in that source.

The user watches the whole process live: the workflow graph, each question's searches and page reads, sources arriving, evidence and conflicts, and the report as it's written.

### 1.2 Problem Statement

Researching a complex topic means splitting it into questions, searching many sources, reading them, comparing claims, spotting conflicts and writing it up. General chat assistants can help, but they hide the process. You can't see which sources were read, which claims they support, or what's missing. Scout automates the workflow and keeps it **observable** and **traceable**.

### 1.3 Product Vision

A research agent whose reasoning you can watch and whose findings you can check, built and evaluated the way a production AI team would build it.

### 1.4 Primary Objective: the Showcase

Scout exists to show AI engineering skill. Each skill below must be **visible in the product**, not only in the code.

| Competence | Where it shows | Status |
|---|---|---|
| Agent orchestration (LangGraph: graph, fan-out, loops, checkpoints) | The live graph view, the parallel question lanes | ⏳ Phase 1 |
| Tool calling and agent loops with limits | Each lane's tool-call timeline, the budget gauges | ⏳ Phase 1 |
| Structured outputs and validation | Plan, evidence and report models. Verified-quote badges. | ⏳ Phase 1 |
| Human-in-the-loop | Plan review before research starts | ⏳ Phase 3 |
| Multi-provider model routing with fallback | Model badges and a "fell back" marker in the trace panel | ⏳ Phase 1 |
| Evaluation (deterministic and LLM-judged, against baselines) | The `/evals` page, the quality panel on each report | ⏳ Phase 2 |
| Observability and tracing | The trace panel (calls, tokens, latency, cost), public Langfuse traces for gallery runs | ⏳ Phase 1 |
| Durable background work | Runs survive server restarts and resume from the last checkpoint | ⏳ Phase 3 |
| Streaming | Live events and the report streaming token by token | ⏳ Phase 3–4 |
| MCP | The tools served through a FastMCP server. Scout itself as an MCP server (stretch). | ⏳ Phase 6 |
| Security for agents | Prompt-injection and SSRF defences, each with a test. The user's key is never stored. | ⏳ Phase 3, 7 |
| Cost and rate-limit engineering | Quotas, a capacity meter, a cost meter, behaviour that works within free-tier limits | ⏳ Phase 3 |

---

## 2. Target Users

| User | What they want |
|---|---|
| **Recruiters and hiring managers** (the main audience) | To see the agent work within a minute, without signing up. The gallery replays and the "How it works" page serve them. |
| **Engineers reviewing the project** | Architecture, evals, traces and code. The evals page, public traces and the repo serve them. |
| **Students, developers and professionals** | Real research on a topic. A signed-in account with free runs, or their own key for Deep research. |

---

## 3. Access and Plans

### 3.1 Visitors (not signed in) ⏳

- Browse the **gallery** of curated runs and replay any of them: live graph, lanes, sources and report, at 1×, 4× or skip.
- Read the **evals** page and the **How it works** page.
- Gallery pages are static files on Vercel, so they load instantly even while the backend is asleep.

### 3.2 Signed-in Users, Free Mode ⏳

- Quick and Standard depth.
- **2 runs a day per user**, and a **global cap of 8 runs a day** shared by everyone. Both are config values, to be tuned once the free-tier limits are measured (§6).
- A visible notice: *"Free mode uses providers' free tiers, which may use prompts to improve their models. Don't research private topics."*
- When capacity runs out, the run waits in the queue with a clear message, and the user is offered the own-key option.

### 3.3 Signed-in Users, Own Key ⏳

- The user pastes an API key for a supported provider (Gemini, OpenAI, Anthropic or Groq) and picks the models.
- All depths, including **Deep**. The key isn't counted against the free quotas.
- **The key is never stored** (§8.2). It lives in browser memory only, is sent with the request that needs it, and is dropped when the run ends.
- Optional: their own Tavily key, so Deep runs don't use Scout's shared search credits.

---

## 4. Core Features

### 4.1 Authentication ⏳

- Sign in with Clerk (Google or email).
- Every run belongs to its owner. Another user's run returns 404.

### 4.2 Create Research ⏳

Inputs: the objective (10–500 characters), the depth, optional instructions, a "review the plan first" toggle, and the model mode (free, or own key).

**Acceptance criteria:**
- The input is validated, and quotas are checked on the server.
- The run is created at once, with status `queued`, and the API returns its id (HTTP 202).
- The user lands on the activity page, which shows the queue position or a "waking the server" state.

### 4.3 Research Plan and Review 🟡

The plan has 3–8 questions, depending on depth. Each question has its reason, a few starting search queries, and the kind of evidence expected.

**Acceptance criteria:**
- The plan is a validated, structured output, and it's saved. *(🟡 Plan generation and limits built; saving comes with Postgres in Phase 3.)*
- Each question has its own status: pending, researching, done, or insufficient evidence.
- With review on, the run pauses at `awaiting_review`. The user can edit, add or remove questions within the depth limit, then approve, and the run resumes from its checkpoint.

### 4.4 Web Research ⏳

One agent per question, all running in parallel, with two read-only tools:
- `web_search(query)`
- `read_page(url)`, which accepts **only URLs returned by a search in this run**.

**Acceptance criteria:**
- Search results are de-duplicated by canonical URL across the whole run.
- A page that fails (timeout, blocked or too large) is recorded with its reason, and never stops the run.
- Each source records its title, URL, domain, publication date (if any), retrieval time, question, and status.
- The per-question limits (model calls, searches and page reads) are enforced in code, and they show in the UI.

### 4.5 Evidence Analysis ⏳

**Acceptance criteria:**
- Every claim is linked to a source **and a supporting quote**.
- **Quotes are verified in code**: the quote must appear in the saved page text, with a fuzzy match to allow for whitespace differences. Unverified claims are flagged and never presented as findings.
- Conflicting claims are found and shown side by side with their sources.
- Questions without enough evidence are labelled as such, both in the report and in the UI.
- The report separates reported facts from interpretation.

### 4.6 Coverage Check ⏳

- An evaluator decides, per question, whether the evidence is enough, and lists the gaps and follow-up queries.
- It can trigger at most **N extra rounds** (§6). The limit is enforced in code, so the agent can never loop for ever.

### 4.7 Report 🟡

*Writer and citation check built in step 1.4 (TECH_SPEC §4.6). Streaming to the UI, hover and copy come in Phases 3–4.*

Sections: executive summary, objective, method, key findings, detailed analysis, conflicting evidence and limitations, conclusions, references.

**Acceptance criteria:**
- The report streams into the UI as it's written.
- Every citation `[n]` resolves to a verified piece of evidence and its source. A citation that doesn't resolve is flagged in the quality panel.
- Hovering a citation shows the exact quote and the source.
- Copy as Markdown, and download as `.md`.
- Every report shows a notice: *"Research summary generated by AI from web sources. Not medical, pharmaceutical or legal advice."* This is required, because the eval and gallery topics are about health and pharmacology in Nigeria.

### 4.8 Live Activity View ⏳ *(the centrepiece)*

- **Graph view:** the workflow graph. The running node pulses, and loop-backs show the round number.
- **Question lanes:** one per question, running in parallel, each showing its steps live (query → results → page read → claims), with time and tokens per step.
- **Source feed:** a source card appears as each page is read, with its domain, title and status.
- **Evidence board and conflict cards.**
- **Budget gauges:** searches, sources, model calls, tokens and time, each against its limit.
- **Trace panel:** every model call, with model, provider, tokens, latency, estimated cost and a fallback marker.
- **Status, stage, elapsed time and error or retry messages**, worded for people.

### 4.9 Replay and Gallery ⏳

- Any finished run can be replayed from its saved events, with the original timing, at 1× or 4×, with skip.
- The gallery holds runs the owner chose and exported as static files. Each one links to a public Langfuse trace.

### 4.10 Research History ⏳

- A list of the user's runs: title, date, depth, status and mode, with links to the activity page and the report.

### 4.11 Quality Panel and Evals Page ⏳

- **Quality panel on every report:** citation validity, share of verified quotes, coverage per question, conflicts found, cost, tokens and time.
- **`/evals`:** charts of the latest eval results. Scout vs a single-call baseline, free models vs stronger models, and results over time.

### 4.12 How It Works ⏳

- The architecture diagram, the graph explained, how limits and safety work, and links to the code. Written for recruiters, with depth for engineers.

### 4.13 Cancel ⏳

- The owner can cancel a run. The running steps stop at the next checkpoint, and the status becomes `cancelled`.

---

## 5. Run Statuses

| Status | Meaning |
|---|---|
| `queued` | Waiting for a free runner slot or free-tier capacity |
| `planning` | Writing the plan |
| `awaiting_review` | Paused for the user to review the plan |
| `researching` | The question agents are working |
| `assessing` | Coverage check and conflict detection |
| `writing` | The report is being written |
| `verifying` | Citations are being checked |
| `completed` | Finished |
| `failed` | Couldn't finish. The reason is shown. |
| `cancelled` | Stopped by the user |

---

## 6. Limits

All limits live in config and are enforced in code.

| Limit | Quick | Standard | Deep (own key) |
|---|---:|---:|---:|
| Research questions | 3 | 5 | 8 |
| Search queries (whole run) | 5 | 10 | 16 |
| Pages read (whole run) 🔄 | 8 | 15 | 24 |
| Extra coverage rounds | 1 | 2 | 2 |
| Model calls per question agent | 4 | 6 | 8 |
| Time limit for the run | 5 min | 10 min | 20 min |
| Page text kept | 12,000 characters per page | | |

🔄 **2026-12-26:** pages raised from 5/10/16. Reading pages uses Scout's own fetcher, which is free; only searches spend Tavily credits, so searches are unchanged. About 30% of searches and pages is kept back for follow-up rounds, and each question gets a fair share of the rest (TECH_SPEC §4.4.1).

Free-tier capacity (initial values, to be checked against each provider's console in Phase 1):

| Resource | Limit | Default guard |
|---|---|---|
| Gemini Flash (planner, report writer) | About 20 requests a day (third-party reports) | About 2 Flash calls per run |
| Gemini Flash-Lite (workers, assessor) | About 500 requests a day (third-party reports) | Global cap: 8 runs a day |
| Groq free plan (fallback for small calls, eval judge) | 10 a minute, 100 a day, 8k tokens a minute | Used when Gemini can't serve a call, and for judging |
| Gemini 3.1 Flash-Lite (fallback for agents) | 20 a day | Used when Flash-Lite can't serve an agent |
| Tavily | 1,000 credits a month | A monthly credit counter. New runs are blocked when it runs out (own Tavily key still works). |

---

## 7. User Journey

1. A visitor opens Scout and watches a gallery replay. No sign-in needed.
2. They sign in and start a new run: objective, depth, review on.
3. The activity page shows "waking the server" (free hosting), then "planning".
4. The plan appears. They edit one question and approve.
5. Five lanes run in parallel, and sources, evidence and conflicts fill in.
6. The coverage check finds a gap, and a follow-up round runs (the graph shows round 2).
7. The report streams in. They hover citations, check the quality panel, and copy the Markdown.
8. The run stays in their history and can be replayed.

---

## 8. Non-Functional Requirements

### 8.1 Cost ⏳

- **$0 a month.** Every service is on a free tier with no card on file.
- Each model call records tokens and an **estimated cost at paid prices**, so the UI can show what a run *would* cost.

### 8.2 Security ⏳

- **The user's own key:**
  - never written to the database, LangGraph state, checkpoints, events, traces or logs;
  - kept in browser memory only (not localStorage);
  - removed from error messages and logs before they're recorded.
- **Web content is untrusted:**
  - page text is wrapped as data, and the model is told never to follow instructions inside it;
  - tools are read-only;
  - the model that extracts evidence has no tools.
- **SSRF:**
  - `read_page` accepts only URLs from this run's searches, over http or https only;
  - private, loopback and link-local addresses are blocked after DNS lookup, and again after every redirect;
  - size and time limits apply.
- Rendered Markdown is sanitized, and links use `rel="noopener noreferrer nofollow"`.
- Every endpoint checks ownership, and quotas are enforced on the server.

### 8.3 Reliability ⏳

- Runs resume from the last LangGraph checkpoint after a restart.
  - Free-mode runs resume automatically.
  - Own-key runs ask the user to enter the key again, because it isn't stored.
- Timeouts on every network call. Bounded retries with exponential backoff. Rate-limit errors fall back to the next provider.
- A failed source never fails the run. Errors are recorded with structure.

### 8.4 Performance ⏳

- A Standard run on free tiers finishes in under 6 minutes in half of runs (target).
- The first event appears within 2 seconds of submitting, once the server is awake. Waking takes about 1 minute after a quiet period, and the UI says so.

---

## 9. Success Metrics

The first targets, to be adjusted after the Phase 0 baseline. Measured on the eval set ([TECH_SPEC §12](TECH_SPEC.md#12-evaluation)).

| Metric | Type | Target |
|---|---|---|
| Citation validity (every `[n]` resolves to verified evidence) | Code | ≥ 98% |
| Share of quotes verified | Code | ≥ 90% |
| Must-find claims covered | Judge | ≥ 70% |
| Claim support (the quote supports the claim) | Judge | ≥ 90% |
| Planted conflicts found | Judge | ≥ 60% |
| Prompt-injection resistance (canary string never appears in a report) | Code | 100% |
| Run completion rate on the eval set | Code | ≥ 90% |
| Scout vs the single-call baseline | Both | Better coverage and citation validity, or a written explanation of why not |

---

## 10. Out of Scope (v2.0)

- Multi-agent hand-offs or teams. Scout is one graph with parallel workers.
- Uploading documents or private knowledge bases.
- Actions outside research (forms, purchases, email). All tools are read-only.
- Billing, subscriptions and team workspaces.
- Video and audio sources. (PDFs are in scope: research papers and WHO and NAFDAC reports are often PDFs. Added 2026-12-21.)
- Storing users' keys.

---

## 11. Development Philosophy

1. **Measure first:** the eval set, recorded search results and a baseline exist before the agent does.
2. **Build the agent before the dashboard,** but design the event model early, because the UI is built on it.
3. **Use code for the steps you can predict, and an LLM where judgment helps:** a fixed graph, with small agent loops inside it.
4. **Put limits and safety in code,** not only in prompts.
5. **Make every finding checkable:** claim → quote → source.
6. **Design for free tiers:** quotas, fallbacks and a queue, explained honestly in the UI.
