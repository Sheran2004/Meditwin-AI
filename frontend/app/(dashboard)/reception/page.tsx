"use client";

import { useEffect, useState } from "react";
import { BillingPanel } from "@/components/billing/BillingPanel";
import { PatientPicker } from "@/components/common/PatientPicker";
import { DashboardShell, type NavItem } from "@/components/dashboard/DashboardShell";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Badge, ErrorText, Hint, SectionTitle, Select, Textarea, fmtDate } from "@/components/ui/Extras";
import { EmptyState } from "@/components/ui/Feedback";
import { Input } from "@/components/ui/Input";
import { createLabOrder, createStudy, errorMessage, getLabPanels, getOrg, listLabOrders, listStudies, staffRegisterPatient, updateConsent, type LabOrder, type Panel, type Patient, type Study } from "@/lib/api";

type Tab = "register" | "orders" | "billing" | "queue";
const NAV: NavItem[] = [
  { id: "register", label: "Register patient", icon: "userPlus" },
  { id: "orders", label: "Create orders", icon: "clipboard" },
  { id: "billing", label: "Billing", icon: "file" },
  { id: "queue", label: "Queues", icon: "clock" },
];
const TITLE: Record<Tab, [string, string]> = {
  register: ["Register a patient", "Create the login, record consent and hand over a temporary password."],
  orders: ["Create orders", "Find a patient, then order blood tests or a scan."],
  billing: ["Billing", "Bill a patient's orders, take payments, print invoices and receipts."],
  queue: ["Queues", "Where each order is right now. Clinical details are not shown here."],
};

export default function ReceptionHome() {
  const [tab, setTab] = useState<Tab>("register");
  return (
    <DashboardShell allowedRoles={["reception", "admin"]} title={TITLE[tab][0]} subtitle={TITLE[tab][1]} nav={NAV} active={tab} onNav={(id) => setTab(id as Tab)}>
      {tab === "register" && <Register />}
      {tab === "orders" && <Orders />}
      {tab === "billing" && <BillingPanel />}
      {tab === "queue" && <Queues />}
    </DashboardShell>
  );
}

