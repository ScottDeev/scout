import { describe, expect, it } from "vitest";

import { parseError } from "./api";
import { parseSSE } from "./sse";

const block = (seq: number, type = "node_started") =>
  `id: ${seq}\nevent: ${type}\ndata: ${JSON.stringify({ seq, type, ts: "2027-01-02T10:00:00Z", payload: { node: "plan" } })}\n\n`;

describe("parseSSE", () => {
  it("parses complete blocks and keeps the incomplete tail", () => {
    const whole = block(1) + block(2);
    const cut = whole + block(3).slice(0, 20);
    const { events, rest } = parseSSE(cut);
    expect(events.map((e) => e.seq)).toEqual([1, 2]);
    expect(rest).toBe(block(3).slice(0, 20));
    expect(parseSSE(rest + block(3).slice(20)).events.map((e) => e.seq)).toEqual([3]);
  });

  it("ignores keepalive comments and malformed data", () => {
    const { events } = parseSSE(`: keepalive\n\ndata: {not json\n\n${block(4)}`);
    expect(events.map((e) => e.seq)).toEqual([4]);
  });

  it("handles CRLF line endings", () => {
    expect(parseSSE(block(5).replace(/\n/g, "\r\n")).events).toHaveLength(1);
  });
});

describe("parseError", () => {
  it("reads the backend's reason", () => {
    const e = parseError(429, { detail: { reason: "user_daily", message: "2 free runs a day" } });
    expect([e.status, e.reason, e.message]).toEqual([429, "user_daily", "2 free runs a day"]);
  });
  it("reads a 422 validation list", () => {
    const e = parseError(422, { detail: [{ loc: ["body", "objective"], msg: "String should have at least 10 characters" }] });
    expect(e.message).toBe("objective: String should have at least 10 characters");
  });
  it("reads a plain detail", () => {
    expect(parseError(404, { detail: "run not found" }).message).toBe("run not found");
  });
});
