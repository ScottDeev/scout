# Scout web

The Next.js frontend for Scout: the landing page, the replay gallery, and the live run pages.

```bash
cp .env.example .env.local   # points at the local API
pnpm install
pnpm dev          # http://localhost:3000
pnpm test         # vitest: the event reducer, citation linking, the SSE parser and API errors
pnpm lint && pnpm typecheck
```

## How it's built

- **One reducer, two sources.** `src/lib/reducer.ts` folds the backend's run events (TECH_SPEC §9) into the state every panel reads. The gallery replays recorded events through it; the live view feeds it from the SSE stream. So the replay is the real UI, not a mock-up.
- **Gallery runs** are exported from real terminal runs with `uv run -m scripts.export_gallery <run dir> --slug <name>` in `services/agent`, and live in `src/gallery/`.
- **Motion** respects the system "reduce motion" setting (`MotionConfig reducedMotion="user"` plus a CSS fallback).
- **Report Markdown** is rendered with `rehype-sanitize`: report text comes from a model that read web pages, so it's treated as untrusted.

- **Live events use fetch, not EventSource**, because EventSource can't send the `Authorization` header and each run's stream is private. `src/lib/use-live-run.ts` reconnects with `Last-Event-ID`, backing off from 1 s to 15 s.
- **Sign-in:** until Clerk arrives (step 4.3), the browser keeps a random dev id and sends `Bearer dev:<id>`, which the backend accepts only with `AUTH_MODE=dev`.

Environment: `NEXT_PUBLIC_API_URL` (the API; default `http://localhost:8000`) and `NEXT_PUBLIC_REPO_URL` (the "Source" link).
