"use client";

import clsx from "clsx";
import { ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from "react";
import { fieldClass } from "@/components/ui/Input";

export type Tone = "neutral" | "good" | "warn" | "bad" | "info";
const TONES: Record<Tone, { chip: string; dot: string }> = {
  neutral: { chip: "bg-raised text-muted", dot: "bg-muted/60" },
  good: { chip: "bg-ok/10 text-ok", dot: "bg-ok" },
  warn: { chip: "bg-warn/10 text-warn", dot: "bg-warn" },
  bad: { chip: "bg-crit/10 text-crit", dot: "bg-crit" },
  info: { chip: "bg-info/10 text-info", dot: "bg-info" },
};

export function Badge({ tone = "neutral", children, className }: { tone?: Tone; children: ReactNode; className?: string }) {
  return (
    <span className={clsx("inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium", TONES[tone].chip, className)}>
      <span className={clsx("h-1.5 w-1.5 rounded-full", TONES[tone].dot)} />
      {children}
    </span>
  );
}

export function Select({ label, className, children, ...props }: SelectHTMLAttributes<HTMLSelectElement> & { label?: string }) {
  return (
    <label className="flex flex-col gap-1.5 text-[13px] font-medium text-ink/80">
      {label}
      <select className={clsx(fieldClass, "pr-8", className)} {...props}>{children}</select>
    </label>
  );
}

export function Textarea({ label, className, ...props }: TextareaHTMLAttributes<HTMLTextAreaElement> & { label?: string }) {
  return (
    <label className="flex flex-col gap-1.5 text-[13px] font-medium text-ink/80">
      {label}
      <textarea className={clsx(fieldClass, "h-auto py-2.5 leading-relaxed", className)} {...props} />
    </label>
  );
}

/** Underline tabs for switching views inside a page. */
export function TabBar<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: string }[]; value: T; onChange: (t: T) => void }) {
  return (
    <div className="mb-6 flex flex-wrap gap-x-6 border-b border-line" role="tablist">
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
          className={clsx("-mb-px border-b-2 pb-3 pt-1 text-sm font-medium transition-colors",
            value === t.id ? "border-signal text-ink" : "border-transparent text-muted hover:text-ink")}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

export const ErrorText = ({ children }: { children?: ReactNode }) => (children ? <p role="alert" className="text-sm text-crit">{children}</p> : null);
export const Hint = ({ children }: { children: ReactNode }) => <span className="block text-xs leading-relaxed text-muted">{children}</span>;
export const fmtDate = (s: string | null | undefined) => (s ? new Date(s + (s.endsWith("Z") || s.includes("+") ? "" : "Z")).toLocaleString() : "—");
export const SectionTitle = ({ children }: { children: ReactNode }) => <p className="mb-3 text-[15px] font-semibold tracking-tight text-ink">{children}</p>;
