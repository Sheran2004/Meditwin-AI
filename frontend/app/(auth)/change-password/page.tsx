"use client";

import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { AuthShell } from "@/components/brand/AuthShell";
import { Button } from "@/components/ui/Button";
import { ErrorText, Hint } from "@/components/ui/Extras";
import { Input } from "@/components/ui/Input";
import { useAuthStore } from "@/store/auth";

export default function ChangePasswordPage() {
  const router = useRouter();
  const { user, hydrate, changePassword, isLoading, error } = useAuthStore();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [mismatch, setMismatch] = useState(false);

  useEffect(() => { hydrate().then(() => { if (!useAuthStore.getState().user) router.replace("/login"); }); }, [hydrate, router]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setMismatch(next !== again);
    if (next !== again) return;
    try {
      await changePassword(current, next);
      router.replace("/login");
    } catch {
      // shown below
    }
  }

  return (
    <AuthShell title="Choose your own password"
      subtitle={user?.must_change_password ? "You signed in with a temporary password. Set a new one to continue." : "Set a new password. You will be signed out on every device."}>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <Input label="Current or temporary password" type="password" value={current} onChange={(e) => setCurrent(e.target.value)} required autoComplete="current-password" />
        <Input label="New password" type="password" value={next} onChange={(e) => setNext(e.target.value)} minLength={10} required autoComplete="new-password" />
        <Input label="Repeat new password" type="password" value={again} onChange={(e) => setAgain(e.target.value)} required autoComplete="new-password" />
        <Hint>At least 10 characters with an uppercase letter, a lowercase letter and a digit.</Hint>
        {mismatch && <p role="alert" className="text-sm text-crit">The two new passwords do not match.</p>}
        <ErrorText>{error}</ErrorText>
        <Button type="submit" isLoading={isLoading} className="mt-2 w-full">Save new password</Button>
      </form>
    </AuthShell>
  );
}
