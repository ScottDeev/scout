"use client";
/**
 * Replays recorded events with their original rhythm, compressed: long waits (a 30 s model call) are capped
 * so a 7-minute run replays in about a minute at 1×. The state is always fold(events[0..index]), so seeking
 * is just changing the index.
 */
import { useCallback, useEffect, useReducer, useState } from "react";

import type { RunEvent } from "./events";
import { fold, reduce, type RunState } from "./reducer";

export const SPEEDS = [1, 4, 16] as const;
export type Speed = (typeof SPEEDS)[number];

const MAX_GAP_MS = 1400;     // no wait longer than this at 1×
const MIN_GAP_MS = 40;       // report tokens still arrive one after another

export function gapMs(events: RunEvent[], i: number): number {
  if (i <= 0 || i >= events.length) return 0;
  const gap = Date.parse(events[i].ts) - Date.parse(events[i - 1].ts);
  return Math.min(Math.max(gap, MIN_GAP_MS), MAX_GAP_MS);
}

export function replayDurationMs(events: RunEvent[], speed: number): number {
  let total = 0;
  for (let i = 1; i < events.length; i++) total += gapMs(events, i);
  return total / speed;
}

export interface Replay {
  state: RunState;
  index: number;
  total: number;
  playing: boolean;
  speed: Speed;
  progress: number;
  play: () => void;
  pause: () => void;
  toggle: () => void;
  restart: () => void;
  skipToEnd: () => void;
  seek: (fraction: number) => void;
  setSpeed: (s: Speed) => void;
}

type Cursor = { index: number; state: RunState };
type Move = { to: number; events: RunEvent[] };

/** Step forward by folding one event; jump anywhere by refolding from the start (cheap: runs are ~200 events). */
function move(cursor: Cursor, { to, events }: Move): Cursor {
  const target = Math.min(Math.max(to, 0), events.length);
  if (target === cursor.index) return cursor;
  let state = target > cursor.index ? cursor.state : fold(events, 0);
  for (let i = target > cursor.index ? cursor.index : 0; i < target; i++) state = reduce(state, events[i]);
  return { index: target, state };
}

export function useReplay(events: RunEvent[], opts: { autoplay?: boolean; speed?: Speed; loop?: boolean; loopDelayMs?: number } = {}): Replay {
  const { autoplay = false, loop = false, loopDelayMs = 6000 } = opts;
  const [cursor, go] = useReducer(move, events, (e) => ({ index: 0, state: fold(e, 0) }));
  const [playing, setPlaying] = useState(autoplay);
  const [speed, setSpeed] = useState<Speed>(opts.speed ?? 1);
  const { index, state } = cursor;
  const atEnd = index >= events.length;
  const running = playing && (!atEnd || loop);

  useEffect(() => {
    if (!running) return;
    const t = atEnd
      ? setTimeout(() => go({ to: 0, events }), loopDelayMs)
      : setTimeout(() => go({ to: index + 1, events }), gapMs(events, index) / speed);
    return () => clearTimeout(t);
  }, [running, atEnd, index, events, speed, loopDelayMs]);

  const seek = useCallback((f: number) => go({ to: Math.round(Math.min(Math.max(f, 0), 1) * events.length), events }), [events]);
  const restart = () => { go({ to: 0, events }); setPlaying(true); };
  return {
    state, index, total: events.length, playing: running, speed, progress: events.length ? index / events.length : 0,
    play: () => (atEnd ? restart() : setPlaying(true)),
    pause: () => setPlaying(false),
    toggle: () => (running ? setPlaying(false) : atEnd ? restart() : setPlaying(true)),
    restart,
    skipToEnd: () => { go({ to: events.length, events }); setPlaying(false); },
    seek,
    setSpeed,
  };
}
