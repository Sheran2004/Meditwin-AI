"use client";

import { useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Badge, ErrorText, Hint, SectionTitle, Select, Textarea, fmtDate } from "@/components/ui/Extras";
import { EmptyState, SkeletonRows } from "@/components/ui/Feedback";
import { Input } from "@/components/ui/Input";
import { addCustomTest, confirmAllRanges, confirmRange, editRange, errorMessage, listRanges, rangeHistory, removeCustomTest, resetRange, type RangeMap, type RangeRow } from "@/lib/api";

const num = (s: string) => (s.trim() === "" ? null : Number(s));
const txt = (v: number | null | undefined) => (v === null || v === undefined ? "" : String(v));
const showRange = (r: RangeMap) => Object.entries(r).map(([k, [lo, hi]]) => `${k === "ANY" ? "" : k + " "}${lo ?? "<"}${lo !== null && hi !== null ? " to " : ""}${hi ?? (lo !== null ? "+" : "")}`.replace("< ", "<")).join("  |  ");

function RangeFields({ prefix, v, set }: { prefix: string; v: [string, string]; set: (x: [string, string]) => void }) {
  return (
    <div className="flex items-end gap-2">
      <span className="w-8 pb-2.5 text-sm text-muted">{prefix}</span>
      <Input label="Low" type="number" step="any" value={v[0]} onChange={(e) => set([e.target.value, v[1]])} />
      <Input label="High" type="number" step="any" value={v[1]} onChange={(e) => set([v[0], e.target.value])} />
    </div>
  );
}

function Editor({ row, onSaved, onClose }: { row: RangeRow; onSaved: () => void; onClose: () => void }) {
  const sexMode0 = !("ANY" in row.ranges);
  const [sexMode, setSexMode] = useState(sexMode0);
  const pair = (k: string): [string, string] => [txt(row.ranges[k]?.[0]), txt(row.ranges[k]?.[1])];
  const [any, setAny] = useState<[string, string]>(sexMode0 ? [txt(row.ranges.M?.[0] ?? row.ranges.F?.[0]), txt(row.ranges.M?.[1] ?? row.ranges.F?.[1])] : pair("ANY"));
  const [m, setM] = useState<[string, string]>(sexMode0 ? pair("M") : any);
  const [f, setF] = useState<[string, string]>(sexMode0 ? pair("F") : any);
  const [cl, setCl] = useState(txt(row.crit_low));
  const [ch, setCh] = useState(txt(row.crit_high));
  const [reason, setReason] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [hist, setHist] = useState<Awaited<ReturnType<typeof rangeHistory>> | null>(null);
  useEffect(() => { rangeHistory(row.code).then(setHist).catch(() => setHist([])); }, [row.code]);

  const body = () => {
    const pr = (p: [string, string]): [number | null, number | null] => [num(p[0]), num(p[1])];
    const ranges: RangeMap = sexMode ? { M: pr(m), F: pr(f) } : { ANY: pr(any) };
    return { ranges, crit_low: num(cl), crit_high: num(ch), reason };
  };
  async function run(fn: () => Promise<unknown>) { setBusy(true); setErr(null); try { await fn(); onSaved(); onClose(); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); } }

  return (
    <Card className="border-signal/40">
      <div className="mb-3 flex items-start justify-between"><div><SectionTitle>{row.name} <span className="font-normal text-muted">({row.unit})</span></SectionTitle>
        {row.default_ranges && <Hint>Built-in default: {showRange(row.default_ranges)}</Hint>}</div><Button size="sm" variant="subtle" onClick={onClose}>Close</Button></div>
      <label className="mb-3 flex items-center gap-2 text-sm text-ink/80"><input type="checkbox" checked={sexMode} onChange={(e) => setSexMode(e.target.checked)} /> Different ranges for men and women</label>
      <div className="grid gap-3 md:grid-cols-2">
        {sexMode ? (<><RangeFields prefix="Men" v={m} set={setM} /><RangeFields prefix="Women" v={f} set={setF} /></>) : <RangeFields prefix="All" v={any} set={setAny} />}
        <div className="flex items-end gap-2"><span className="w-8 pb-2.5 text-sm text-muted">Crit.</span><Input label="Critical low" type="number" step="any" value={cl} onChange={(e) => setCl(e.target.value)} /><Input label="Critical high" type="number" step="any" value={ch} onChange={(e) => setCh(e.target.value)} /></div>
      </div>
      <div className="mt-3"><Textarea label="Why are you changing this? (kept in the history)" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} /></div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button onClick={() => run(() => editRange(row.code, body()))} isLoading={busy} disabled={reason.trim().length < 5}>Save range</Button>
        {row.source === "edited" && <Button variant="ghost" onClick={() => run(() => resetRange(row.code, reason || "Back to built-in defaults"))} disabled={busy}>Reset to built-in default</Button>}
        {row.source === "custom" && <Button variant="danger" onClick={() => run(() => removeCustomTest(row.code))} disabled={busy}>Remove this test</Button>}
        <ErrorText>{err}</ErrorText>
      </div>
      <p className="mt-2"><Hint>Changes apply to new results only. Results already entered keep the range they were judged against.</Hint></p>
      {hist && hist.length > 0 && (
        <div className="mt-4 border-t border-line pt-3"><p className="mb-2 text-[13px] font-medium text-muted">History</p>
          {hist.map((h, i) => <p key={i} className="text-xs text-ink/80">{fmtDate(h.at)}: {h.by}, “{h.reason}”</p>)}</div>
      )}
    </Card>
  );
}

