"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Badge, ErrorText, Hint, SectionTitle } from "@/components/ui/Extras";
import { SkeletonRows } from "@/components/ui/Feedback";
import { Input } from "@/components/ui/Input";
import { errorMessage, platformCreateOrg, platformOrgs, platformSetActive, type PlatformOrg } from "@/lib/api";

export function PlatformTab() {
  const [orgs, setOrgs] = useState<PlatformOrg[] | null>(null);
  const [f, setF] = useState({ name: "", slug: "", admin_email: "", admin_name: "" });
  const [made, setMade] = useState<{ name: string; email: string; pw: string; link: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = () => { platformOrgs().then(setOrgs).catch((e) => setErr(errorMessage(e))); };
  useEffect(load, []);

  async function create() {
    setErr(null);
    try {
      const r = await platformCreateOrg({ ...f, slug: f.slug.toLowerCase() });
      setMade({ name: r.organization.name, email: r.admin_email, pw: r.temporary_password, link: window.location.origin + r.registration_link_path });
      setF({ name: "", slug: "", admin_email: "", admin_name: "" }); load();
    } catch (e) { setErr(errorMessage(e)); }
  }
  return (
    <div className="flex flex-col gap-6">
      <Card>
        <SectionTitle>Add a laboratory</SectionTitle>
        <div className="grid gap-3 sm:grid-cols-2">
          <Input label="Laboratory name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          <Input label="Link name (letters, digits, dashes)" value={f.slug} onChange={(e) => setF({ ...f, slug: e.target.value })} />
          <Input label="First administrator name" value={f.admin_name} onChange={(e) => setF({ ...f, admin_name: e.target.value })} />
          <Input label="First administrator e-mail" type="email" value={f.admin_email} onChange={(e) => setF({ ...f, admin_email: e.target.value })} />
        </div>
        <div className="mt-3 flex items-center gap-3"><Button onClick={create} disabled={!f.name || !f.slug || !f.admin_email || !f.admin_name}>Create laboratory</Button><ErrorText>{err}</ErrorText></div>
        <div className="mt-2"><Hint>Each laboratory has its own staff, patients, ranges and reports. None of it is visible to another laboratory.</Hint></div>
        {made && (
          <div className="mt-4 rounded-control border border-ok/40 bg-ok/5 p-4 text-sm">
            <p className="text-ink"><b>{made.name}</b> is ready. Give the administrator <b>{made.email}</b> this temporary password (shown once):</p>
            <p className="my-2 select-all rounded-control bg-surface px-3 py-2 font-mono text-base text-ink">{made.pw}</p>
            <Hint>Patient registration link: <span className="select-all font-mono text-ink">{made.link}</span></Hint>
          </div>
        )}
      </Card>
      <Card className="overflow-hidden p-0 sm:p-0">
        {orgs === null ? <div className="p-5"><SkeletonRows rows={3} /></div> : (
          <table className="w-full text-left text-sm">
            <thead><tr className="border-b border-line text-[13px] text-muted"><th className="px-5 py-3 font-medium">Laboratory</th><th className="px-5 py-3 font-medium">People</th><th className="px-5 py-3 font-medium">Status</th><th className="px-5 py-3 font-medium" /></tr></thead>
            <tbody>{orgs.map((o) => (
              <tr key={o.id} className="border-b border-line last:border-0">
                <td className="px-5 py-3"><p className="font-medium text-ink">{o.name}</p><p className="font-mono text-xs text-muted">{o.slug}</p></td>
                <td className="px-5 py-3 text-ink/80">{o.users} accounts, {o.patients} patients</td>
                <td className="px-5 py-3"><Badge tone={o.is_active ? "good" : "bad"}>{o.is_active ? "Active" : "Disabled"}</Badge></td>
                <td className="px-5 py-3 text-right"><Button size="sm" variant="subtle" onClick={async () => { try { await platformSetActive(o.id, !o.is_active); load(); } catch (e) { setErr(errorMessage(e)); } }}>{o.is_active ? "Disable" : "Enable"}</Button></td>
              </tr>))}</tbody>
          </table>
        )}
      </Card>
    </div>
  );
}
