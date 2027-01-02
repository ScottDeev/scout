import { AlertTriangle, Info, XCircle } from "lucide-react";
import { motion } from "motion/react";

import { cn } from "@/lib/cn";

const TONE = {
  info: { icon: Info, cls: "border-signal/20 bg-signal/[0.06] text-mist-200", iconCls: "text-signal" },
  warn: { icon: AlertTriangle, cls: "border-conflict/25 bg-conflict/[0.07] text-mist-200", iconCls: "text-conflict" },
  error: { icon: XCircle, cls: "border-failed/25 bg-failed/[0.07] text-mist-200", iconCls: "text-failed" },
} as const;

export function Notice({ tone = "info", title, children, action, className }: {
  tone?: keyof typeof TONE; title: string; children?: React.ReactNode; action?: React.ReactNode; className?: string;
}) {
  const t = TONE[tone];
  const Icon = t.icon;
  return (
    <motion.div initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3 }}
      role={tone === "error" ? "alert" : "status"}
      className={cn("flex items-start gap-3 rounded-xl border px-4 py-3 text-[13px]", t.cls, className)}>
      <Icon className={cn("mt-0.5 size-4 shrink-0", t.iconCls)} />
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="font-medium text-mist-100">{title}</span>
        {children && <span className="text-mist-400">{children}</span>}
      </div>
      {action}
    </motion.div>
  );
}
