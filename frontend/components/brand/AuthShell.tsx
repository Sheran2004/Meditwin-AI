"use client";

import { ReactNode, useEffect, useState } from "react";
import { Wordmark } from "@/components/brand/Logo";
import { RangeBar } from "@/components/common/RangeBar";
import { FlagBadge } from "@/components/common/Flags";
import { ThemeToggle } from "@/components/theme/ThemeToggle";

const DEMO = [
  { name: "Haemoglobin", value: 6.5, unit: "g/dL", low: 12, high: 15, flag: "critical_low" },
  { name: "Creatinine", value: 1.9, unit: "mg/dL", low: 0.6, high: 1.1, flag: "high" },
  { name: "Platelets", value: 245, unit: "×10³/µL", low: 150, high: 410, flag: "normal" },
];

/** Split sign-in layout. The left panel always uses the dark tokens, whatever theme the right side is in. */
export function AuthShell({ title, subtitle, children, footer }: { title: string; subtitle: string; children: ReactNode; footer?: ReactNode }) {
  const [settled, setSettled] = useState(false);
  useEffect(() => { const t = setTimeout(() => setSettled(true), 250); return () => clearTimeout(t); }, []);

  return (
    <main className="grid min-h-screen bg-bg lg:grid-cols-[1.1fr_1fr]">
      <section className="dark relative hidden flex-col justify-between overflow-hidden bg-[#07202A] p-12 text-ink lg:flex">
        <Wordmark className="text-ink" />
        <div className="max-w-xl">
          <h2 className="text-[40px] font-semibold leading-[1.1] tracking-tight"><span className="block">AI reads the numbers.</span><span className="block">A person makes the call.</span></h2>
          <p className="mt-4 max-w-md text-[15px] leading-relaxed text-muted">
            Lab and imaging teams get the typing, unit conversion and safety checks done for them. Every result is approved by a trained person before a patient sees it.
          </p>
          <div className="mt-9 rounded-panel border border-line bg-surface/70 p-5">
            <div className="flex flex-col divide-y divide-line">
              {DEMO.map((r) => (
                <div key={r.name} className="flex items-center gap-4 py-3 first:pt-0 last:pb-0">
                  <div className="w-28"><p className="text-sm font-medium text-ink">{r.name}</p><p className="text-xs text-muted">{r.low} to {r.high} {r.unit}</p></div>
                  <p className="w-16 text-right text-sm font-semibold text-ink">{r.value}</p>
                  <RangeBar value={r.value} low={r.low} high={r.high} flag={r.flag} animateFrom={settled ? undefined : 0} />
                  <div className="ml-auto"><FlagBadge flag={r.flag} /></div>
                </div>
              ))}
            </div>
          </div>
          <p className="mt-3 text-xs text-muted">Sample values. Flags come from reference-range rules, never from the AI.</p>
        </div>
        <div>
          <div className="ruler-bg mb-4 h-5" aria-hidden="true" />
          <p className="text-xs text-muted">Not a medical device. Built to support review by qualified staff.</p>
        </div>
      </section>

      <section className="relative flex items-center justify-center px-6 py-12">
        <div className="absolute right-5 top-5"><ThemeToggle /></div>
        <div className="w-full max-w-[380px]">
          <div className="mb-8 lg:hidden"><Wordmark className="text-ink" /></div>
          <h1 className="text-[28px] font-semibold tracking-tight text-ink">{title}</h1>
          <p className="mt-1.5 text-sm text-muted">{subtitle}</p>
          <div className="mt-8">{children}</div>
          {footer && <div className="mt-6 text-sm text-muted">{footer}</div>}
        </div>
      </section>
    </main>
  );
}
