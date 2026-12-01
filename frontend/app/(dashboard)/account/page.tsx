"use client";

import Link from "next/link";
import { useState } from "react";
import { MfaSetup } from "@/components/account/MfaSetup";
import { NotificationPrefs } from "@/components/account/NotificationPrefs";
import { DashboardShell, ROLE_HOME } from "@/components/dashboard/DashboardShell";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Badge, ErrorText, Hint, SectionTitle } from "@/components/ui/Extras";
import { Input } from "@/components/ui/Input";
import { errorMessage, mfaDisable, resendVerification } from "@/lib/api";
import { useAuthStore } from "@/store/auth";

export default function AccountPage() {
  const { user, refreshUser } = useAuthStore();
  const [showSetup, setShowSetup] = useState(false);
  const [pw, setPw] = useState("");
  const [code, setCode] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [sent, setSent] = useState(false);

  async function turnOff() {
    setErr(null);
    try { await mfaDisable(pw, code); setPw(""); setCode(""); await refreshUser(); } catch (e) { setErr(errorMessage(e)); }
  }

  return (
    <DashboardShell allowedRoles={["admin", "nurse", "reception", "lab_tech", "radiology_tech", "patient"]} title="Account and security" subtitle="Your sign-in, two-step verification and how we contact you."
      nav={[{ id: "home", label: "Back to your workspace", icon: "grid", href: user ? ROLE_HOME[user.role] : "/" }]}>
      {user && (
        <div className="flex flex-col gap-6">
          <Card>
            <SectionTitle>Your account</SectionTitle>
            <dl className="grid max-w-lg grid-cols-[130px_1fr] gap-y-2 text-sm">
              <dt className="text-muted">Name</dt><dd className="font-medium text-ink">{user.full_name}</dd>
              <dt className="text-muted">E-mail</dt>
              <dd className="font-medium text-ink">{user.email} {user.email_verified ? <Badge tone="good">Confirmed</Badge> : <Badge tone="warn">Not confirmed</Badge>}</dd>
              <dt className="text-muted">Lab</dt><dd className="font-medium text-ink">{user.organization_name ?? "—"}</dd>
            </dl>
            {!user.email_verified && (
              <div className="mt-3">{sent ? <Hint>A new link is on its way.</Hint> : <Button size="sm" variant="ghost" onClick={async () => { await resendVerification(user.email); setSent(true); }}>Send a confirmation link</Button>}</div>
            )}
            <div className="mt-4"><Link href="/change-password"><Button variant="ghost">Change password</Button></Link></div>
          </Card>

          <Card>
            <div className="mb-3 flex items-center gap-2"><SectionTitle>Two-step verification</SectionTitle><Badge tone={user.mfa_enabled ? "good" : "neutral"}>{user.mfa_enabled ? "On" : "Off"}</Badge></div>
            {user.mfa_enabled ? (
              <div className="flex max-w-sm flex-col gap-3">
                <p className="text-sm text-ink/80">Signing in needs a code from your authenticator app. To turn it off, confirm with your password and a current code.</p>
                <Input label="Password" type="password" value={pw} onChange={(e) => setPw(e.target.value)} />
                <Input label="Current 6-digit code" inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} />
                <ErrorText>{err}</ErrorText>
                <div><Button variant="danger" onClick={turnOff} disabled={!pw || code.length < 6}>Turn off</Button></div>
              </div>
            ) : showSetup ? <MfaSetup onDone={async () => { setShowSetup(false); await refreshUser(); }} /> : (
              <div className="flex max-w-lg flex-col gap-3">
                <p className="text-sm text-ink/80">Add a second step to your sign-in. Recommended for everyone, and required for staff in labs that turn it on.</p>
                <div><Button onClick={() => setShowSetup(true)}>Set up</Button></div>
              </div>
            )}
          </Card>

          <Card><SectionTitle>How we contact you</SectionTitle><NotificationPrefs user={user} onSaved={refreshUser} /></Card>
        </div>
      )}
    </DashboardShell>
  );
}
