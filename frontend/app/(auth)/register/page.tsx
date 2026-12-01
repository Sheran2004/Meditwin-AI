"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useEffect, useState } from "react";
import { AuthShell } from "@/components/brand/AuthShell";
import { Button } from "@/components/ui/Button";
import { ErrorText, Hint } from "@/components/ui/Extras";
import { Input } from "@/components/ui/Input";
import { privacyNotice, type PrivacyNotice } from "@/lib/api";
import { useAuthStore } from "@/store/auth";

function RegisterForm() {
  const router = useRouter();
  const lab = useSearchParams().get("lab");
  const { register, isLoading, error } = useAuthStore();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [done, setDone] = useState(false);
  const [notice, setNotice] = useState<PrivacyNotice | null>(null);
  useEffect(() => { privacyNotice(lab).then(setNotice).catch(() => undefined); }, [lab]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    try { await register(email, password, fullName, lab); setDone(true); } catch { /* shown below */ }
  }

  if (done) {
    return (
      <AuthShell title="Check your e-mail" subtitle={`We sent a confirmation link to ${email}. Open it to finish creating your account.`}
        footer={<Link href="/login" className="font-medium text-signal hover:underline">Go to sign in</Link>}>
        <Button onClick={() => router.push("/login")} className="w-full">Continue to sign in</Button>
      </AuthShell>
    );
  }
  return (
    <AuthShell title="Create your patient account" subtitle="See your results, scan instructions and health tools in one place."
      footer={<>Already registered? <Link href="/login" className="font-medium text-signal hover:underline">Sign in</Link></>}>
      <form onSubmit={handleSubmit} className="flex flex-col gap-4">
        {lab && <Hint>Registering with lab: <b className="text-ink">{lab}</b></Hint>}
        <Input label="Full name" value={fullName} onChange={(e) => setFullName(e.target.value)} required autoFocus />
        <Input label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="username" />
        <Input label="Password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} minLength={10} required autoComplete="new-password" />
        <Hint>At least 10 characters with an uppercase letter, a lowercase letter and a digit.</Hint>
        {notice && <p className="rounded-control bg-raised p-3 text-xs leading-relaxed text-ink/80">{notice.laboratory} keeps your health information private, uses it only to provide your care, and keeps medical records for {notice.retention_years} years as the law requires. You can see, download or ask to erase your data at any time. Questions or complaints: {[notice.grievance_officer.name, notice.grievance_officer.email].filter(Boolean).join(", ") || "the laboratory's front desk"}.</p>}
        <ErrorText>{error}</ErrorText>
        <Button type="submit" isLoading={isLoading} className="mt-2 w-full">Create account</Button>
      </form>
    </AuthShell>
  );
}

export default function RegisterPage() {
  return <Suspense fallback={null}><RegisterForm /></Suspense>;
}