function AddTest({ onSaved, onClose }: { onSaved: () => void; onClose: () => void }) {
  const [f, setF] = useState({ code: "", name: "", unit: "", panel: "", panel_name: "", aliases: "", lo: "", hi: "", cl: "", ch: "", reason: "" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  async function save() {
    setBusy(true); setErr(null);
    try {
      await addCustomTest({ code: f.code.toUpperCase(), name: f.name, unit: f.unit, panel: f.panel.toUpperCase(), panel_name: f.panel_name || undefined, aliases: f.aliases.split(",").map((a) => a.trim()).filter(Boolean),
        ranges: { ANY: [num(f.lo), num(f.hi)] }, crit_low: num(f.cl), crit_high: num(f.ch), reason: f.reason });
      onSaved(); onClose();
    } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  }
  return (
    <Card className="border-signal/40">
      <div className="mb-3 flex items-start justify-between"><SectionTitle>Add a test your lab runs</SectionTitle><Button size="sm" variant="subtle" onClick={onClose}>Close</Button></div>
      <div className="grid gap-3 sm:grid-cols-3">
        <Input label="Code (A-Z, 0-9)" value={f.code} onChange={set("code")} />
        <Input label="Test name" value={f.name} onChange={set("name")} />
        <Input label="Unit" value={f.unit} onChange={set("unit")} />
        <Input label="Panel code (new or existing)" value={f.panel} onChange={set("panel")} />
        <Input label="Panel name (if new)" value={f.panel_name} onChange={set("panel_name")} />
        <Input label="Other names on reports, comma separated" value={f.aliases} onChange={set("aliases")} />
        <Input label="Normal low" type="number" step="any" value={f.lo} onChange={set("lo")} />
        <Input label="Normal high" type="number" step="any" value={f.hi} onChange={set("hi")} />
        <span />
        <Input label="Critical low" type="number" step="any" value={f.cl} onChange={set("cl")} />
        <Input label="Critical high" type="number" step="any" value={f.ch} onChange={set("ch")} />
      </div>
      <div className="mt-3"><Textarea label="Why are you adding it?" rows={2} value={f.reason} onChange={set("reason")} /></div>
      <div className="mt-3 flex items-center gap-3"><Button onClick={save} isLoading={busy} disabled={!f.code || !f.name || !f.unit || !f.panel || f.reason.trim().length < 5}>Add test</Button><ErrorText>{err}</ErrorText></div>
    </Card>
  );
}

export function RangesTab() {
  const [data, setData] = useState<Awaited<ReturnType<typeof listRanges>> | null>(null);
  const [q, setQ] = useState("");
  const [panel, setPanel] = useState("");
  const [edit, setEdit] = useState<RangeRow | null>(null);
  const [adding, setAdding] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [reason, setReason] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const load = () => { listRanges().then(setData).catch((e) => setErr(errorMessage(e))); };
  useEffect(load, []);

  const panels = useMemo(() => Array.from(new Set((data?.tests ?? []).map((t) => t.panel))).sort(), [data]);
  const rows = (data?.tests ?? []).filter((t) => (!panel || t.panel === panel) && (!q || t.name.toLowerCase().includes(q.toLowerCase()) || t.code.toLowerCase().includes(q.toLowerCase())));

  return (
    <div className="flex flex-col gap-5">
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div><SectionTitle>Reference ranges</SectionTitle>
            <p className="max-w-2xl text-sm text-ink/80">The built-in ranges are typical adult defaults, not your laboratory&apos;s validated values. Review each one against your kit inserts and confirm it. Until confirmed, technicians see a warning on every order.</p></div>
          <div className="flex gap-2"><Button variant="ghost" onClick={() => setAdding(true)}>Add a test</Button><Button onClick={() => setConfirming(true)} disabled={!data || data.unconfirmed === 0}>Confirm all defaults</Button></div>
        </div>
        {data && <p className="mt-3 text-sm"><Badge tone={data.unconfirmed === 0 ? "good" : "warn"}>{data.total - data.unconfirmed} of {data.total} confirmed by your lab</Badge></p>}
        {confirming && (
          <div className="mt-4 max-w-xl rounded-control border border-warn/40 p-4">
            <p className="mb-2 text-sm text-ink/80">Only do this after the lab in-charge has reviewed the list. It is recorded in the audit log with your note.</p>
            <Textarea label="Note (for example: reviewed with Dr Mehta, 29 Oct)" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
            <div className="mt-3 flex gap-2"><Button onClick={async () => { await confirmAllRanges(reason); setConfirming(false); setReason(""); load(); }} disabled={reason.trim().length < 5}>Confirm all</Button><Button variant="subtle" onClick={() => setConfirming(false)}>Cancel</Button></div>
          </div>
        )}
      </Card>
      <ErrorText>{err}</ErrorText>
      {adding && <AddTest onSaved={load} onClose={() => setAdding(false)} />}
      {edit && <Editor key={edit.code} row={edit} onSaved={load} onClose={() => setEdit(null)} />}
      <Card className="overflow-hidden p-0 sm:p-0">
        <div className="grid gap-3 border-b border-line p-5 sm:grid-cols-[1fr_220px]">
          <Input label="Search tests" value={q} onChange={(e) => setQ(e.target.value)} />
          <Select label="Panel" value={panel} onChange={(e) => setPanel(e.target.value)}><option value="">All panels</option>{panels.map((p) => <option key={p} value={p}>{p}</option>)}</Select>
        </div>
        {!data ? <div className="p-5"><SkeletonRows rows={6} /></div> : rows.length === 0 ? <EmptyState icon="search" title="No tests match" /> : (
          <div className="overflow-x-auto"><table className="w-full text-left text-sm">
            <thead><tr className="border-b border-line text-[13px] text-muted"><th className="px-5 py-3 font-medium">Test</th><th className="px-5 py-3 font-medium">Normal range</th><th className="px-5 py-3 font-medium">Critical</th><th className="px-5 py-3 font-medium">Status</th><th className="px-5 py-3 font-medium" /></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.code} className="border-b border-line last:border-0">
                <td className="px-5 py-2.5"><p className="font-medium text-ink">{r.name}</p><p className="text-xs text-muted">{r.code}, {r.panel}, {r.unit}</p></td>
                <td className="px-5 py-2.5 text-ink/80">{showRange(r.ranges)}</td>
                <td className="px-5 py-2.5 text-xs text-muted">{r.crit_low !== null ? `< ${r.crit_low}` : ""}{r.crit_low !== null && r.crit_high !== null ? "  " : ""}{r.crit_high !== null ? `> ${r.crit_high}` : ""}{r.crit_low === null && r.crit_high === null ? "none" : ""}</td>
                <td className="px-5 py-2.5"><div className="flex flex-wrap gap-1.5"><Badge tone={r.source === "default" ? "neutral" : "info"}>{r.source === "default" ? "Built-in" : r.source === "edited" ? "Edited" : "Your test"}</Badge><Badge tone={r.confirmed ? "good" : "warn"}>{r.confirmed ? "Confirmed" : "Not confirmed"}</Badge></div></td>
                <td className="px-5 py-2.5 text-right"><div className="flex justify-end gap-1"><Button size="sm" variant="subtle" onClick={() => { setEdit(r); window.scrollTo({ top: 0, behavior: "smooth" }); }}>Edit</Button>{!r.confirmed && <Button size="sm" variant="subtle" onClick={async () => { await confirmRange(r.code); load(); }}>Confirm</Button>}</div></td>
              </tr>))}</tbody>
          </table></div>
        )}
      </Card>
    </div>
  );
}
