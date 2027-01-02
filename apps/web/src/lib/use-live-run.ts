"use client";
/**
 * A live run: the run's details, its events folded by the same reducer the replays use, and the final report.
 *
 * The stream: connect with the last seq seen (Last-Event-ID), fold every event, and when the server closes the
 * connection, check the run. Finished or paused for review: stop. Otherwise reconnect. A dropped connection
 * retries with growing waits (1 s, 2 s, 4 s … 15 s). The reducer ignores a seq it has already seen, so the
 * overlap a reconnect can cause is harmless.
 */
import { useCallback, useEffect, useReducer, useRef, useState } from "react";

import { api, API_URL, ApiError, authHeaders, TERMINAL, type ReportOut, type RunDetail } from "./api";
import type { Depth, RunEvent } from "./events";
import { initialState, reduce, type RunState } from "./reducer";
import { readEvents } from "./sse";

export type Connection = "connecting" | "live" | "reconnecting" | "closed" | "error";

type Action = { kind: "reset"; objective: string; depth: Depth } | { kind: "events"; events: RunEvent[] };
function live(state: RunState, action: Action): RunState {
  if (action.kind === "reset") return { ...state, objective: state.objective || action.objective, depth: action.depth };
  return action.events.reduce(reduce, state);
}

const sleep = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve) => { const t = setTimeout(resolve, ms); signal.addEventListener("abort", () => { clearTimeout(t); resolve(); }, { once: true }); });

export function useLiveRun(id: string) {
  const [state, dispatch] = useReducer(live, undefined, () => initialState());
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [report, setReport] = useState<ReportOut | null>(null);
  const [connection, setConnection] = useState<Connection>("connecting");
  const [error, setError] = useState<ApiError | null>(null);
  const [attempt, setAttempt] = useState(0);             // bumping it restarts the whole loop ("try again")
  const lastSeq = useRef(0);

  useEffect(() => {
    const abort = new AbortController();
    const { signal } = abort;
    (async () => {
      let wait = 1000;
      while (!signal.aborted) {
        let run: RunDetail;
        try {
          run = await api.getRun(id);
        } catch (e) {
          const err = e as ApiError;
          if (err.status === 404) { setError(err); setConnection("error"); return; }   // not yours, or no such run
          setError(err); setConnection("reconnecting");
          await sleep(wait, signal); wait = Math.min(wait * 2, 15000); continue;
        }
        setError(null);
        setDetail(run);
        dispatch({ kind: "reset", objective: run.objective, depth: run.depth });
        if (run.has_report) api.getReport(id).then(setReport).catch(() => undefined);

        try {
          setConnection(lastSeq.current ? "reconnecting" : "connecting");
          const headers = { ...(await authHeaders()), ...(lastSeq.current ? { "Last-Event-ID": String(lastSeq.current) } : {}) };
          let batch: RunEvent[] = [];
          let flush: ReturnType<typeof setTimeout> | null = null;
          await readEvents(`${API_URL}/api/runs/${encodeURIComponent(id)}/events`, headers, (event) => {
            setConnection("live");
            lastSeq.current = Math.max(lastSeq.current, event.seq);
            batch.push(event);                           // fold in small batches: a replayed backlog arrives all at once
            flush ??= setTimeout(() => { const b = batch; batch = []; flush = null; dispatch({ kind: "events", events: b }); }, 50);
          }, signal);
          if (flush) { clearTimeout(flush); dispatch({ kind: "events", events: batch }); batch = []; }
          wait = 1000;
        } catch {
          if (signal.aborted) return;
          setConnection("reconnecting");
          await sleep(wait, signal); wait = Math.min(wait * 2, 15000); continue;
        }

        // The server closed the stream: finished, paused, or the run moved. Look before reconnecting.
        const after = await api.getRun(id).catch(() => null);
        if (after) {
          setDetail(after);
          if (TERMINAL.includes(after.status) || after.status === "awaiting_review") {
            if (after.has_report) api.getReport(id).then(setReport).catch(() => undefined);
            setConnection("closed");
            return;
          }
        }
        await sleep(1000, signal);
      }
    })();
    return () => abort.abort();
  }, [id, attempt]);

  const retry = useCallback(() => { setError(null); setConnection("connecting"); setAttempt((n) => n + 1); }, []);
  // The stream then delivers run_status "cancelled"; nothing to update by hand.
  const cancel = useCallback(() => api.cancelRun(id), [id]);

  return { state, detail, report, connection, error, retry, cancel };
}
