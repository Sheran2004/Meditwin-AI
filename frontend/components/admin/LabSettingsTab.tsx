"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Badge, ErrorText, Hint, SectionTitle, Textarea } from "@/components/ui/Extras";
import { Skeleton } from "@/components/ui/Feedback";
import { Input } from "@/components/ui/Input";
import { deleteSignature, errorMessage, getOrg, updateOrg, uploadSignature, type OrgSettings } from "@/lib/api";

export function LabSettingsTab() {
  const [o, setO] = useState<OrgSettings | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { getOrg().then(setO).catch((e) => setErr(errorMessage(e))); }, []);
  if (!o) return <Skeleton className="h-64 rounded-panel" />;
  const set = (k: keyof OrgSettings) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setO({ ...o, [k]: e.target.value });

  async function save() {
    setBusy(true); setErr(null); setMsg(null);
    try {
      setO(await updateOrg({ name: o!.name, address: o!.address ?? "", phone: o!.phone ?? "", email: o!.email ?? "", accreditation: o!.accreditation ?? "", report_footer: o!.report_footer ?? "",
        signatory_name: o!.signatory_name ?? "", signatory_title: o!.signatory_title ?? "", accession_prefix: o!.accession_prefix,
        tax_pct: o!.tax_pct, tax_label: o!.tax_label ?? "", tax_registration: o!.tax_registration ?? "", invoice_footer: o!.invoice_footer ?? "",
        grievance_officer_name: o!.grievance_officer_name ?? "", grievance_officer_email: o!.grievance_officer_email ?? "", retention_years: Number(o!.retention_years) }));
      setMsg("Saved. New printed reports use these details.");
    } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  }
  async function sig(file: File | null) {
    if (!file) return;
    setErr(null);
    try { setO(await uploadSignature(file)); setMsg("Signature saved."); } catch (e) { setErr(errorMessage(e)); }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
      <Card>
        <SectionTitle>Letterhead on printed reports</SectionTitle>
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="sm:col-span-2"><Input label="Laboratory name" value={o.name} onChange={set("name")} /></div>
          <div className="sm:col-span-2"><Textarea label="Address" rows={2} value={o.address ?? ""} onChange={set("address")} /></div>
          <Input label="Phone" value={o.phone ?? ""} onChange={set("phone")} />
          <Input label="E-mail" value={o.email ?? ""} onChange={set("email")} />
          <div className="sm:col-span-2"><Input label="Accreditation line (printed as you type it)" placeholder="NABL certificate no. ..." value={o.accreditation ?? ""} onChange={set("accreditation")} /></div>
          <Input label="Authorised signatory" value={o.signatory_name ?? ""} onChange={set("signatory_name")} />
          <Input label="Qualification / title" value={o.signatory_title ?? ""} onChange={set("signatory_title")} />
          <div className="sm:col-span-2"><Textarea label="Footer note" rows={2} value={o.report_footer ?? ""} onChange={set("report_footer")} /></div>
          <Input label="Sample number prefix (max 8 letters or digits)" value={o.accession_prefix} onChange={set("accession_prefix")} maxLength={8} />
        </div>
        <p className="mb-2 mt-6 text-sm font-semibold text-ink">Invoices</p>
        <div className="grid gap-3 sm:grid-cols-3">
          <Input label="Tax on invoices (%)" type="number" step="0.01" min="0" max="28" value={o.tax_pct} onChange={set("tax_pct")} />
          <Input label="Tax name (for example GST)" value={o.tax_label ?? ""} onChange={set("tax_label")} />
          <Input label="Registration line (printed as typed)" value={o.tax_registration ?? ""} onChange={set("tax_registration")} />
          <div className="sm:col-span-3"><Textarea label="Invoice footer" rows={2} value={o.invoice_footer ?? ""} onChange={set("invoice_footer")} /></div>
        </div>
        <p className="mt-2"><Hint>Keep tax at 0 unless your accountant tells you that your tests are taxable. MediTwin does not decide this and never checks a registration number.</Hint></p>
        <p className="mb-2 mt-6 text-sm font-semibold text-ink">Patients&apos; privacy rights</p>
        <div className="grid gap-3 sm:grid-cols-3">
          <Input label="Grievance officer, name" value={o.grievance_officer_name ?? ""} onChange={set("grievance_officer_name")} />
          <Input label="Grievance officer, e-mail" value={o.grievance_officer_email ?? ""} onChange={set("grievance_officer_email")} />
          <Input label="Keep clinical records for (years)" type="number" min="1" max="30" value={String(o.retention_years)} onChange={(e) => setO({ ...o, retention_years: Number(e.target.value) })} />
        </div>
        <p className="mt-2"><Hint>Patients see the grievance officer on their Privacy page and the sign-up page. Set the retention period with your lawyer: it decides when a patient&apos;s records may be erased.</Hint></p>
        <div className="mt-4 flex items-center gap-3"><Button onClick={save} isLoading={busy}>Save settings</Button>{msg && <span className="text-sm text-ok">{msg}</span>}</div>
        <div className="mt-2"><ErrorText>{err}</ErrorText></div>
        <p className="mt-3"><Hint>The accreditation line is printed exactly as you write it. MediTwin does not check it. Only enter an accreditation your lab really holds.</Hint></p>
      </Card>
      <div className="flex flex-col gap-6">
        <Card>
          <div className="mb-2 flex items-center gap-2"><SectionTitle>Signature image</SectionTitle><Badge tone={o.has_signature ? "good" : "neutral"}>{o.has_signature ? "On file" : "None"}</Badge></div>
          <p className="mb-3 text-sm text-ink/80">A PNG of the signatory&apos;s signature, ideally on a transparent background, up to 2000 x 1000 pixels. It is stored encrypted and printed above the signatory&apos;s name.</p>
          <input type="file" accept="image/png" onChange={(e) => sig(e.target.files?.[0] ?? null)} className="block w-full text-sm text-muted file:mr-3 file:cursor-pointer file:rounded-control file:border-0 file:bg-raised file:px-3 file:py-2 file:text-sm file:font-medium file:text-ink" />
          {o.has_signature && <div className="mt-3"><Button size="sm" variant="danger" onClick={async () => { await deleteSignature(); setO({ ...o, has_signature: false }); }}>Remove signature</Button></div>}
        </Card>
        <Card>
          <SectionTitle>Patient registration link</SectionTitle>
          <p className="select-all break-all rounded-control bg-raised px-3 py-2 font-mono text-xs text-ink">{typeof window !== "undefined" ? window.location.origin : ""}{o.registration_link_path}</p>
          <div className="mt-2"><Hint>Patients who sign up through this link join your lab.</Hint></div>
        </Card>
      </div>
    </div>
  );
}
