"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { DashboardShell } from "@/components/dashboard/DashboardShell";
import { CalculatedList, ResultsTable } from "@/components/lab/ResultsTable";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Badge, ErrorText, Hint, SectionTitle, Select, Textarea, fmtDate } from "@/components/ui/Extras";
import { Icon } from "@/components/ui/Icons";
import { Input } from "@/components/ui/Input";
import {
  amendLabOrder, collectLabOrder, deleteLabResult, draftExplanation, errorMessage, extractLabReport, getLabOrder, getLabPanels, getRevisions, openReportPdf, openReportPdfDraft,
  openSampleLabel, patchLabResult, releaseLabOrder, scanSample, submitLabResults, type LabOrder, type Panel, type Revision,
} from "@/lib/api";

export default function LabOrderPage() {
  const orderId = useParams().orderId as string;
  const [order, setOrder] = useState<LabOrder | null>(null);
  const [panels, setPanels] = useState<Panel[]>([]);
  const [vals, setVals] = useState<Record<string, string>>({});
  const [units, setUnits] = useState<Record<string, string>>({});
  const [lang, setLang] = useState<"en" | "hi">("en");
  const [summary, setSummary] = useState("");
  const [items, setItems] = useState<{ code: string; text: string }[]>([]);
  const [seek, setSeek] = useState("");
  const [ack, setAck] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [unmapped, setUnmapped] = useState<{ name: string; value: number; unit: string | null }[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  // sample identity + barcode
  const [cName, setCName] = useState("");
  const [cDob, setCDob] = useState("");
  const [cSkip, setCSkip] = useState("");
  const [needSkip, setNeedSkip] = useState(false);
  const [scan, setScan] = useState("");
  // amendments
  const [amendOpen, setAmendOpen] = useState(false);
  const [amendReason, setAmendReason] = useState("");
  const [revs, setRevs] = useState<Revision[] | null>(null);

  const load = useCallback(async () => { setOrder(await getLabOrder(orderId)); }, [orderId]);
  useEffect(() => { load(); getLabPanels().then(setPanels); }, [load]);
  useEffect(() => {
    if (order?.ai_draft) { setSummary(order.ai_draft.summary); setItems(order.ai_draft.items); setSeek(order.ai_draft.when_to_seek_care ?? ""); }
  }, [order?.ai_draft]);
  useEffect(() => { if (err?.includes("no date of birth")) setNeedSkip(true); }, [err]);
  useEffect(() => { if (order && order.version > 1) getRevisions(orderId).then(setRevs).catch(() => setRevs([])); }, [order?.version, orderId]); // eslint-disable-line react-hooks/exhaustive-deps

  async function run<T>(label: string, fn: () => Promise<T>) {
    setBusy(label); setErr(null);
    try { return await fn(); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(null); }
  }

  if (!order) return <DashboardShell allowedRoles={["lab_tech", "admin"]} title="Lab order"><p className="text-sm text-muted">Loading…</p></DashboardShell>;
  const released = order.status === "released";
  const results = order.results ?? [];
  const myPanels = panels.filter((p) => order.panels.includes(p.code));
  const explanationByCode = Object.fromEntries((order.explanation?.items ?? []).map((i) => [i.code, i.text]));
  const needsCollect = order.status === "ordered";
  const needsScan = order.status === "collected" && !order.sample_verified;

  async function saveEntry() {
    const list = Object.entries(vals).filter(([, v]) => v !== "").map(([code, v]) => ({ code, value: Number(v), unit: units[code] || undefined }));
    const o = await run("save", () => submitLabResults(orderId, list));
    if (o) { setOrder(o); setVals({}); }
  }
  async function upload() {
    if (!file) return;
    const r = await run("extract", () => extractLabReport(orderId, file));
    if (r) { setOrder(r.order); setUnmapped(r.unmapped); setFile(null); }
  }

  return (
    <DashboardShell allowedRoles={["lab_tech", "admin"]} title={order.patient_name ?? "Lab order"}>
      <div className="-mt-4 mb-6 flex flex-wrap items-center gap-2 text-sm text-muted">
        <span className="font-mono text-ink">{order.accession_no}</span>
        <span>{order.panels.join(", ")}, ordered {fmtDate(order.created_at)}</span>
        {order.referring_doctor && <span>Referred by <span className="text-ink">{order.referring_doctor}</span></span>}
        <Badge tone={released ? "good" : "info"}>{order.status.replace("_", " ")}</Badge>
        {order.version > 1 && <Badge tone="warn">Version {order.version}</Badge>}
        {order.priority === "urgent" && <Badge tone="bad">Urgent</Badge>}
      </div>

      {order.version > 1 && !released && (
        <div className="mb-4 rounded-control border border-warn/40 bg-warn/10 p-3 text-sm text-warn"><b>Correcting a released report.</b> Reason on record: {order.amend_reason}. The patient cannot see values until you verify and release version {order.version}.</div>
      )}
      {order.has_critical && <div className="mb-4 rounded-control border border-crit/40 bg-crit/10 p-3 text-sm text-crit"><b>Critical value present.</b> Follow your lab escalation procedure (inform the responsible clinician or care team) before releasing.</div>}
      {order.unconfirmed_ranges.length > 0 && !released && (
        <div className="mb-4 rounded-control border border-info/40 bg-info/10 p-3 text-sm text-info">Reference ranges for {order.unconfirmed_ranges.join(", ")} are built-in defaults that your administrator has not confirmed yet. Ask them to review Reference ranges.</div>
      )}
      <ErrorText>{err}</ErrorText>

      <div className="mt-2 flex flex-col gap-6">
        {!released && (
          <Card>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <SectionTitle>1. Sample</SectionTitle>
              <Button size="sm" variant="ghost" onClick={() => openSampleLabel(orderId)}><Icon name="printer" size={15} /> Print tube label</Button>
            </div>
            {needsCollect && (
              <div className="flex max-w-xl flex-col gap-3">
                <p className="text-sm text-ink/80">Before taking the sample, ask the patient to say their full name and date of birth, and type what they tell you. Do not read it off the screen.</p>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Input label="Full name, as the patient says it" value={cName} onChange={(e) => setCName(e.target.value)} autoComplete="off" />
                  <Input label="Date of birth" type="date" value={cDob} onChange={(e) => setCDob(e.target.value)} />
                </div>
                {needSkip && <Input label="No date of birth on file. Why is a second identifier not possible?" value={cSkip} onChange={(e) => setCSkip(e.target.value)} />}
                <div><Button onClick={() => run("collect", async () => setOrder(await collectLabOrder(orderId, { confirm_name: cName, confirm_dob: cDob || undefined, skip_reason: cSkip || undefined })))}
                  isLoading={busy === "collect"} disabled={!cName.trim()}>Confirm identity and mark collected</Button></div>
              </div>
            )}
            {needsScan && (
              <form className="flex max-w-md flex-col gap-3" onSubmit={async (e) => { e.preventDefault(); const o = await run("scan", () => scanSample(orderId, scan)); if (o) { setOrder(o); setScan(""); } }}>
                <p className="text-sm text-ink/80">Scan the barcode on the tube (or type the number under it). Results can only be entered once it matches this order.</p>
                <Input label="Tube barcode" value={scan} onChange={(e) => setScan(e.target.value)} autoFocus autoComplete="off" />
                <div><Button type="submit" isLoading={busy === "scan"} disabled={scan.trim().length < 3}>Check barcode</Button></div>
              </form>
            )}
            {order.sample_verified && <p className="flex items-center gap-2 text-sm text-ok"><Icon name="check" size={16} /> Patient identity confirmed and tube barcode matched.</p>}
          </Card>
        )}

        {!released && order.sample_verified && (
          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <SectionTitle>2. Enter results from the analyser</SectionTitle>
              <div className="flex flex-col gap-2">
                {myPanels.map((p) => (
                  <div key={p.code}>
                    <p className="mb-1 mt-2 text-[13px] font-medium text-muted">{p.name}</p>
                    {p.tests.map((t) => (
                      <div key={t.code} className="mb-1 flex items-center gap-2 text-sm">
                        <span className="w-40 shrink-0 text-ink/80">{t.name}</span>
                        <input aria-label={t.name} type="number" step="any" className="h-8 w-24 rounded-control border border-line bg-surface px-2 text-ink"
                          value={vals[t.code] ?? ""} onChange={(e) => setVals({ ...vals, [t.code]: e.target.value })} />
                        <input aria-label={`${t.name} unit`} className="h-8 w-24 rounded-control border border-line bg-surface px-2 text-xs text-ink"
                          placeholder={t.unit} value={units[t.code] ?? ""} onChange={(e) => setUnits({ ...units, [t.code]: e.target.value })} />
                      </div>
                    ))}
                  </div>
                ))}
              </div>
              <Button className="mt-3" onClick={saveEntry} isLoading={busy === "save"} disabled={Object.values(vals).every((v) => v === "")}>Save and check values</Button>
              <div className="mt-2"><Hint>Leave the unit empty to use the default shown. Other units (g/L, /cumm, mmol/L) are converted automatically.</Hint></div>
            </Card>
            <Card>
              <SectionTitle>Or upload the analyser report (PDF or image)</SectionTitle>
              <input type="file" accept="application/pdf,image/png,image/jpeg" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="block w-full text-sm text-muted file:mr-3 file:cursor-pointer file:rounded-control file:border-0 file:bg-raised file:px-3 file:py-2 file:text-sm file:font-medium file:text-ink" />
              <Button className="mt-3" onClick={upload} isLoading={busy === "extract"} disabled={!file}>Read values with AI</Button>
              <div className="mt-2"><Hint>AI reads the numbers; rules decide normal or abnormal. Every AI-read value stays unverified until you check it against the source. Patient identity is removed from the text before AI sees it.</Hint></div>
              {unmapped.length > 0 && <div className="mt-3 rounded-control border border-warn/40 p-2 text-xs text-warn"><b>Not recognised (add the test under Reference ranges, or enter manually):</b> {unmapped.map((u) => `${u.name} ${u.value} ${u.unit ?? ""}`).join("; ")}</div>}
            </Card>
          </div>
        )}

        <Card>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <SectionTitle>{released ? "Results" : "3. Results"}</SectionTitle>
            <div className="flex gap-2">
              {!released && results.length > 0 && <Button size="sm" variant="ghost" onClick={() => openReportPdfDraft(orderId)}>Preview report (draft PDF)</Button>}
              {released && <Button size="sm" variant="ghost" onClick={() => openReportPdf(orderId)}><Icon name="printer" size={15} /> Print report</Button>}
              {released && <Button size="sm" variant="ghost" onClick={() => setAmendOpen((v) => !v)}>Amend report</Button>}
            </div>
          </div>
          {amendOpen && (
            <div className="mb-4 rounded-control border border-warn/40 p-4">
              <p className="mb-2 text-sm text-ink/80">Amending reopens the report as a new version. The released version stays on record, the patient sees “under correction”, and they are told again when the corrected report is released.</p>
              <Textarea label="Reason for the correction (kept in the audit trail)" rows={2} value={amendReason} onChange={(e) => setAmendReason(e.target.value)} />
              <div className="mt-3 flex gap-2">
                <Button onClick={() => run("amend", async () => { setOrder(await amendLabOrder(orderId, amendReason)); setAmendOpen(false); setAmendReason(""); })} isLoading={busy === "amend"} disabled={amendReason.trim().length < 10}>Reopen as a new version</Button>
                <Button variant="subtle" onClick={() => setAmendOpen(false)}>Cancel</Button>
              </div>
            </div>
          )}
          {results.length === 0 ? <p className="text-sm text-muted">No results yet.</p> : (
            <>
              <ResultsTable results={results} explanationByCode={explanationByCode}
                actions={released ? undefined : {
                  onSave: (r, v) => run("edit", async () => setOrder(await patchLabResult(orderId, r.id, { value: v }))),
                  onVerify: (r, v) => run("verify", async () => setOrder(await patchLabResult(orderId, r.id, { verified: v }))),
                  onDelete: (r) => run("delete", async () => setOrder(await deleteLabResult(orderId, r.id))),
                }} />
              <CalculatedList items={order.calculated ?? []} />
            </>
          )}
        </Card>

        {!released && results.length > 0 && (
          <Card>
            <SectionTitle>4. Patient explanation (AI drafts, you approve)</SectionTitle>
            <div className="mb-3 flex flex-wrap items-end gap-3">
              <Select label="Language" value={lang} onChange={(e) => setLang(e.target.value as "en" | "hi")}><option value="en">English</option><option value="hi">Hindi</option></Select>
              <Button variant="ghost" onClick={() => run("draft", async () => setOrder(await draftExplanation(orderId, lang)))} isLoading={busy === "draft"}>Draft with AI</Button>
              <Hint>Needs the patient AI consent on file. Without AI you can simply write the summary yourself.</Hint>
            </div>
            <Textarea label="Summary shown to the patient" rows={4} value={summary} onChange={(e) => setSummary(e.target.value)} />
            {items.map((it, i) => (
              <div key={it.code} className="mt-3"><Textarea label={`Note for ${it.code}`} rows={2} value={it.text} onChange={(e) => setItems(items.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))} /></div>
            ))}
            <div className="mt-3"><Textarea label="When to seek care" rows={2} value={seek} onChange={(e) => setSeek(e.target.value)} /></div>
            <div className="mt-4 flex flex-wrap items-center gap-4 border-t border-line pt-4">
              {order.has_critical && <label className="flex items-center gap-2 text-sm text-crit"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> Critical values acknowledged and escalated</label>}
              <Button onClick={() => run("release", async () => setOrder(await releaseLabOrder(orderId, { summary, items, when_to_seek_care: seek, language: lang, acknowledge_critical: ack })))}
                isLoading={busy === "release"} disabled={order.n_unverified > 0 || (order.has_critical && !ack)}>{order.version > 1 ? `Approve and release version ${order.version}` : "Approve and release to patient"}</Button>
              {order.n_unverified > 0 && <span className="text-xs text-warn">Verify {order.n_unverified} AI-read value(s) first.</span>}
            </div>
          </Card>
        )}
        {released && order.explanation && <Card><SectionTitle>Released explanation</SectionTitle><p className="text-sm text-ink/80">{order.explanation.summary}</p>
          <div className="mt-2"><Hint>Approved by {order.explanation.approved_by}{order.explanation.ai_assisted ? ", AI-assisted draft" : ""}. {fmtDate(order.released_at)}</Hint></div></Card>}

        {revs && revs.length > 0 && (
          <Card>
            <SectionTitle>Earlier versions</SectionTitle>
            <div className="flex flex-col divide-y divide-line">
              {revs.map((r) => (
                <div key={r.version} className="py-3 text-sm">
                  <p className="font-medium text-ink">Version {r.version}, corrected by {r.amended_by} on {fmtDate(r.amended_at)}</p>
                  <p className="text-muted">Reason: {r.reason}</p>
                  <p className="mt-1 text-ink/80">{r.snapshot.results.map((x) => `${x.name} ${x.value} ${x.unit}`).join("; ")}</p>
                </div>
              ))}
            </div>
          </Card>
        )}
      </div>
    </DashboardShell>
  );
}
