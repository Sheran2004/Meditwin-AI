"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { AuthShell } from "@/components/brand/AuthShell";
import { Button } from "@/components/ui/Button";
import { ErrorText } from "@/components/ui/Extras";
import { Input } from "@/components/ui/Input";
import { errorMessage, forgotPassword } from "@/lib/api";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setErr(null);
    try { await forgotPassword(email); setSent(true); } catch (x) { setErr(errorMessage(x)); } finally { setBusy(false); }
  }

  return (
    <AuthShell title={sent ? "Check your e-mail" : "Reset your password"}
      subtitle={sent ? "If an account exists for that address, a reset link is on its way. It works once and expires in 30 minutes." : "Enter the e-mail address of your account and we will send you a link."}
      footer={<Link href="/login" className="font-medium text-signal hover:underline">Back to sign in</Link>}>
      {!sent && (
        <form onSubmit={submit} className="flex flex-col gap-4">
          <Input label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus />
          <ErrorText>{err}</ErrorText>
          <Button type="submit" isLoading={busy} className="mt-2 w-full">Send reset link</Button>
        </form>
      )}
    </AuthShell>
  );
}
