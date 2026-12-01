"use client";

import clsx from "clsx";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AnalysersTab } from "@/components/admin/AnalysersTab";
import { BillingPanel } from "@/components/billing/BillingPanel";
import { LabSettingsTab } from "@/components/admin/LabSettingsTab";
import { PricesTab } from "@/components/admin/PricesTab";
import { PrivacyTab } from "@/components/admin/PrivacyTab";
import { MessagesTab } from "@/components/admin/MessagesTab";
import { PlatformTab } from "@/components/admin/PlatformTab";
import { RangesTab } from "@/components/admin/RangesTab";
import { StatCard } from "@/components/common/StatCard";
import { DashboardShell, type NavItem } from "@/components/dashboard/DashboardShell";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Badge, ErrorText, Hint, SectionTitle, Select, fmtDate } from "@/components/ui/Extras";
import { EmptyState, SkeletonRows, Skeleton } from "@/components/ui/Feedback";
import { Input } from "@/components/ui/Input";
import { useAuthStore } from "@/store/auth";
import { adminAudit, adminCreateUser, adminListUsers, adminPatchUser, adminResetMfa, adminResetPassword, errorMessage, getOverview, type AdminUser, type Overview } from "@/lib/api";

type Tab = "analytics" | "users" | "ranges" | "prices" | "billing" | "analysers" | "privacy" | "lab" | "messages" | "audit" | "platform";
const NAV: NavItem[] = [
  { id: "analytics", label: "Overview", icon: "grid" },
  { id: "users", label: "Staff and users", icon: "users" },
  { id: "ranges", label: "Reference ranges", icon: "sliders" },
  { id: "prices", label: "Price list", icon: "file" },
  { id: "billing", label: "Billing", icon: "file" },
  { id: "analysers", label: "Analysers", icon: "flask" },
  { id: "privacy", label: "Privacy requests", icon: "lock" },
  { id: "lab", label: "Lab settings", icon: "settings" },
  { id: "messages", label: "Messages", icon: "mail" },
  { id: "audit", label: "Audit log", icon: "shield" },
];
const PLATFORM_NAV: NavItem = { id: "platform", label: "All laboratories", icon: "building" };
const STAFF_ROLES = ["nurse", "reception", "lab_tech", "radiology_tech", "admin"];
const roleLabel = (r: string) => r.replace("_", " ");

export default function AdminHome() {
  const [tab, setTab] = useState<Tab>("analytics");
  const { user } = useAuthStore();
  const nav = useMemo(() => (user?.is_platform_admin ? [...NAV, PLATFORM_NAV] : NAV), [user?.is_platform_admin]);
  const subtitle = { analytics: "Live numbers from your lab, imaging and wards.", users: "Create staff accounts and manage access.", ranges: "Your lab's own ranges, critical limits and extra tests.", prices: "What you charge for each panel, test and scan.", billing: "Invoices and payments, with refunds and voiding.", analysers: "Connect analysers so results arrive without typing.", privacy: "Patients' requests to erase data, and copies of their data.", lab: "Letterhead, signature and sample numbering for printed reports.", messages: "E-mail, SMS and WhatsApp messages sent to patients and staff.", audit: "Who looked at or changed what.", platform: "Create and manage laboratories on this platform." }[tab];
  return (
    <DashboardShell allowedRoles={["admin"]} title={nav.find((n) => n.id === tab)!.label} subtitle={subtitle} nav={nav} active={tab} onNav={(id) => setTab(id as Tab)}>
      {tab === "analytics" && <Analytics />}
      {tab === "users" && <Users />}
      {tab === "ranges" && <RangesTab />}
      {tab === "prices" && <PricesTab />}
      {tab === "billing" && <BillingPanel admin />}
      {tab === "analysers" && <AnalysersTab />}
      {tab === "privacy" && <PrivacyTab />}
      {tab === "lab" && <LabSettingsTab />}
      {tab === "messages" && <MessagesTab />}
      {tab === "audit" && <Audit />}
      {tab === "platform" && <PlatformTab />}
    </DashboardShell>
  );
}

type Counts = Record<string, number>;
const sum = (c?: Counts, keys?: string[]) => Object.entries(c ?? {}).filter(([k]) => !keys || keys.includes(k)).reduce((a, [, n]) => a + Number(n), 0);
const hours = (h: unknown) => (typeof h === "number" ? `${h} h` : "No data yet");
const pct = (p: unknown) => (typeof p === "number" ? `${p}%` : "No data yet");

