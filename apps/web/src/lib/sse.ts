/**
 * Server-sent events over fetch, not EventSource: EventSource can't send an Authorization header, and every
 * run's stream is private to its owner. The parser is a pure function (tested); `readEvents` feeds it bytes.
 */
import type { RunEvent } from "./events";

/** Parse complete SSE blocks out of `buffer`. Returns the events and whatever incomplete text is left over. */
export function parseSSE(buffer: string): { events: RunEvent[]; rest: string } {
  const events: RunEvent[] = [];
  const text = buffer.replace(/\r\n?/g, "\n");
  const blocks = text.split("\n\n");
  const rest = blocks.pop() ?? "";                     // the last piece has no blank line after it yet
  for (const block of blocks) {
    const data = block.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5).replace(/^ /, "")).join("\n");
    if (!data) continue;                               // a ": keepalive" comment, or an id-only block
    try {
      const event = JSON.parse(data) as RunEvent;
      if (typeof event.seq === "number" && typeof event.type === "string") events.push(event);
    } catch { /* a malformed block is skipped, the stream carries on */ }
  }
  return { events, rest };
}

/** Read one connection until the server closes it. Throws on network or HTTP errors. */
export async function readEvents(url: string, headers: Record<string, string>, onEvent: (event: RunEvent) => void,
                                 signal: AbortSignal): Promise<void> {
  const response = await fetch(url, { headers: { Accept: "text/event-stream", ...headers }, signal, cache: "no-store" });
  if (!response.ok || !response.body) throw Object.assign(new Error(`stream failed (${response.status})`), { status: response.status });
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    const parsed = parseSSE(buffer + value);
    buffer = parsed.rest;
    parsed.events.forEach(onEvent);
  }
}
