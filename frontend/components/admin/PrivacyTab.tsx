"use client";

import { useCallback, useEffect, useState } from "react";
import { PatientPicker } from "@/components/common/PatientPicker";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Badge, ErrorText, Hint, SectionTitle, Select, Textarea, fmtDate } from "@/components/ui/Extras";
import { EmptyState, SkeletonRows } from "@/components/ui/Feedback";
import { Input } from "@/components/ui/Input";
import { adminErasureRequests, adminExportPatient, adminRequestErasure, decideErasure, errorMessage, type ErasureRequest, type Patient } from "@/lib/api";

const tone = (s: string) => (s === "pending" ? "warn" : s === "partial" ? "info" : s === "erased" ? "good" : "neutral");
const label: Record<string, string> = { pending: "New", partial: "Account closed, records kept", erased: "Erased", rejected: "Rejected" };

/** Patients' data rights: requests to erase data (decided here, with the legal retention period in view) and copies of a patient's data on request. */
export function PrivacyTab() {
  const [rows, setRows] = useState<ErasureRequest[] | null>(null);
  const [show, setShow] = useState("open");
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(() => { adminErasureRequests().then(setRows).catch((e) => setErr(errorMessage(e))); }, []);
  useEffect(load, [load]);
  const list = (rows ?? []).filter((r) => (show === "open" ? ["pending", "partial"].includes(r.status) : show === "all" ? true : r.status === show));

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div><SectionTitle>Erasure requests</SectionTitle>
            <p className="max-w-3xl text-sm text-ink/80">Medical records have to be kept for a legal minimum period, so a request is never a simple delete. You can <b>close the account</b> now (login, contact details and uploads are removed, clinical records stay) and <b>erase everything</b> once the period has passed. Invoices are always kept, without the patient&apos;s name. Decisions are recorded and the patient is told by e-mail.</p></div>
          <div className="w-52"><Select label="Show" value={show} onChange={(e) => setShow(e.target.value)}><option value="open">Open</option><option value="erased">Erased</option><option value="rejected">Rejected</option><option value="all">All</option></Select></div>
        </div>
      </Card>
      <ErrorText>{err}</ErrorText>
      {rows === null ? <SkeletonRows rows={2} /> : list.length === 0 ? <Card><EmptyState icon="shield" title="No requests">Nothing waiting. Patients can ask from their Privacy page, or you can record a request below.</EmptyState></Card> : list.map((r) => <Request key={r.id} r={r} onDone={load} />)}
      <OnBehalf onDone={load} />
    </div>
  );
}

function Request({ r, onDone }: { r: ErasureRequest; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const ret = r.retention;
  async function act(action: "reject" | "close_account" | "erase") {
    if (action === "erase" && !window.confirm("This permanently deletes this patient's clinical records. It cannot be undone. Continue?")) return;
    setBusy(true); setErr(null);
    try { await decideErasure(r.id, action, note); onDone(); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  }
  const open = r.status === "pending" || r.status === "partial";
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-2"><p className="font-medium text-ink">{r.patient_name} <span className="text-xs font-normal text-muted">asked {fmtDate(r.created_at)}</span></p><Badge tone={tone(r.status)}>{label[r.status]}</Badge></div>
      {r.reason && <p className="mt-2 text-sm text-ink/80">“{r.reason}”</p>}
      {r.decision_note && <p className="mt-2 text-sm text-muted">Decision: {r.decision_note}</p>}
      {open && ret && (
        <div className="mt-3 rounded-control bg-raised p-3 text-sm text-ink/80">
          <p>Records held: {ret.clinical_records.lab_reports} lab reports, {ret.clinical_records.scans} scans, {ret.clinical_records.vitals} vitals readings. Retention period set for this lab: {ret.retention_years} years.</p>
          {ret.can_erase ? <p className="mt-1 text-ok">Everything may be erased now.</p> : <p className="mt-1 text-warn">{ret.blocking_reasons.join(" ")}</p>}
        </div>
      )}
      {open && (
        <div className="mt-3">
          <Textarea label="Your note (kept on record, and sent to the patient)" rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
          <div className="mt-3 flex flex-wrap gap-2">
            {r.status === "pending" && <Button variant="ghost" onClick={() => act("close_account")} isLoading={busy} disabled={note.trim().length < 5}>Close the account, keep records</Button>}
            <Button variant="danger" onClick={() => act("erase")} disabled={busy || note.trim().length < 5 || !ret?.can_erase}>Erase everything</Button>
            {r.status === "pending" && <Button variant="subtle" onClick={() => act("reject")} disabled={busy || note.trim().length < 5}>Reject, with this reason</Button>}
          </div>
        </div>
      )}
      <div className="mt-2"><ErrorText>{err}</ErrorText></div>
    </Card>
  );
}

function OnBehalf({ onDone }: { onDone: () => void }) {
  const [p, setP] = useState<Patient | null>(null);
  const [pw, setPw] = useState("");
  const [code, setCode] = useState("");
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const run = async (fn: () => Promise<unknown>, ok: string) => { setErr(null); setMsg(null); try { await fn(); setMsg(ok); onDone(); } catch (e) { setErr(errorMessage(e)); } };
  return (
    <Card>
      <SectionTitle>For a patient who asked at the desk or in writing</SectionTitle>
      <PatientPicker onSelect={(x) => { setP(x); setMsg(null); setErr(null); }} />
      {p && (
        <div className="mt-4 grid gap-6 lg:grid-cols-2">
          <div className="flex flex-col gap-2">
            <p className="text-sm font-medium text-ink">Copy of {p.full_name}&apos;s data</p>
            <Input label="Your password (to confirm it is you)" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" />
            <Input label="Your authenticator code (if two-step is on)" value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" />
            <div><Button variant="ghost" onClick={() => run(() => adminExportPatient(p.id, pw, code || undefined), "Downloaded. Hand it over privately.")} disabled={!pw}>Download ZIP</Button></div>
            <Hint>Only released results are included. Keep the file private: it holds health information.</Hint>
          </div>
          <div className="flex flex-col gap-2">
            <p className="text-sm font-medium text-ink">Record an erasure request</p>
            <Textarea label="How did the patient ask? (in person, signed form...)" rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
            <div><Button onClick={() => run(() => adminRequestErasure(p.id, note), "Request recorded. It appears in the list above.")} disabled={note.trim().length < 5}>Record request</Button></div>
          </div>
        </div>
      )}
      <div className="mt-2">{msg && <p className="text-sm text-ok">{msg}</p>}<ErrorText>{err}</ErrorText></div>
    </Card>
  );
}
