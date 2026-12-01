"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import { AuthShell } from "@/components/brand/AuthShell";
import { ROLE_HOME } from "@/components/dashboard/DashboardShell";
import { Button } from "@/components/ui/Button";
import { ErrorText, Hint } from "@/components/ui/Extras";
import { Input } from "@/components/ui/Input";
import { resendVerification } from "@/lib/api";
import { useAuthStore, type LoginResult } from "@/store/auth";
import type { User } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const { login, completeMfa, logout, isLoading, error } = useAuthStore();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [retired, setRetired] = useState(false);
  const [resent, setResent] = useState(false);

  async function go(user: User) {
    if (user.role === "doctor") { setRetired(true); await logout(); return; }
    router.push(user.must_change_password ? "/change-password" : user.mfa_setup_required ? "/mfa-setup" : ROLE_HOME[user.role]);
  }

  async function submitPassword(e: FormEvent) {
    e.preventDefault();
    setRetired(false); setResent(false);
    try {
      const r: LoginResult = await login(email, password);
      if (r.kind === "mfa") setMfaToken(r.mfaToken); else await go(r.user);
    } catch { /* shown below */ }
  }

  async function submitCode(e: FormEvent) {
    e.preventDefault();
    try { await go(await completeMfa(mfaToken as string, code)); } catch { /* shown below */ }
  }

  if (mfaToken) {
    return (
      <AuthShell title="Enter your code" subtitle="Open your authenticator app and type the 6-digit code for MediTwin. Lost your phone? Use one of your recovery codes."
        footer={<button className="font-medium text-signal hover:underline" onClick={() => { setMfaToken(null); setCode(""); }}>Back to sign in</button>}>
        <form onSubmit={submitCode} className="flex flex-col gap-4">
          <Input label="Code" inputMode="text" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} autoFocus required />
          <ErrorText>{error}</ErrorText>
          <Button type="submit" isLoading={isLoading} className="mt-2 w-full">Verify and sign in</Button>
        </form>
      </AuthShell>
    );
  }

  return (
    <AuthShell title="Sign in" subtitle="Use the account your lab gave you, or your patient account."
      footer={<>New patient? Use the registration link from your lab, or <Link href="/register" className="font-medium text-signal hover:underline">create an account</Link>. Staff accounts are created by your administrator.</>}>
      <form onSubmit={submitPassword} className="flex flex-col gap-4">
        <Input label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus autoComplete="username" />
        <Input label="Password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" />
        <div className="-mt-2 text-right text-sm"><Link href="/forgot-password" className="font-medium text-signal hover:underline">Forgot password?</Link></div>
        <ErrorText>{error}</ErrorText>
        {error?.toLowerCase().includes("confirm your e-mail") && (
          resent ? <Hint>A new link is on its way. Check your inbox.</Hint>
            : <button type="button" className="text-left text-sm font-medium text-signal hover:underline" onClick={async () => { await resendVerification(email); setResent(true); }}>Send me a new confirmation link</button>
        )}
        {retired && <p role="alert" className="text-sm text-warn">Doctor accounts are no longer used. Ask your administrator for a staff account.</p>}
        <Button type="submit" isLoading={isLoading} className="mt-2 w-full">Sign in</Button>
      </form>
    </AuthShell>
  );
}
