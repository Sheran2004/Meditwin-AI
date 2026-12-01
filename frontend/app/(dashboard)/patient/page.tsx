"use client";

import Link from "next/link";
import { MyBills } from "@/components/billing/MyBills";
import { MyDataRights } from "@/components/privacy/MyDataRights";
import { useAuthStore } from "@/store/auth";
import { useCallback, useEffect, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { VitalsChart } from "@/components/charts/VitalsChart";
import { NewsBadge } from "@/components/common/Flags";
import { DrugInteractionPanel } from "@/components/clinical/DrugInteractionPanel";
import { DashboardShell, type NavItem } from "@/components/dashboard/DashboardShell";
import { CalculatedList, ResultsTable } from "@/components/lab/ResultsTable";
import { ReportCard } from "@/components/reports/ReportCard";
import { ReportUpload } from "@/components/reports/ReportUpload";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Badge, ErrorText, Hint, SectionTitle, Select, fmtDate } from "@/components/ui/Extras";
import { EmptyState, SkeletonRows } from "@/components/ui/Feedback";
import { Input } from "@/components/ui/Input";
import { VitalsForm } from "@/components/vitals/VitalsForm";
import {
  createMyPatientProfile, deleteReport, errorMessage, fetchStudyImageUrl, getDosePassport, getLabTrend, getPatientLabOrders, getPatientStudies, getVitalsTimeline,
  idrs, listPatients, listReports, openReportPdf, screeningSummary, updateConsent,
  type DosePassport, type LabOrder, type Patient, type PatientStudy, type Report, type Vitals,
} from "@/lib/api";

type Tab = "overview" | "labs" | "scans" | "bills" | "tools" | "privacy";
const NAV: NavItem[] = [
  { id: "overview", label: "Overview", icon: "heart" },
  { id: "labs", label: "Blood test results", icon: "flask" },
  { id: "scans", label: "Scans", icon: "scan" },
  { id: "bills", label: "Bills", icon: "file" },
  { id: "tools", label: "Health tools", icon: "pill" },
  { id: "privacy", label: "Privacy", icon: "lock" },
];
const TITLE: Record<Tab, [string, string]> = {
  overview: ["Your health", "Record a reading and see how you are doing."],
  labs: ["Blood test results", "Only results a lab technician has checked and approved appear here."],
  scans: ["Scans", "Preparation instructions, your images and your radiation history."],
  bills: ["Bills", "Invoices and receipts from the laboratory."],
  tools: ["Health tools", "Quick checks, a medicine safety check, and help understanding a report."],
  privacy: ["Privacy", "Control AI assistance and see who can view your data."],
};

export default function PatientHome() {
  const [patient, setPatient] = useState<Patient | null | undefined>(undefined);
  const [tab, setTab] = useState<Tab>("overview");
  useEffect(() => { listPatients().then((l) => setPatient(l[0] ?? null)); }, []);

  if (patient === undefined) return <DashboardShell allowedRoles={["patient"]} title="Your health" nav={NAV} active="overview"><SkeletonRows rows={3} /></DashboardShell>;
  if (patient === null) return <DashboardShell allowedRoles={["patient"]} title="Set up your profile"><Setup onDone={setPatient} /></DashboardShell>;

  return (
    <DashboardShell allowedRoles={["patient"]} title={TITLE[tab][0]} subtitle={TITLE[tab][1]} nav={NAV} active={tab} onNav={(id) => setTab(id as Tab)}>
      {tab === "overview" && <Overview patient={patient} />}
      {tab === "labs" && <Labs patient={patient} />}
      {tab === "scans" && <Scans patient={patient} />}
      {tab === "bills" && <MyBills patientId={patient.id} />}
      {tab === "tools" && <Tools patient={patient} />}
      {tab === "privacy" && <Privacy patient={patient} onChange={setPatient} />}
    </DashboardShell>
  );
}