function BarList({ items, empty }: { items: { label: string; value: number; tone?: "ok" | "warn" | "crit" | "signal" }[]; empty: string }) {
  const max = Math.max(1, ...items.map((i) => i.value));
  if (items.every((i) => i.value === 0)) return <p className="py-2 text-sm text-muted">{empty}</p>;
  const color = { ok: "bg-ok", warn: "bg-warn", crit: "bg-crit", signal: "bg-signal" };
  return (
    <div className="flex flex-col gap-3">
      {items.map((i) => (
        <div key={i.label} className="grid grid-cols-[108px_1fr_28px] items-center gap-3 text-sm">
          <span className="truncate text-ink/80">{i.label}</span>
          <div className="h-2 overflow-hidden rounded-full bg-raised"><div className={clsx("h-full rounded-full", color[i.tone ?? "signal"])} style={{ width: `${(i.value / max) * 100}%` }} /></div>
          <span className="text-right font-medium text-ink">{i.value}</span>
        </div>
      ))}
    </div>
  );
}

function Analytics() {
  const [data, setData] = useState<Overview | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { getOverview().then(setData).catch((e) => setErr(errorMessage(e))); }, []);
  if (err) return <ErrorText>{err}</ErrorText>;
  if (!data) return <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-32 rounded-panel" />)}</div>;

  const p = data.people as { patients: number; ai_consent_rate_pct: number | null; staff_by_role: Counts };
  const m = data.monitoring as { vitals_recorded_24h: number; alerts_24h: number; alerts_by_type: Counts; ward_news2_bands: Counts };
  const l = data.lab as { orders_by_status: Counts; avg_turnaround_hours: number | null; critical_results: number; abnormal_rate_pct: number | null; ai_read_values_awaiting_verification: number };
  const im = data.imaging as { studies_by_status: Counts; studies_by_modality: Counts; avg_turnaround_hours: number | null; retake_suggested_pct: number | null; ai_flagged_studies: number; safety_overrides: number; estimated_total_dose_msv: number };

  const bands = m.ward_news2_bands ?? {};
  const bandTotal = sum(bands);
  const BAND: [string, string, string][] = [["low", "Low", "bg-ok"], ["low_medium", "Low-medium", "bg-warn/60"], ["medium", "Medium", "bg-warn"], ["high", "High", "bg-crit"]];

  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Patients" icon="users" value={p.patients} hint={p.ai_consent_rate_pct === null ? "No patients yet" : `${p.ai_consent_rate_pct}% allow AI assistance`} />
        <StatCard label="Blood tests in progress" icon="flask" value={sum(l.orders_by_status, ["ordered", "collected", "in_review"])} hint={`${sum(l.orders_by_status, ["released"])} released so far`} />
        <StatCard label="Scans in progress" icon="scan" value={sum(im.studies_by_status, ["ordered", "screened", "imaged"])} hint={`${sum(im.studies_by_status, ["released"])} released so far`} />
        <StatCard label="Critical results" icon="alert" value={l.critical_results} tone={l.critical_results > 0 ? "crit" : "ok"} hint={l.critical_results > 0 ? "Each one needed an acknowledged escalation" : "None recorded"} />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <SectionTitle>Wards by early-warning band</SectionTitle>
          {bandTotal === 0 ? <EmptyState icon="activity" title="No readings yet">Record a patient reading as a nurse and the ward bands appear here.</EmptyState> : (
            <>
              <div className="flex h-3 overflow-hidden rounded-full bg-raised">
                {BAND.map(([k, , c]) => (bands[k] ? <div key={k} className={c} style={{ width: `${(bands[k] / bandTotal) * 100}%` }} /> : null))}
              </div>
              <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
                {BAND.map(([k, label, c]) => (
                  <div key={k}><p className="flex items-center gap-1.5 text-xs text-muted"><span className={clsx("h-2 w-2 rounded-full", c)} />{label}</p><p className="mt-0.5 text-xl font-semibold text-ink">{bands[k] ?? 0}</p></div>
                ))}
              </div>
              <Hint>Latest NEWS2 reading per patient. {m.alerts_24h} alerts and {m.vitals_recorded_24h} readings in the last 24 hours.</Hint>
            </>
          )}
        </Card>
        <Card>
          <SectionTitle>Blood tests by stage</SectionTitle>
          <BarList empty="No lab orders yet. Create one from Reception." items={[
            { label: "Ordered", value: l.orders_by_status.ordered ?? 0 }, { label: "Collected", value: l.orders_by_status.collected ?? 0 },
            { label: "Needs review", value: l.orders_by_status.in_review ?? 0, tone: "warn" }, { label: "Released", value: l.orders_by_status.released ?? 0, tone: "ok" }]} />
          <div className="my-5 border-t border-line" />
          <SectionTitle>Scans by type</SectionTitle>
          <BarList empty="No imaging orders yet." items={["xray", "ct", "mri", "ultrasound"].map((k) => ({ label: k === "xray" ? "X-ray" : k === "ct" ? "CT" : k === "mri" ? "MRI" : "Ultrasound", value: im.studies_by_modality[k] ?? 0 }))} />
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <SectionTitle>Speed and quality</SectionTitle>
          <dl className="grid gap-x-8 gap-y-4 sm:grid-cols-2">
            {[
              ["Blood test turnaround", hours(l.avg_turnaround_hours), "Order to release"],
              ["Scan turnaround", hours(im.avg_turnaround_hours), "Order to release"],
              ["Abnormal results", pct(l.abnormal_rate_pct), "Share of all values flagged"],
              ["Retakes suggested", pct(im.retake_suggested_pct), "From the automatic image check"],
              ["AI-read values waiting", String(l.ai_read_values_awaiting_verification), "A technician still has to verify these"],
              ["Studies flagged by AI", String(im.ai_flagged_studies), "Prioritised for faster review"],
              ["Safety overrides", String(im.safety_overrides), "Each has a written reason in the audit log"],
              ["Estimated radiation dose", `${im.estimated_total_dose_msv} mSv`, "Typical dose per exam, summed"],
            ].map(([k, v, h]) => (
              <div key={k}><dt className="text-[13px] text-muted">{k}</dt><dd className="mt-0.5 text-lg font-semibold text-ink">{v}</dd><dd className="text-xs text-muted">{h}</dd></div>
            ))}
          </dl>
        </Card>
        <Card>
          <SectionTitle>Team</SectionTitle>
          <BarList empty="No staff yet." items={Object.entries(p.staff_by_role ?? {}).filter(([r]) => r !== "patient").map(([r, n]) => ({ label: roleLabel(r), value: n }))} />
        </Card>
      </div>
    </div>
  );
}

