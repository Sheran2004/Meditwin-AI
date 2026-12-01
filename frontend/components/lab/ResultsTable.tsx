"use client";

import { useState } from "react";
import { FlagBadge } from "@/components/common/Flags";
import { RangeBar } from "@/components/common/RangeBar";
import { Badge } from "@/components/ui/Extras";
import type { Calculated, LabResult } from "@/lib/api";

interface Props {
  results: LabResult[];
  explanationByCode?: Record<string, string>;
  /** technician mode: allows editing / verifying / removing */
  actions?: { onSave: (r: LabResult, value: number) => void; onVerify: (r: LabResult, v: boolean) => void; onDelete: (r: LabResult) => void };
}

export function ResultsTable({ results, explanationByCode = {}, actions }: Props) {
  const [edits, setEdits] = useState<Record<string, string>>({});
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead>
          <tr className="border-b border-line text-[13px] text-muted">
            <th className="pb-2.5 pr-4 font-medium">Test</th><th className="pb-2.5 pr-4 font-medium">Result</th><th className="pb-2.5 pr-4 font-medium">Where it sits in the reference range</th>
            <th className="pb-2.5 pr-4 font-medium">Flag</th><th className="pb-2.5 font-medium">{actions ? "Checks" : "What it means"}</th>
          </tr>
        </thead>
        <tbody>
          {results.map((r) => (
            <tr key={r.id} className="border-b border-line align-top last:border-0">
              <td className="py-3 pr-4 font-medium text-ink">{r.name}</td>
              <td className="py-3 pr-4">
                {actions ? (
                  <div className="flex items-center gap-1.5">
                    <input aria-label={`${r.name} value`} className="h-8 w-20 rounded-control border border-line bg-surface px-2 text-sm text-ink"
                      value={edits[r.id] ?? String(r.value)} onChange={(e) => setEdits({ ...edits, [r.id]: e.target.value })} />
                    <span className="text-xs text-muted">{r.unit}</span>
                    {edits[r.id] !== undefined && edits[r.id] !== String(r.value) && (
                      <button className="text-xs font-semibold text-signal" onClick={() => { actions.onSave(r, Number(edits[r.id])); setEdits({ ...edits, [r.id]: undefined as unknown as string }); }}>Save</button>
                    )}
                  </div>
                ) : <span className="text-[15px] font-semibold text-ink">{r.value} <span className="text-xs font-normal text-muted">{r.unit}</span></span>}
              </td>
              <td className="py-3 pr-4">
                <RangeBar value={r.value} low={r.low} high={r.high} flag={r.flag} />
                <p className="mt-1 text-xs text-muted">{r.ref_text}</p>
              </td>
              <td className="py-3 pr-4"><FlagBadge flag={r.flag} /></td>
              <td className="py-3 text-ink/80">
                {actions ? (
                  <div className="flex flex-col gap-1">
                    {r.source === "ocr_ai" && <span><Badge tone={r.verified ? "good" : "warn"}>{r.verified ? "AI-read, verified" : "AI-read, not verified"}</Badge></span>}
                    {r.source === "analyser" && <span><Badge tone={r.verified ? "good" : "warn"}>{r.verified ? "From analyser, verified" : "From analyser, not verified"}</Badge></span>}
                    {r.reported_unit !== r.unit && <span className="text-xs text-muted">Reported as {r.reported_value} {r.reported_unit}</span>}
                    {r.interpretation && <span className="text-xs">{r.interpretation}</span>}
                    {r.notes.map((n, i) => <span key={i} className="text-xs text-warn">{n}</span>)}
                    <div className="flex gap-3 text-xs">
                      <button className="font-semibold text-signal" onClick={() => actions.onVerify(r, !r.verified)}>{r.verified ? "Unverify" : "Mark verified"}</button>
                      <button className="font-semibold text-crit" onClick={() => actions.onDelete(r)}>Remove</button>
                    </div>
                  </div>
                ) : (
                  <>
                    {r.interpretation && <p className="text-xs text-muted">{r.interpretation}</p>}
                    {explanationByCode[r.code] && <p className="leading-relaxed">{explanationByCode[r.code]}</p>}
                  </>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function CalculatedList({ items }: { items: Calculated[] }) {
  if (!items.length) return null;
  return (
    <div className="mt-4 rounded-control bg-raised p-4 text-sm">
      <p className="mb-2 text-[13px] font-medium text-muted">Calculated from the results above</p>
      {items.map((c) => (
        <p key={c.code} className="text-ink/90"><b className="font-semibold">{c.name}:</b> {String(c.value)} {c.unit} {c.interpretation && <span className="text-muted">{c.interpretation}</span>}</p>
      ))}
    </div>
  );
}
