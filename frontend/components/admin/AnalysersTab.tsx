"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Badge, ErrorText, Hint, SectionTitle, Select, fmtDate } from "@/components/ui/Extras";
import { EmptyState, SkeletonRows } from "@/components/ui/Feedback";
import { Input } from "@/components/ui/Input";
import { createInstrument, errorMessage, getInstrumentCodes, getLabPanels, listInstruments, patchInstrument, putInstrumentCodes, rotateInstrumentKey, type Instrument } from "@/lib/api";

type Row = { instrument_code: string; analyte_code: string; unit: string };

export function AnalysersTab() {
  const [list, setList] = useState<Instrument[] | null>(null);
  const [name, setName] = useState("");
  const [model, setModel] = useState("");
  const [proto, setProto] = useState<"hl7" | "astm">("hl7");
  const [key, setKey] = useState<{ name: string; key: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = () => listInstruments().then(setList).catch((e) => setErr(errorMessage(e)));
  useEffect(() => { load(); }, []);

  async function add() {
    setErr(null);
    try { const r = await createInstrument({ name, vendor_model: model || undefined, protocol: proto }); setKey({ name: r.instrument.name, key: r.api_key }); setName(""); setModel(""); load(); } catch (e) { setErr(errorMessage(e)); }
  }
  return (
    <div className="flex flex-col gap-5">
      <Card>
        <SectionTitle>Connect an analyser</SectionTitle>
        <p className="mb-3 max-w-2xl text-sm text-ink/80">A small bridge program on a PC in the lab receives the analyser&apos;s results and sends them here. Add the analyser, copy its key into the bridge, then map the analyser&apos;s test codes to your tests. Results always arrive <b>unverified</b>: a technician still checks and releases them.</p>
        <div className="grid gap-3 sm:grid-cols-[1fr_1fr_150px_auto] sm:items-end">
          <Input label="Name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Haematology analyser" />
          <Input label="Make and model (optional)" value={model} onChange={(e) => setModel(e.target.value)} />
          <Select label="Speaks" value={proto} onChange={(e) => setProto(e.target.value as "hl7" | "astm")}><option value="hl7">HL7</option><option value="astm">ASTM</option></Select>
          <Button onClick={add} disabled={name.trim().length < 2}>Add analyser</Button>
        </div>
        <div className="mt-2"><Hint>Not sure which? Ask the analyser&apos;s vendor for its &quot;LIS interface&quot; document. Setup steps are in the bridge&apos;s README.</Hint></div>
        <ErrorText>{err}</ErrorText>
        {key && (
          <div className="mt-4 rounded-control border border-warn/40 bg-warn/10 p-4 text-sm">
            <p className="text-ink">Key for <b>{key.name}</b>. Copy it into the bridge now. It is shown once and cannot be read back.</p>
            <p className="my-2 select-all break-all rounded-control bg-surface px-3 py-2 font-mono text-sm text-ink">{key.key}</p>
            <div className="flex gap-2"><Button size="sm" variant="ghost" onClick={() => navigator.clipboard?.writeText(key.key)}>Copy</Button><Button size="sm" variant="subtle" onClick={() => setKey(null)}>I have saved it</Button></div>
          </div>
        )}
      </Card>
      {list === null ? <SkeletonRows rows={2} /> : list.length === 0 ? <Card><EmptyState icon="settings" title="No analysers connected">Add one above when you are ready to connect an analyser.</EmptyState></Card> : list.map((i) => <InstrumentCard key={i.id} i={i} onChange={load} onKey={(k) => setKey({ name: i.name, key: k })} />)}
    </div>
  );
}

function InstrumentCard({ i, onChange, onKey }: { i: Instrument; onChange: () => void; onKey: (k: string) => void }) {
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<Row[]>([]);
  const [tests, setTests] = useState<{ code: string; name: string }[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  async function toggle() {
    if (!open) {
      try {
        const [codes, panels] = await Promise.all([getInstrumentCodes(i.id), getLabPanels()]);
        setRows(codes.map((c) => ({ instrument_code: c.instrument_code, analyte_code: c.analyte_code, unit: c.unit ?? "" })));
        setTests(panels.flatMap((p) => p.tests.map((t) => ({ code: t.code, name: t.name }))));
      } catch (e) { setErr(errorMessage(e)); return; }
    }
    setOpen(!open);
  }
  async function save() {
    setErr(null); setMsg(null);
    try { await putInstrumentCodes(i.id, rows.filter((r) => r.instrument_code.trim() && r.analyte_code).map((r) => ({ instrument_code: r.instrument_code.trim(), analyte_code: r.analyte_code, unit: r.unit.trim() || null }))); setMsg("Saved."); onChange(); } catch (e) { setErr(errorMessage(e)); }
  }
  const set = (n: number, patch: Partial<Row>) => setRows(rows.map((r, j) => (j === n ? { ...r, ...patch } : r)));
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div><p className="font-medium text-ink">{i.name} <Badge tone={i.active ? "good" : "neutral"}>{i.active ? "Active" : "Switched off"}</Badge> <Badge tone="info">{i.protocol.toUpperCase()}</Badge></p>
          <p className="text-xs text-muted">{i.vendor_model ?? "Model not set"} · key {i.key_prefix}… · {i.last_seen_at ? `last heard from ${fmtDate(i.last_seen_at)}` : "never heard from"} · {i.codes} codes mapped</p></div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="ghost" onClick={toggle}>{open ? "Close code map" : "Code map"}</Button>
          <Button size="sm" variant="subtle" onClick={async () => { await patchInstrument(i.id, { active: !i.active }); onChange(); }}>{i.active ? "Switch off" : "Switch on"}</Button>
          <Button size="sm" variant="subtle" onClick={async () => { if (window.confirm("Make a new key? The old key stops working at once and the bridge needs the new one.")) { const r = await rotateInstrumentKey(i.id); onKey(r.api_key); onChange(); } }}>New key</Button>
        </div>
      </div>
      {open && (
        <div className="mt-4 border-t border-line pt-4">
          <p className="mb-2 text-sm text-ink/80">The analyser&apos;s own code for each test (for example <span className="font-mono">WBC</span> or <span className="font-mono">718-7</span>) and which of your tests it means. Codes that match one of your test names need no entry.</p>
          <div className="flex flex-col gap-2">
            {rows.map((r, n) => (
              <div key={n} className="grid gap-2 sm:grid-cols-[1fr_1.4fr_110px_auto]">
                <Input label={n === 0 ? "Analyser code" : ""} aria-label="Analyser code" value={r.instrument_code} onChange={(e) => set(n, { instrument_code: e.target.value })} />
                <Select label={n === 0 ? "Your test" : ""} aria-label="Your test" value={r.analyte_code} onChange={(e) => set(n, { analyte_code: e.target.value })}><option value="">Choose…</option>{tests.map((t) => <option key={t.code} value={t.code}>{t.name}</option>)}</Select>
                <Input label={n === 0 ? "Unit if none sent" : ""} aria-label="Unit" value={r.unit} onChange={(e) => set(n, { unit: e.target.value })} />
                <Button variant="subtle" onClick={() => setRows(rows.filter((_, j) => j !== n))}>Remove</Button>
              </div>))}
          </div>
          <div className="mt-3 flex items-center gap-3"><Button variant="ghost" onClick={() => setRows([...rows, { instrument_code: "", analyte_code: "", unit: "" }])}>Add a code</Button><Button onClick={save}>Save code map</Button>{msg && <span className="text-sm text-ok">{msg}</span>}</div>
        </div>
      )}
      <div className="mt-2"><ErrorText>{err}</ErrorText></div>
    </Card>
  );
}
