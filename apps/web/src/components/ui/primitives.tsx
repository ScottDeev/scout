import { cn } from "@/lib/cn";

export function Panel({ className, children, ...rest }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("panel rounded-2xl", className)} {...rest}>{children}</div>;
}

export function PanelHeader({ icon, title, meta, className }: { icon?: React.ReactNode; title: string; meta?: React.ReactNode; className?: string }) {
  return (
    <div className={cn("flex items-center justify-between gap-3 border-b border-white/5 px-4 py-3", className)}>
      <div className="flex items-center gap-2 text-[13px] font-medium tracking-tight text-mist-100">
        {icon && <span className="text-mist-400">{icon}</span>}
        {title}
      </div>
      {meta && <div className="font-mono text-[11px] text-mist-400">{meta}</div>}
    </div>
  );
}

const TONES = {
  neutral: "border-white/10 bg-white/[0.04] text-mist-300",
  signal: "border-signal/25 bg-signal/10 text-signal",
  violet: "border-violet/25 bg-violet/10 text-violet",
  verified: "border-verified/25 bg-verified/10 text-verified",
  conflict: "border-conflict/25 bg-conflict/10 text-conflict",
  failed: "border-failed/25 bg-failed/10 text-failed",
} as const;
export type Tone = keyof typeof TONES;

export function Badge({ tone = "neutral", className, children }: { tone?: Tone; className?: string; children: React.ReactNode }) {
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-mono text-[10.5px] leading-4 whitespace-nowrap", TONES[tone], className)}>
      {children}
    </span>
  );
}

export function LiveDot({ tone = "signal", className }: { tone?: "signal" | "conflict" | "failed" | "verified"; className?: string }) {
  const color = { signal: "bg-signal", conflict: "bg-conflict", failed: "bg-failed", verified: "bg-verified" }[tone];
  return (
    <span className={cn("relative inline-flex size-2", className)}>
      <span className={cn("absolute inset-0 animate-ping rounded-full opacity-60", color)} />
      <span className={cn("relative inline-flex size-2 rounded-full", color)} />
    </span>
  );
}

export function Kbd({ children }: { children: React.ReactNode }) {
  return <kbd className="rounded border border-white/10 bg-white/5 px-1.5 py-0.5 font-mono text-[10px] text-mist-300">{children}</kbd>;
}