function Register() {
  const [f, setF] = useState({ full_name: "", email: "", date_of_birth: "", gender: "", blood_group: "", emergency_contact_name: "", emergency_contact_phone: "", phone: "" });
  const [notify, setNotify] = useState({ sms: false, whatsapp: false, email: false });
  const [regLink, setRegLink] = useState<string | null>(null);
  useEffect(() => { getOrg().then((o) => setRegLink(window.location.origin + o.registration_link_path)).catch(() => undefined); }, []);
  const [consent, setConsent] = useState(false);
  const [method, setMethod] = useState<"verbal" | "written">("verbal");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [done, setDone] = useState<{ name: string; email: string; pw: string } | null>(null);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });

  async function submit() {
    setBusy(true); setErr(null); setDone(null);
    const body: Record<string, unknown> = { ...f, ai_consent: consent, consent_method: consent ? method : null, notify_sms: notify.sms, notify_whatsapp: notify.whatsapp, notify_email: notify.email };
    Object.keys(body).forEach((k) => { if (body[k] === "" || body[k] === null) delete body[k]; });
    try {
      const r = await staffRegisterPatient(body);
      setDone({ name: r.patient.full_name, email: r.patient.email, pw: r.temporary_password });
      setF({ full_name: "", email: "", date_of_birth: "", gender: "", blood_group: "", emergency_contact_name: "", emergency_contact_phone: "", phone: "" }); setConsent(false); setNotify({ sms: false, whatsapp: false, email: false });
    } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card>
        <SectionTitle>New patient</SectionTitle>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Input label="Full name" value={f.full_name} onChange={set("full_name")} />
          <Input label="Email (used to sign in)" type="email" value={f.email} onChange={set("email")} />
          <Input label="Date of birth" type="date" value={f.date_of_birth} onChange={set("date_of_birth")} />
          <Select label="Sex (needed for correct lab ranges)" value={f.gender} onChange={set("gender")}>
            <option value="">Not specified</option><option value="female">Female</option><option value="male">Male</option><option value="other">Other</option>
          </Select>
          <Input label="Blood group" value={f.blood_group} onChange={set("blood_group")} />
          <span />
          <Input label="Emergency contact name" value={f.emergency_contact_name} onChange={set("emergency_contact_name")} />
          <Input label="Emergency contact phone (+91…)" value={f.emergency_contact_phone} onChange={set("emergency_contact_phone")} />
          <Input label="Patient mobile number (+91…)" value={f.phone} onChange={set("phone")} />
        </div>
        <div className="mt-3 flex flex-wrap gap-x-5 gap-y-2 text-sm text-ink/80">
          <span className="text-muted">Tell the patient when a report is ready by:</span>
          <label className="flex items-center gap-1.5"><input type="checkbox" checked={notify.sms} onChange={(e) => setNotify({ ...notify, sms: e.target.checked })} disabled={!f.phone} /> SMS</label>
          <label className="flex items-center gap-1.5"><input type="checkbox" checked={notify.whatsapp} onChange={(e) => setNotify({ ...notify, whatsapp: e.target.checked })} disabled={!f.phone} /> WhatsApp</label>
          <label className="flex items-center gap-1.5"><input type="checkbox" checked={notify.email} onChange={(e) => setNotify({ ...notify, email: e.target.checked })} /> E-mail</label>
        </div>
        <div className="mt-4 rounded-control border border-line p-3">
          <label className="flex items-start gap-2 text-sm text-ink/80">
            <input type="checkbox" className="mt-1" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
            <span>The patient agrees that their de-identified report text may be processed by an external AI service to help staff prepare results and explanations. They can withdraw this any time.</span>
          </label>
          {consent && <div className="mt-2 max-w-xs"><Select label="How was consent taken?" value={method} onChange={(e) => setMethod(e.target.value as "verbal" | "written")}><option value="verbal">Verbal</option><option value="written">Written</option></Select></div>}
        </div>
        <div className="mt-4 flex items-center gap-3"><Button onClick={submit} isLoading={busy} disabled={!f.full_name || !f.email}>Register patient</Button><ErrorText>{err}</ErrorText></div>
      </Card>
      <div className="flex flex-col gap-6">
      {regLink && <Card className="h-fit"><SectionTitle>Patient self-registration link</SectionTitle><p className="select-all break-all rounded-control bg-raised px-3 py-2 font-mono text-sm text-ink">{regLink}</p><div className="mt-2"><Hint>Patients who use this link join this lab. Share it on your desk card or website.</Hint></div></Card>}
      {done && (
        <Card className="h-fit border-ok/40">
          <SectionTitle>Registered: {done.name}</SectionTitle>
          <p className="text-sm text-ink/75">Sign-in email: <b>{done.email}</b></p>
          <p className="mt-2 text-sm text-ink/75">Temporary password (shown only once):</p>
          <p className="my-2 select-all rounded-control bg-raised px-3 py-2 font-mono text-base text-ink">{done.pw}</p>
          <Hint>Give it to the patient privately. They must choose their own password at first sign-in.</Hint>
        </Card>
      )}
      </div>
    </div>
  );
}