function Users() {
  const [users, setUsers] = useState<AdminUser[] | null>(null);
  const [q, setQ] = useState("");
  const [f, setF] = useState({ email: "", full_name: "", role: "nurse" });
  const [secret, setSecret] = useState<{ who: string; pw: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(() => { adminListUsers(q || undefined).then(setUsers); }, [q]);
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);

  async function create() {
    setErr(null);
    try { const r = await adminCreateUser(f.email, f.full_name, f.role); setSecret({ who: r.user.email, pw: r.temporary_password }); setF({ email: "", full_name: "", role: f.role }); load(); } catch (e) { setErr(errorMessage(e)); }
  }
  async function act(fn: () => Promise<unknown>) { setErr(null); try { await fn(); load(); } catch (e) { setErr(errorMessage(e)); } }

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <SectionTitle>Create a staff account</SectionTitle>
        <div className="grid gap-3 sm:grid-cols-[1fr_1fr_190px_auto] sm:items-end">
          <Input label="Full name" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} />
          <Input label="Email" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
          <Select label="Role" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{STAFF_ROLES.map((r) => <option key={r} value={r}>{roleLabel(r)}</option>)}</Select>
          <Button onClick={create} disabled={!f.email || !f.full_name}>Create account</Button>
        </div>
        <div className="mt-2"><Hint>Staff cannot register themselves. A temporary password is shown once and must be changed at first sign-in.</Hint></div>
        <div className="mt-2"><ErrorText>{err}</ErrorText></div>
        {secret && (
          <div className="mt-4 rounded-control border border-ok/40 bg-ok/5 p-4 text-sm">
            <p className="text-ink">Temporary password for <b>{secret.who}</b>. Copy it now, it will not be shown again.</p>
            <p className="mt-2 select-all rounded-control bg-surface px-3 py-2 font-mono text-base tracking-wide text-ink">{secret.pw}</p>
          </div>
        )}
      </Card>

      <Card className="overflow-hidden p-0 sm:p-0">
        <div className="border-b border-line p-5"><div className="max-w-sm"><Input label="Search by name or email" value={q} onChange={(e) => setQ(e.target.value)} /></div></div>
        {users === null ? <div className="p-5"><SkeletonRows rows={4} /></div> : users.length === 0 ? <EmptyState icon="users" title="No users match">Try a different name or email.</EmptyState> : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead><tr className="border-b border-line text-[13px] text-muted"><th className="px-5 py-3 font-medium">Name</th><th className="px-5 py-3 font-medium">Role</th><th className="px-5 py-3 font-medium">Status</th><th className="px-5 py-3 font-medium">Actions</th></tr></thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id} className="border-b border-line last:border-0">
                    <td className="px-5 py-3"><p className="font-medium text-ink">{u.full_name}</p><p className="text-xs text-muted">{u.email}</p></td>
                    <td className="px-5 py-3">{u.role === "patient" || u.role === "doctor" ? <Badge>{u.role === "doctor" ? "retired role" : "patient"}</Badge> : (
                      <select aria-label={`Role for ${u.full_name}`} className="h-8 rounded-control border border-line bg-surface px-2 text-[13px] text-ink" value={u.role} onChange={(e) => act(() => adminPatchUser(u.id, { role: e.target.value }))}>
                        {STAFF_ROLES.map((r) => <option key={r} value={r}>{roleLabel(r)}</option>)}</select>)}</td>
                    <td className="px-5 py-3"><div className="flex flex-wrap gap-1.5"><Badge tone={u.is_active ? "good" : "bad"}>{u.is_active ? "Active" : "Disabled"}</Badge>{u.locked && <Badge tone="warn">Locked</Badge>}{u.must_change_password && <Badge tone="info">Temporary password</Badge>}{u.mfa_enabled && <Badge tone="good">2-step on</Badge>}</div></td>
                    <td className="px-5 py-3"><div className="flex gap-1">
                      <Button size="sm" variant="subtle" onClick={() => act(() => adminPatchUser(u.id, { is_active: !u.is_active }))}>{u.is_active ? "Disable" : "Enable"}</Button>
                      {u.mfa_enabled && <Button size="sm" variant="subtle" onClick={() => act(() => adminResetMfa(u.id))}>Reset 2-step</Button>}
                      <Button size="sm" variant="subtle" onClick={() => act(async () => { const r = await adminResetPassword(u.id); setSecret({ who: u.email, pw: r.temporary_password }); })}>Reset password</Button></div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

