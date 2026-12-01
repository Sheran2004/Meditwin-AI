"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Badge, ErrorText, Hint, SectionTitle, Textarea, fmtDate } from "@/components/ui/Extras";
import { Input } from "@/components/ui/Input";
import { errorMessage, exportMyData, myErasureRequests, privacyNotice, requestErasure, type ErasureRequest, type PrivacyNotice, type User } from "@/lib/api";

const tone = (s: string) => (s === "pending" ? "warn" : s === "partial" ? "info" : s === "erased" ? "good" : "neutral");
const words: Record<string, string> = { pending: "Waiting for the lab", partial: "Account closed; the lab keeps medical records for the legal period", erased: "Erased", rejected: "Not carried out" };

/** A copy of my data, a request to have it erased, and who to complain to. Both actions ask for the password again. */
export function MyDataRights({ user }: { user: User | null }) {
  const [notice, setNotice] = useState<PrivacyNotice | null>(null);
  const [reqs, setReqs] = useState<ErasureRequest[]>([]);
  const [pw, setPw] = useState("");
  const [code, setCode] = useState("");
  const [reason, setReason] = useState("");
  const [open, setOpen] = useState<"export" | "erase" | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = () => { privacyNotice().then(setNotice).catch(() => undefined); myErasureRequests().then(setReqs).catch(() => undefined); };
  useEffect(load, []);
  const pending = reqs.some((r) => r.status === "pending" || r.status === "partial");

  async function go(kind: "export" | "erase") {
    setBusy(true); setErr(null); setMsg(null);
    try {
      if (kind === "export") { await exportMyData(pw, code || undefined); setMsg("Your data was downloaded as a ZIP file. Keep it private."); }
      else { const r = await requestErasure(pw, reason || undefined, code || undefined); setMsg(r.what_happens_next); load(); }
      setPw(""); setCode(""); setReason(""); setOpen(null);
    } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  }
  const confirm = (kind: "export" | "erase") => (
    <div className="mt-3 flex max-w-sm flex-col gap-3">
      {kind === "erase" && <Textarea label="Why? (optional)" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />}
      <Input label="Confirm with your password" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" />
      {user?.mfa_enabled && <Input label="Code from your authenticator app" inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} />}
      <div className="flex gap-2"><Button onClick={() => go(kind)} isLoading={busy} disabled={!pw}>{kind === "export" ? "Download my data" : "Send the request"}</Button><Button variant="subtle" onClick={() => setOpen(null)}>Cancel</Button></div>
    </div>
  );

  return (
    <>
      <Card>
        <SectionTitle>Your data</SectionTitle>
        <p className="text-sm text-ink/80">You can get a copy of the personal data this laboratory holds about you, or ask for it to be erased.</p>
        <div className="mt-3 flex flex-wrap gap-2"><Button variant="ghost" onClick={() => { setOpen("export"); setMsg(null); setErr(null); }}>Download my data</Button>
          <Button variant="ghost" onClick={() => { setOpen("erase"); setMsg(null); setErr(null); }} disabled={pending}>Ask for my data to be erased</Button></div>
        {open && confirm(open)}
        <div className="mt-2">{msg && <p className="text-sm text-ok">{msg}</p>}<ErrorText>{err}</ErrorText></div>
        <p className="mt-2"><Hint>The download holds only results the lab has released. Medical records must be kept for a legal minimum period, so the lab explains what can be erased now and when the rest can be.</Hint></p>
        {reqs.map((r) => (
          <div key={r.id} className="mt-3 rounded-control border border-line p-3 text-sm">
            <p className="flex flex-wrap items-center gap-2"><Badge tone={tone(r.status)}>{words[r.status]}</Badge><span className="text-muted">asked {fmtDate(r.created_at)}</span></p>
            {r.decision_note && <p className="mt-1 text-ink/80">Lab&apos;s note: {r.decision_note}</p>}
          </div>))}
      </Card>
      {notice && (
        <Card>
          <SectionTitle>Your rights, and who to contact</SectionTitle>
          <ul className="list-inside list-disc text-sm text-ink/75">{notice.rights.map((r) => <li key={r}>{r}</li>)}</ul>
          <p className="mt-3 text-sm text-ink/80">Grievance officer at {notice.laboratory}: {notice.grievance_officer.name || notice.grievance_officer.email ? <b>{[notice.grievance_officer.name, notice.grievance_officer.email].filter(Boolean).join(", ")}</b> : "ask the laboratory's front desk."} Clinical records are kept for {notice.retention_years} years.</p>
        </Card>
      )}
    </>
  );
}
