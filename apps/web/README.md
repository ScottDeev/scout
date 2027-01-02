# Scout web

The Next.js frontend for Scout: the landing page, the replay gallery, and (from step 4.2) the live run views.

```bash
pnpm install
pnpm dev          # http://localhost:3000
pnpm test         # vitest: the event reducer and citation linking
pnpm lint && pnpm typecheck
```

## How it's built

- **One reducer, two sources.** `src/lib/reducer.ts` folds the backend's run events (TECH_SPEC §9) into the state every panel reads. The gallery replays recorded events through it; the live view (step 4.2) will feed it from the SSE stream. So the replay is the real UI, not a mock-up.
- **Gallery runs** are exported from real terminal runs with `uv run -m scripts.export_gallery <run dir> --slug <name>` in `services/agent`, and live in `src/gallery/`.
- **Motion** respects the system "reduce motion" setting (`MotionConfig reducedMotion="user"` plus a CSS fallback).
- **Report Markdown** is rendered with `rehype-sanitize`: report text comes from a model that read web pages, so it's treated as untrusted.

Environment: `NEXT_PUBLIC_REPO_URL` overrides the "Source" link.