function Audit() {
  const [rows, setRows] = useState<{ at: string; user: string | null; action: string; resource: string; resource_id: string | null }[] | null>(null);
  const [action, setAction] = useState("");
  useEffect(() => { const t = setTimeout(() => { adminAudit(action || undefined).then(setRows); }, 250); return () => clearTimeout(t); }, [action]);
  return (
    <Card className="overflow-hidden p-0 sm:p-0">
      <div className="border-b border-line p-5"><div className="max-w-sm"><Input label="Filter by action prefix" placeholder="lab. or imaging. or auth." value={action} onChange={(e) => setAction(e.target.value)} /></div></div>
      {rows === null ? <div className="p-5"><SkeletonRows rows={5} /></div> : rows.length === 0 ? <EmptyState icon="shield" title="No matching entries">Actions appear here as soon as staff sign in, order, verify or release.</EmptyState> : (
        <div className="overflow-x-auto"><table className="w-full text-left text-sm">
          <thead><tr className="border-b border-line text-[13px] text-muted"><th className="px-5 py-3 font-medium">When</th><th className="px-5 py-3 font-medium">Who</th><th className="px-5 py-3 font-medium">Action</th><th className="px-5 py-3 font-medium">Record</th></tr></thead>
          <tbody>{rows.map((r, i) => <tr key={i} className="border-b border-line last:border-0"><td className="whitespace-nowrap px-5 py-2.5 text-xs text-muted">{fmtDate(r.at)}</td><td className="px-5 py-2.5 text-ink">{r.user ?? "System"}</td><td className="px-5 py-2.5"><span className="rounded-md bg-raised px-2 py-0.5 font-mono text-xs text-ink">{r.action}</span></td><td className="px-5 py-2.5 text-xs text-muted">{r.resource} {r.resource_id?.slice(0, 8)}</td></tr>)}</tbody>
        </table></div>
      )}
    </Card>
  );
}
