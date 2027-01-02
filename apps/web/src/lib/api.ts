/**
 * Typed client for the Scout API (TECH_SPEC §10). Every request goes through `request()`, which adds the
 * sign-in token and turns error responses into ApiError with the backend's `reason`, so pages can show a
 * specific message ("2 free runs a day") instead of "something went wrong".
 */
import type { Citation, Depth } from "./events";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

/** Where the bearer token comes from. Step 4.2: a dev id kept in this browser. Step 4.3 swaps in Clerk. */
type TokenSource = () => Promise<string | null>;
let tokenSource: TokenSource = async () => devToken();
export function setTokenSource(source: TokenSource) { tokenSource = source; }

const DEV_ID_KEY = "scout.dev-user";
/** AUTH_MODE=dev on the backend accepts `dev:<id>`. The id is random per browser, so "my runs" means this browser. */
export function devToken(): string | null {
  if (typeof window === "undefined") return null;
  let id = window.localStorage.getItem(DEV_ID_KEY);
  if (!id || !/^[A-Za-z0-9_-]{1,64}$/.test(id)) {
    id = `web-${crypto.randomUUID().replace(/-/g, "").slice(0, 16)}`;
    window.localStorage.setItem(DEV_ID_KEY, id);
  }
  return `dev:${id}`;
}

export async function authHeaders(): Promise<Record<string, string>> {
  const token = await tokenSource();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export class ApiError extends Error {
  constructor(readonly status: number, readonly reason: string | null, message: string) { super(message); }
  /** The server couldn't be reached at all (asleep, offline, wrong URL): not an HTTP error. */
  get unreachable() { return this.status === 0; }
}

/** FastAPI errors look like {"detail": "text"} or {"detail": {"reason": "...", "message": "..."}} or a 422 list. */
export function parseError(status: number, body: unknown): ApiError {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return new ApiError(status, null, detail);
  if (Array.isArray(detail)) {
    const first = detail[0] as { loc?: unknown[]; msg?: string } | undefined;
    const field = first?.loc?.filter((x) => x !== "body").join(".");
    return new ApiError(status, "invalid", first ? `${field ? `${field}: ` : ""}${first.msg}` : "invalid request");
  }
  if (detail && typeof detail === "object") {
    const d = detail as { reason?: string; message?: string };
    return new ApiError(status, d.reason ?? null, d.message ?? d.reason ?? `request failed (${status})`);
  }
  return new ApiError(status, null, `request failed (${status})`);
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(await authHeaders()), ...init.headers },
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "unreachable", "Can't reach the agent server.");
  }
  if (!response.ok) throw parseError(response.status, await response.json().catch(() => null));
  return (await response.json()) as T;
}

// ---- shapes (mirror services/agent/app/api/schemas.py) ----
export type ServerStatus =
  | "queued" | "planning" | "awaiting_review" | "researching" | "assessing" | "writing" | "verifying"
  | "completed" | "failed" | "cancelled";
export const TERMINAL: ServerStatus[] = ["completed", "failed", "cancelled"];

export interface RunSummary {
  id: string; objective: string; depth: Depth; mode: "free" | "byok" | string; status: ServerStatus;
  models: Record<string, unknown> | null; created_at: string; finished_at: string | null;
}
export interface RunDetail extends RunSummary {
  instructions: string | null; stage: string | null; review_plan: boolean;
  limits: Record<string, number>; usage: Record<string, unknown>; error: { reason?: string; message?: string } | null;
  started_at: string | null; questions: { id: string; position: number; text: string; rationale: string | null; status: string }[];
  counts: Record<string, number>; has_report: boolean;
}
export interface ReportOut { markdown: string; citations: Citation[]; quality: Record<string, unknown>; created_at: string }
export interface Usage { runs_today: number; runs_per_day: number; remaining: number; resets_at: string }
export interface Capacity { free_runs_left_today: number; search_credits_left: number; awake: boolean }
export interface CreateRun { objective: string; depth: Depth; instructions?: string | null; review_plan?: boolean }

// ---- endpoints ----
export const api = {
  createRun: (body: CreateRun) => request<{ run_id: string; status: string }>("/api/runs", { method: "POST", body: JSON.stringify(body) }),
  listRuns: (before?: string | null, limit = 20) =>
    request<{ runs: RunSummary[]; next_before: string | null }>(`/api/runs?limit=${limit}${before ? `&before=${encodeURIComponent(before)}` : ""}`),
  getRun: (id: string) => request<RunDetail>(`/api/runs/${encodeURIComponent(id)}`),
  getReport: (id: string) => request<ReportOut>(`/api/runs/${encodeURIComponent(id)}/report`),
  cancelRun: (id: string) => request<{ status: string }>(`/api/runs/${encodeURIComponent(id)}/cancel`, { method: "POST" }),
  usage: () => request<Usage>("/api/me/usage"),
  capacity: () => request<Capacity>("/api/capacity"),
};

/** A friendly line for an error. The backend already writes clear messages for quotas; only a few need rewording here. */
export function explain(error: unknown): string {
  if (!(error instanceof ApiError)) return "Something went wrong.";
  if (error.unreachable) return "Can't reach the agent server. It may be waking up (free hosting), so try again in a minute.";
  switch (error.reason) {
    case "deep_needs_own_key": return "Deep runs need your own API key (coming in the next step).";
    default: return error.message;
  }
}
