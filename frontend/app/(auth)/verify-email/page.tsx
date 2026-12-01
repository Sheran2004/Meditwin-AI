"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { AuthShell } from "@/components/brand/AuthShell";
import { Button } from "@/components/ui/Button";
import { errorMessage, verifyEmail } from "@/lib/api";

function Verify() {
  const token = useSearchParams().get("token") ?? "";
  const [state, setState] = useState<"working" | "ok" | "bad">("working");
  const [msg, setMsg] = useState("");

  useEffect(() => {
    if (!token) { setState("bad"); setMsg("This link is incomplete."); return; }
    verifyEmail(token).then(() => setState("ok")).catch((e) => { setState("bad"); setMsg(errorMessage(e)); });
  }, [token]);

  return (
    <AuthShell title={state === "ok" ? "E-mail confirmed" : state === "bad" ? "Link not valid" : "Confirming your e-mail"}
      subtitle={state === "ok" ? "Thank you. You can sign in now." : state === "bad" ? msg : "One moment."}
      footer={state === "bad" ? <>Sign in and ask for a new confirmation link: <Link href="/login" className="font-medium text-signal hover:underline">Sign in</Link></> : undefined}>
      {state === "ok" && <Link href="/login"><Button className="w-full">Go to sign in</Button></Link>}
    </AuthShell>
  );
}

export default function VerifyEmailPage() {
  return <Suspense fallback={null}><Verify /></Suspense>;
}
