"use client";

import { useState } from "react";
import { NewsBadge } from "@/components/common/Flags";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Badge, ErrorText, Select } from "@/components/ui/Extras";
import { Input } from "@/components/ui/Input";
import { errorMessage, recordVitals, type VitalsRecorded } from "@/lib/api";

const EMPTY = { heart_rate: "", respiration: "", spo2: "", bp_systolic: "", bp_diastolic: "", temperature: "", blood_sugar: "" };

/** Records a reading and immediately shows the NEWS2 early-warning result and what it means. */
export function VitalsForm({ patientId, onRecorded, compact = false }: { patientId: string; onRecorded: (r: VitalsRecorded) => void; compact?: boolean }) {
  const [f, setF] = useState(EMPTY);
  const [onOxygen, setOnOxygen] = useState(false);
  const [consciousness, setConsciousness] = useState("alert");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [last, setLast] = useState<VitalsRecorded | null>(null);

  const set = (k: keyof typeof EMPTY) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });

  async function submit() {
    setBusy(true); setErr(null);
    const body: Record<string, unknown> = { on_oxygen: onOxygen, consciousness };
    (Object.keys(f) as (keyof typeof EMPTY)[]).forEach((k) => { if (f[k] !== "") body[k] = Number(f[k]); });
    try {
      const r = await recordVitals(patientId, body);
      setLast(r); onRecorded(r); setF(EMPTY);
    } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  }

  return (
    <Card>
      <p className="mb-4 text-[15px] font-semibold tracking-tight text-ink">Record a reading</p>
      <div className={`grid grid-cols-2 gap-3 ${compact ? "sm:grid-cols-4" : "sm:grid-cols-4 lg:grid-cols-7"}`}>
        <Input label="Pulse (bpm)" type="number" value={f.heart_rate} onChange={set("heart_rate")} />
        <Input label="Resp. rate (/min)" type="number" value={f.respiration} onChange={set("respiration")} />
        <Input label="SpO2 (%)" type="number" value={f.spo2} onChange={set("spo2")} />
        <Input label="BP systolic" type="number" value={f.bp_systolic} onChange={set("bp_systolic")} />
        <Input label="BP diastolic" type="number" value={f.bp_diastolic} onChange={set("bp_diastolic")} />
        <Input label="Temp (°C)" type="number" step="0.1" value={f.temperature} onChange={set("temperature")} />
        <Input label="Sugar (mg/dL)" type="number" value={f.blood_sugar} onChange={set("blood_sugar")} />
      </div>
      <div className="mt-3 flex flex-wrap items-end gap-4">
        <Select label="Consciousness" value={consciousness} onChange={(e) => setConsciousness(e.target.value)}>
          <option value="alert">Alert</option>
          <option value="confusion">New confusion</option>
          <option value="voice">Responds to voice</option>
          <option value="pain">Responds to pain</option>
          <option value="unresponsive">Unresponsive</option>
        </Select>
        <label className="flex items-center gap-2 pb-2.5 text-sm text-ink/80">
          <input type="checkbox" checked={onOxygen} onChange={(e) => setOnOxygen(e.target.checked)} /> On supplemental oxygen
        </label>
        <Button onClick={submit} isLoading={busy}>Save and score</Button>
      </div>
      <div className="mt-3"><ErrorText>{err}</ErrorText></div>
      {last && (
        <div className={`mt-5 rounded-control border border-line border-l-[3px] bg-bg p-4 text-sm ${last.news2.band === "high" ? "border-l-crit" : last.news2.band === "low" ? "border-l-ok" : "border-l-warn"}`}>
          <div className="flex flex-wrap items-center gap-2">
            <NewsBadge score={last.news2.score} band={last.news2.band} />
            {last.alert_raised && <Badge tone="bad">Alert logged</Badge>}
            {!last.news2.complete && <span className="text-xs text-warn">Incomplete, so the score may be higher. Missing: {last.news2.missing.join(", ")}.</span>}
          </div>
          <div className="mt-3 flex h-1.5 max-w-xs overflow-hidden rounded-full bg-raised" aria-hidden="true">
            <div className="bg-ok" style={{ width: "33%" }} /><div className="bg-warn" style={{ width: "17%" }} /><div className="bg-crit" style={{ width: "50%" }} />
          </div>
          <div className="relative mt-[-10px] h-3 max-w-xs" aria-hidden="true">
            <span className="absolute top-0 h-3 w-0.5 -translate-x-1/2 rounded bg-ink" style={{ left: `${Math.min(100, (last.news2.score / 12) * 100)}%` }} />
          </div>
          <p className="mt-2 text-ink/90">{last.news2.response}</p>
          <p className="mt-1 text-xs text-muted">Suggested monitoring: {last.news2.monitoring_frequency}. NEWS2 supports your judgement and never replaces it.</p>
        </div>
      )}
    </Card>
  );
}