function Setup({ onDone }: { onDone: (p: Patient) => void }) {
  const [f, setF] = useState({ date_of_birth: "", gender: "", blood_group: "", height_cm: "", weight_kg: "", emergency_contact_name: "", emergency_contact_phone: "" });
  const [consent, setConsent] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  async function save() {
    const body: Record<string, unknown> = { ...f, ai_consent: consent };
    ["height_cm", "weight_kg"].forEach((k) => { if (f[k as keyof typeof f]) body[k] = Number(f[k as keyof typeof f]); });
    Object.keys(body).forEach((k) => { if (body[k] === "") delete body[k]; });
    try { onDone(await createMyPatientProfile(body as Partial<Patient>)); } catch (e) { setErr(errorMessage(e)); }
  }
  return (
    <Card className="max-w-xl">
      <p className="mb-4 text-sm text-ink/75">One-time setup. Your sex and age are used to pick the correct reference ranges for your blood tests.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <Input label="Date of birth" type="date" value={f.date_of_birth} onChange={set("date_of_birth")} />
        <Select label="Sex" value={f.gender} onChange={set("gender")}><option value="">Select…</option><option value="female">Female</option><option value="male">Male</option><option value="other">Other</option></Select>
        <Input label="Height (cm)" type="number" value={f.height_cm} onChange={set("height_cm")} />
        <Input label="Weight (kg)" type="number" value={f.weight_kg} onChange={set("weight_kg")} />
        <Input label="Blood group" value={f.blood_group} onChange={set("blood_group")} />
        <span />
        <Input label="Emergency contact name" value={f.emergency_contact_name} onChange={set("emergency_contact_name")} />
        <Input label="Emergency contact phone (+91…)" value={f.emergency_contact_phone} onChange={set("emergency_contact_phone")} />
      </div>
      <label className="mt-4 flex items-start gap-2 text-sm text-ink/80">
        <input type="checkbox" className="mt-1" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
        <span>I agree that my de-identified report text may be processed by an external AI service to prepare explanations. I can withdraw this at any time in Privacy.</span>
      </label>
      <div className="mt-4 flex items-center gap-3"><Button onClick={save}>Save profile</Button><ErrorText>{err}</ErrorText></div>
    </Card>
  );
}

function Overview({ patient }: { patient: Patient }) {
  const [vitals, setVitals] = useState<Vitals[]>([]);
  const load = useCallback(() => { getVitalsTimeline(patient.id).then(setVitals); }, [patient.id]);
  useEffect(() => { load(); }, [load]);
  const last = vitals[vitals.length - 1];
  return (
    <div className="flex flex-col gap-6">
      {last && (
        <Card>
          <div className="flex flex-wrap items-center gap-3"><SectionTitle>Your latest reading</SectionTitle><NewsBadge score={last.news2_score} band={last.news2_band} /><span className="text-xs text-muted">{fmtDate(last.recorded_at)}</span></div>
          <p className="text-sm text-ink/80">
            {last.news2_band === "low" ? "This reading is in a low-risk range. Keep monitoring as advised by your care team."
              : "This reading needs attention. Please contact your care team soon. If you feel very unwell, have chest pain, trouble breathing or sudden confusion, call 112 now."}
          </p>
          <Hint>The score is a screening aid, not a diagnosis.</Hint>
        </Card>
      )}
      <VitalsForm patientId={patient.id} onRecorded={load} compact />
      <Card><SectionTitle>Vitals timeline</SectionTitle><VitalsChart data={vitals} /></Card>
    </div>
  );
}

function Trend({ patientId, code }: { patientId: string; code: string }) {
  const [t, setT] = useState<{ name: string; unit: string; points: { value: number; at: string }[] } | null>(null);
  useEffect(() => { getLabTrend(patientId, code).then(setT).catch(() => setT(null)); }, [patientId, code]);
  if (!t || t.points.length < 2) return <p className="text-xs text-muted">A trend appears after at least two released results of this test.</p>;
  const data = t.points.map((p) => ({ date: new Date(p.at + "Z").toLocaleDateString(), value: p.value }));
  return (
    <div className="h-48"><p className="mb-1 text-xs text-muted">{t.name} ({t.unit})</p>
      <ResponsiveContainer width="100%" height="90%"><LineChart data={data}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="date" fontSize={11} /><YAxis fontSize={11} domain={["auto", "auto"]} /><Tooltip /><Line type="monotone" dataKey="value" stroke="rgb(var(--signal))" strokeWidth={2} /></LineChart></ResponsiveContainer></div>
  );
}

