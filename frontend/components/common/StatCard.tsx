import clsx from "clsx";
import type { ReactNode } from "react";
import { Icon, type IconName } from "@/components/ui/Icons";

export function StatCard({ label, value, hint, icon, tone = "none" }: {
  label: string; value: ReactNode; hint?: ReactNode; icon: IconName; tone?: "none" | "ok" | "warn" | "crit";
}) {
  const accent = tone === "crit" ? "text-crit bg-crit/10" : tone === "warn" ? "text-warn bg-warn/10" : tone === "ok" ? "text-ok bg-ok/10" : "text-signal bg-signal/10";
  return (
    <div className="rounded-panel border border-line bg-surface p-5 shadow-panel">
      <div className="flex items-start justify-between">
        <p className="text-[13px] font-medium text-muted">{label}</p>
        <span className={clsx("flex h-8 w-8 items-center justify-center rounded-lg", accent)}><Icon name={icon} size={16} /></span>
      </div>
      <p className="mt-3 text-[28px] font-semibold leading-none tracking-tight text-ink">{value}</p>
      {hint && <p className="mt-2 text-xs leading-snug text-muted">{hint}</p>}
    </div>
  );
}