function Orders() {
  const [patient, setPatient] = useState<Patient | null>(null);
  const [panels, setPanels] = useState<Panel[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [priority, setPriority] = useState<"routine" | "urgent">("routine");
  const [modality, setModality] = useState("xray");
  const [part, setPart] = useState("chest");
  const [indication, setIndication] = useState("");
  const [doctor, setDoctor] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { getLabPanels().then(setPanels); }, []);

  const flash = (m: string) => { setMsg(m); setErr(null); };
  async function lab() { try { await createLabOrder(patient!.id, picked, priority, doctor); flash("Blood-test order created."); setPicked([]); } catch (e) { setErr(errorMessage(e)); } }
  async function img() { try { await createStudy({ patient_id: patient!.id, modality, body_part: part, priority, indication: indication || undefined, referring_doctor: doctor.trim() || undefined }); flash("Imaging order created."); setIndication(""); } catch (e) { setErr(errorMessage(e)); } }
  async function consent(v: boolean) { try { setPatient(await updateConsent(patient!.id, v, "verbal")); flash(v ? "Consent recorded (verbal)." : "Consent withdrawn."); } catch (e) { setErr(errorMessage(e)); } }

  return (
    <div className="grid gap-6 lg:grid-cols-3">
      <Card><PatientPicker onSelect={(p) => { setPatient(p); setMsg(null); }} /></Card>
      <div className="flex flex-col gap-6 lg:col-span-2">
        {!patient && <Card><EmptyState icon="search" title="Choose a patient first">Search by name or email on the left, then pick blood tests or a scan.</EmptyState></Card>}
        {patient && (
          <>
            <Card>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div><p className="font-semibold text-ink">{patient.full_name}</p><p className="text-xs text-muted">{patient.email} · {patient.gender ?? "sex not set"}</p></div>
                <div className="flex items-center gap-2"><Badge tone={patient.ai_consent ? "good" : "neutral"}>{patient.ai_consent ? "AI consent on file" : "No AI consent"}</Badge>
                  <Button variant="ghost" onClick={() => consent(!patient.ai_consent)}>{patient.ai_consent ? "Record withdrawal" : "Record verbal consent"}</Button></div>
              </div>
              <div className="mt-3"><Select label="Priority" value={priority} onChange={(e) => setPriority(e.target.value as "routine" | "urgent")}><option value="routine">Routine</option><option value="urgent">Urgent</option></Select></div>
              <div className="mt-3"><Input label="Referring doctor (optional, as the patient or slip says)" value={doctor} onChange={(e) => setDoctor(e.target.value)} maxLength={120} placeholder="Dr. A. Sharma, City Clinic" /></div>
            </Card>
            <Card>
              <SectionTitle>Blood tests</SectionTitle>
              <div className="grid gap-2 sm:grid-cols-2">
                {panels.map((p) => (
                  <label key={p.code} className="flex cursor-pointer items-start gap-2 rounded-control border border-line p-3 text-sm transition-colors hover:bg-raised/60">
                    <input type="checkbox" className="mt-1" checked={picked.includes(p.code)} onChange={(e) => setPicked(e.target.checked ? [...picked, p.code] : picked.filter((c) => c !== p.code))} />
                    <span><b>{p.name}</b><br /><span className="text-xs text-muted">{p.tests.map((t) => t.name).join(", ")}</span></span>
                  </label>
                ))}
              </div>
              <Button className="mt-3" onClick={lab} disabled={picked.length === 0}>Create blood-test order</Button>
            </Card>
            <Card>
              <SectionTitle>Imaging</SectionTitle>
              <div className="grid gap-3 sm:grid-cols-2">
                <Select label="Type" value={modality} onChange={(e) => setModality(e.target.value)}><option value="xray">X-ray</option><option value="ct">CT</option><option value="mri">MRI</option><option value="ultrasound">Ultrasound</option></Select>
                <Select label="Body part" value={part} onChange={(e) => setPart(e.target.value)}>{["chest", "abdomen", "pelvis", "head", "spine", "extremity", "other"].map((b) => <option key={b} value={b}>{b}</option>)}</Select>
              </div>
              <div className="mt-3"><Textarea label="Reason for the scan (optional)" rows={2} value={indication} onChange={(e) => setIndication(e.target.value)} /></div>
              <Button className="mt-3" onClick={img}>Create imaging order</Button>
            </Card>
            {msg && <p className="text-sm text-ok">{msg}</p>}<ErrorText>{err}</ErrorText>
          </>
        )}
      </div>
    </div>
  );
}

function Queues() {
  const [labs, setLabs] = useState<LabOrder[]>([]);
  const [studies, setStudies] = useState<Study[]>([]);
  useEffect(() => { listLabOrders().then(setLabs); listStudies().then(setStudies); }, []);
  const tone = (s: string) => (s === "released" ? "good" : s === "ordered" ? "neutral" : "info");
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card><SectionTitle>Blood-test queue</SectionTitle>
        {labs.length === 0 && <EmptyState icon="flask" title="No blood tests ordered yet" />}
        {labs.map((o) => <div key={o.id} className="flex items-center justify-between border-t border-line py-2.5 text-sm first:border-0">
          <span><b>{o.patient_name}</b> · {o.panels.join(", ")} {o.priority === "urgent" && <Badge tone="bad">Urgent</Badge>}<br /><span className="text-xs text-muted">{fmtDate(o.created_at)}</span></span><Badge tone={tone(o.status)}>{o.status}</Badge></div>)}
      </Card>
      <Card><SectionTitle>Imaging queue</SectionTitle>
        {studies.length === 0 && <EmptyState icon="scan" title="No scans ordered yet" />}
        {studies.map((s) => <div key={s.id} className="flex items-center justify-between border-t border-line py-2.5 text-sm first:border-0">
          <span><b>{s.patient_name}</b> · {s.modality.toUpperCase()} {s.body_part} {s.priority === "urgent" && <Badge tone="bad">Urgent</Badge>}<br /><span className="text-xs text-muted">{fmtDate(s.created_at)}</span></span><Badge tone={tone(s.status)}>{s.status}</Badge></div>)}
      </Card>
    </div>
  );
}