function Labs({ patient }: { patient: Patient }) {
  const [orders, setOrders] = useState<LabOrder[] | null>(null);
  const [trendCode, setTrendCode] = useState<Record<string, string>>({});
  useEffect(() => { getPatientLabOrders(patient.id).then(setOrders); }, [patient.id]);
  if (!orders) return <Card><SkeletonRows rows={3} /></Card>;
  if (orders.length === 0) return <Card><EmptyState icon="flask" title="No blood tests yet">Results appear here after the lab has checked and approved them.</EmptyState></Card>;
  return (
    <div className="flex flex-col gap-6">
      {orders.map((o) => (
        <Card key={o.id}>
          <div className="mb-3 flex flex-wrap items-center gap-2"><b className="text-ink">{o.panels.join(", ")}</b>
            <Badge tone={o.status === "released" ? "good" : "info"}>{o.status === "released" ? "Results ready" : "In progress"}</Badge><span className="text-xs text-muted">{fmtDate(o.released_at ?? o.created_at)}</span></div>
          {o.status !== "released" && o.version > 1 && <div className="rounded-control border border-warn/40 bg-warn/10 p-3 text-sm text-warn">This report is being corrected by the lab. The earlier values are hidden until the corrected report is approved. Please do not rely on a previous printout.</div>}
          {o.status !== "released" && o.version <= 1 && <p className="text-sm text-muted">The lab is still working on this. You will see the results here once they are approved.</p>}
          {o.status === "released" && o.results && (
            <>
              {o.results.some((r) => r.severity === 2) && <div className="mb-3 rounded-lg border border-crit/40 bg-crit/10 p-3 text-sm text-crit">Some values need prompt medical attention. Please see a doctor today.</div>}
              {o.explanation?.amended && <div className="mb-3 rounded-control border border-info/40 bg-info/10 p-3 text-sm text-info">This is a corrected report (version {o.version}). Reason: {o.explanation.amend_reason}</div>}
              {o.explanation?.summary && <p className="mb-3 text-sm text-ink">{o.explanation.summary}</p>}
              <ResultsTable results={o.results} explanationByCode={Object.fromEntries((o.explanation?.items ?? []).map((i) => [i.code, i.text]))} />
              <CalculatedList items={o.calculated ?? []} />
              {o.explanation?.when_to_seek_care && <p className="mt-3 text-sm text-ink/80"><b>When to seek care:</b> {o.explanation.when_to_seek_care}</p>}
              <Hint>Checked and approved by {o.explanation?.approved_by}{o.explanation?.ai_assisted ? " (explanation drafted with AI assistance)" : ""}. This is information, not a diagnosis. Please discuss it with a physician.</Hint>
              <div className="mt-3"><Button variant="ghost" onClick={() => openReportPdf(o.id)}>Open printable report (PDF)</Button></div>
              <div className="mt-3 max-w-xs"><Select label="Show trend for" value={trendCode[o.id] ?? ""} onChange={(e) => setTrendCode({ ...trendCode, [o.id]: e.target.value })}><option value="">Choose a test…</option>{o.results.map((r) => <option key={r.code} value={r.code}>{r.name}</option>)}</Select></div>
              {trendCode[o.id] && <Trend patientId={patient.id} code={trendCode[o.id]} />}
            </>
          )}
        </Card>
      ))}
    </div>
  );
}

