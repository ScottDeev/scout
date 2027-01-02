"use client";
import { animate, useReducedMotion } from "motion/react";
import { useEffect, useRef } from "react";

/** A number that counts to its new value instead of jumping. */
export function AnimatedNumber({ value, format = (n) => Math.round(n).toLocaleString(), className }: {
  value: number; format?: (n: number) => string; className?: string;
}) {
  const ref = useRef<HTMLSpanElement>(null);
  const from = useRef(value);
  const reduce = useReducedMotion();
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    if (reduce) {
      node.textContent = format(value);
      from.current = value;
      return;
    }
    const controls = animate(from.current, value, {
      duration: 0.6, ease: [0.2, 0.8, 0.2, 1],
      onUpdate: (v) => { node.textContent = format(v); },
    });
    from.current = value;
    return () => controls.stop();
  }, [value, format, reduce]);
  return <span ref={ref} className={className}>{format(value)}</span>;
}
