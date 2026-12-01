"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useState } from "react";
import { AuthShell } from "@/components/brand/AuthShell";
import { Button } from "@/components/ui/Button";
import { ErrorText, Hint } from "@/components/ui/Extras";
import { Input } from "@/components/ui/Input";
import { errorMessage, resetPassword } from "@/lib/api";

function ResetForm() {
  const router = useRouter();
  const token = useSearchParams().get("token") ?? "";
  const [pw, setPw] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (pw !== again) { setErr("The two passwords do not match."); return; }
    setBusy(true); setErr(null);
    try { await resetPassword(token, pw); setDone(true); } catch (x) { setErr(errorMessage(x)); } finally { setBusy(false); }
  }

  if (!token) return <AuthShell title="Link not valid" subtitle="This reset link is incomplete." footer={<Link href="/forgot-password" className="font-medium text-signal hover:underline">Request a new link</Link>}><span /></AuthShell>;
  if (done) {
    return <AuthShell title="Password changed" subtitle="You were signed out everywhere. Sign in with your new password."><Button className="w-full" onClick={() => router.push("/login")}>Go to sign in</Button></AuthShell>;
  }
  return (
    <AuthShell title="Choose a new password" subtitle="Pick a password you have not used elsewhere."
      footer={<Link href="/forgot-password" className="font-medium text-signal hover:underline">Link expired? Request a new one</Link>}>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <Input label="New password" type="password" value={pw} onChange={(e) => setPw(e.target.value)} minLength={10} required autoComplete="new-password" autoFocus />
        <Input label="Repeat new password" type="password" value={again} onChange={(e) => setAgain(e.target.value)} required autoComplete="new-password" />
        <Hint>At least 10 characters with an uppercase letter, a lowercase letter and a digit.</Hint>
        <ErrorText>{err}</ErrorText>
        <Button type="submit" isLoading={busy} className="mt-2 w-full">Save new password</Button>
      </form>
    </AuthShell>
  );
}

export default function ResetPasswordPage() {
  return <Suspense fallback={null}><ResetForm /></Suspense>;
}