function Scans({ patient }: { patient: Patient }) {
  const [studies, setStudies] = useState<PatientStudy[]>([]);
  const [dose, setDose] = useState<DosePassport | null>(null);
  const [lang, setLang] = useState<"en" | "hi">("en");
  const [img, setImg] = useState<{ id: string; url: string } | null>(null);
  useEffect(() => { getPatientStudies(patient.id).then(setStudies); getDosePassport(patient.id).then(setDose); }, [patient.id]);
  useEffect(() => () => { if (img) URL.revokeObjectURL(img.url); }, [img]);
  return (
    <div className="flex flex-col gap-6">
      {dose && dose.exams.length > 0 && (
        <Card>
          <SectionTitle>Radiation dose passport</SectionTitle>
          <p className="text-sm text-ink/80">Estimated total: <b>{dose.total_msv} mSv</b>, about {dose.equivalent_days_of_natural_background} days of natural background radiation. By year: {Object.entries(dose.by_year).map(([y, v]) => `${y}: ${v} mSv`).join(" · ")}</p>
          <Hint>{dose.note}</Hint>
        </Card>
      )}
      <div className="flex justify-end"><div className="w-40"><Select label="Instructions language" value={lang} onChange={(e) => setLang(e.target.value as "en" | "hi")}><option value="en">English</option><option value="hi">Hindi</option></Select></div></div>
      {studies.length === 0 && <Card><EmptyState icon="scan" title="No scans yet">When a scan is ordered for you, preparation instructions will appear here.</EmptyState></Card>}
      {studies.map((s) => (
        <Card key={s.id}>
          <div className="mb-2 flex flex-wrap items-center gap-2"><b className="text-ink">{s.modality.toUpperCase()} · {s.body_part}</b>
            <Badge tone={s.status === "released" ? "good" : "info"}>{s.status === "released" ? "Completed" : "Scheduled"}</Badge>{s.priority === "urgent" && <Badge tone="bad">Urgent</Badge>}</div>
          {s.status !== "released" && (
            <><p className="text-sm font-medium text-ink/80">How to prepare</p>
              <ul className="mt-1 list-inside list-disc text-sm text-ink/75">{s.prep_instructions[lang].map((p, i) => <li key={i}>{p}</li>)}</ul></>
          )}
          {s.status === "released" && (
            <>
              <p className="whitespace-pre-line text-sm text-ink/80">{s.patient_summary}</p>
              {s.has_image && <Button className="mt-3" variant="ghost" onClick={async () => setImg({ id: s.id, url: await fetchStudyImageUrl(s.id) })}>View my image</Button>}
              {img?.id === s.id && (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={img.url} alt="Your scan" className="mt-3 max-h-96 rounded border border-line" />
              )}
            </>
          )}
        </Card>
      ))}
    </div>
  );
}

