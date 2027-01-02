"use client";
import { MotionConfig } from "motion/react";

/** Honour the visitor's "reduce motion" setting everywhere (TECH_SPEC §15.2). */
export function MotionProvider({ children }: { children: React.ReactNode }) {
  return <MotionConfig reducedMotion="user">{children}</MotionConfig>;
}