function Tools({ patient }: { patient: Patient }) {
  const [sum, setSum] = useState<{ bmi: number | null; bmi_category: string | null; bp: string | null; bp_category: string | null } | null>(null);
  const [reports, setReports] = useState<Report[]>([]);
  const [f, setF] = useState({ age: "", waist: "", activity: "moderate", family: "none" });
  const [res, setRes] = useState<{ score: number; category: string; advice: string; note: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { screeningSummary(patient.id).then(setSum); listReports(patient.id).then(setReports); }, [patient.id]);
  const sex = patient.gender === "female" ? "F" : patient.gender === "male" ? "M" : null;

  async function calc() {
    setErr(null);
    if (!sex) { setErr("Set your sex in the profile first (reception can update it)."); return; }
    try { setRes(await idrs({ age: Number(f.age), waist_cm: Number(f.waist), sex, activity: f.activity, family_history: f.family })); } catch (e) { setErr(errorMessage(e)); }
  }
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-6 lg:grid-cols-2">
        <Card><SectionTitle>Body and blood pressure</SectionTitle>
          <p className="text-sm text-ink/80">BMI: {sum?.bmi ?? "—"} {sum?.bmi_category && <Badge>{sum.bmi_category}</Badge>}</p>
          <p className="mt-1 text-sm text-ink/80">Last BP: {sum?.bp ?? "—"} {sum?.bp_category && <Badge>{sum.bp_category}</Badge>}</p>
          <Hint>BMI uses Asia-Pacific cut-offs. BP categories follow ACC/AHA. Screening only, not a diagnosis.</Hint></Card>
        <Card><SectionTitle>Diabetes risk check (Indian Diabetes Risk Score)</SectionTitle>
          <div className="grid grid-cols-2 gap-3">
            <Input label="Age" type="number" value={f.age} onChange={(e) => setF({ ...f, age: e.target.value })} />
            <Input label="Waist (cm)" type="number" value={f.waist} onChange={(e) => setF({ ...f, waist: e.target.value })} />
            <Select label="Physical activity" value={f.activity} onChange={(e) => setF({ ...f, activity: e.target.value })}><option value="vigorous">Vigorous exercise or strenuous work</option><option value="moderate">Moderate</option><option value="mild">Mild</option><option value="sedentary">Sedentary</option></Select>
            <Select label="Parents with diabetes" value={f.family} onChange={(e) => setF({ ...f, family: e.target.value })}><option value="none">None</option><option value="one_parent">One parent</option><option value="both_parents">Both parents</option></Select>
          </div>
          <Button className="mt-3" onClick={calc} disabled={!f.age || !f.waist}>Calculate</Button>
          <div className="mt-2"><ErrorText>{err}</ErrorText></div>
          {res && <div className="mt-3 text-sm"><p><b>Score {res.score}</b> · <Badge tone={res.category === "High risk" ? "bad" : res.category === "Moderate risk" ? "warn" : "good"}>{res.category}</Badge></p><p className="mt-1 text-ink/80">{res.advice}</p><Hint>{res.note}</Hint></div>}
        </Card>
      </div>
      <DrugInteractionPanel />
      <Card><SectionTitle>Understand a report from another lab</SectionTitle>
        <ReportUpload patientId={patient.id} onUploaded={(r) => setReports((p) => [r, ...p])} />
        <Hint>Needs your AI consent (Privacy tab). Values are checked against reference ranges by rules; AI only explains them.</Hint></Card>
      {reports.map((r) => (
        <div key={r.id}><ReportCard report={r} />
          <button className="mt-1 text-xs font-medium text-crit" onClick={async () => { await deleteReport(patient.id, r.id); setReports(reports.filter((x) => x.id !== r.id)); }}>Delete this report</button></div>
      ))}
    </div>
  );
}

function Privacy({ patient, onChange }: { patient: Patient; onChange: (p: Patient) => void }) {
  const user = useAuthStore((s) => s.user);
  const [err, setErr] = useState<string | null>(null);
  async function toggle() { try { onChange(await updateConsent(patient.id, !patient.ai_consent)); } catch (e) { setErr(errorMessage(e)); } }
  return (
    <div className="flex max-w-2xl flex-col gap-6">
      <Card>
        <SectionTitle>AI-assisted processing</SectionTitle>
        <p className="text-sm text-ink/80">Status: <Badge tone={patient.ai_consent ? "good" : "neutral"}>{patient.ai_consent ? `Allowed${patient.ai_consent_at ? " since " + fmtDate(patient.ai_consent_at) : ""}` : "Not allowed"}</Badge></p>
        <p className="mt-2 text-sm text-ink/75">When allowed, text from your reports is processed by an external AI service to read values and draft plain-language explanations. Your name, phone, email and ID numbers are removed first. Staff always check AI work before you see results. Without consent, staff do everything manually.</p>
        <Button className="mt-3" variant="ghost" onClick={toggle}>{patient.ai_consent ? "Withdraw consent" : "Allow AI assistance"}</Button><ErrorText>{err}</ErrorText>
      </Card>
      <MyDataRights user={user} />
      <Card><SectionTitle>Sign-in and messages</SectionTitle><p className="text-sm text-ink/80">Turn on two-step verification, and choose whether we tell you by e-mail, SMS or WhatsApp when a report is ready.</p><div className="mt-3"><Link href="/account"><Button variant="ghost">Open account and security</Button></Link></div></Card>
      <Card>
        <SectionTitle>Who can see your data</SectionTitle>
        <ul className="list-inside list-disc text-sm text-ink/75">
          <li>Lab technicians: your blood test orders and results.</li><li>Radiology technicians: your imaging orders, screening answers and images.</li>
          <li>Nurses: your vitals, alerts and lab results.</li><li>Reception: your registration details and order status only.</li><li>Every staff access is recorded in an audit log. You can delete reports you uploaded.</li>
        </ul>
      </Card>
    </div>
  );
}
