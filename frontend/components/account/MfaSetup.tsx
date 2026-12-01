"use client";

import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { ErrorText, Hint } from "@/components/ui/Extras";
import { Input } from "@/components/ui/Input";
import { errorMessage, mfaEnable, mfaSetup } from "@/lib/api";

/** Three steps: confirm password, scan the QR code in an authenticator app, then save the one-time recovery codes. */
export function MfaSetup({ onDone }: { onDone: () => void }) {
  const [step, setStep] = useState<"password" | "scan" | "codes">("password");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [setup, setSetup] = useState<{ secret: string; qr_svg: string } | null>(null);
  const [codes, setCodes] = useState<string[]>([]);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function start() {
    setBusy(true); setErr(null);
    try { setSetup(await mfaSetup(password)); setStep("scan"); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  }
  async function enable() {
    setBusy(true); setErr(null);
    try { setCodes((await mfaEnable(code)).recovery_codes); setStep("codes"); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  }
  const download = () => {
    const url = URL.createObjectURL(new Blob([`MediTwin recovery codes\nEach code works once.\n\n${codes.join("\n")}\n`], { type: "text/plain" }));
    const a = document.createElement("a"); a.href = url; a.download = "meditwin-recovery-codes.txt"; a.click(); URL.revokeObjectURL(url);
  };

  if (step === "password") {
    return (
      <div className="flex max-w-sm flex-col gap-4">
        <p className="text-sm text-ink/80">Two-step verification asks for a 6-digit code from an authenticator app (Google Authenticator, Microsoft Authenticator, Authy) every time you sign in. A stolen password alone is then useless.</p>
        <Input label="Confirm your password to begin" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
        <ErrorText>{err}</ErrorText>
        <Button onClick={start} isLoading={busy} disabled={!password}>Continue</Button>
      </div>
    );
  }
  if (step === "scan" && setup) {
    return (
      <div className="flex max-w-sm flex-col gap-4">
        <p className="text-sm text-ink/80">1. Open your authenticator app and scan this code. 2. Type the 6-digit code it shows.</p>
        <div className="w-44 rounded-control border border-line bg-white p-2" dangerouslySetInnerHTML={{ __html: setup.qr_svg }} />
        <Hint>Cannot scan? Enter this key by hand: <span className="select-all font-mono text-ink">{setup.secret}</span></Hint>
        <Input label="6-digit code" inputMode="numeric" autoComplete="one-time-code" maxLength={8} value={code} onChange={(e) => setCode(e.target.value)} />
        <ErrorText>{err}</ErrorText>
        <Button onClick={enable} isLoading={busy} disabled={code.trim().length < 6}>Turn on two-step verification</Button>
      </div>
    );
  }
  return (
    <div className="flex max-w-md flex-col gap-4">
      <p className="text-sm font-semibold text-ink">Two-step verification is on. Save your recovery codes now.</p>
      <p className="text-sm text-ink/80">If you lose your phone, each of these codes lets you sign in once. They are not shown again.</p>
      <div className="grid grid-cols-2 gap-2 rounded-control bg-raised p-4 font-mono text-sm text-ink">{codes.map((c) => <span key={c} className="select-all">{c}</span>)}</div>
      <div className="flex flex-wrap gap-2"><Button variant="ghost" onClick={() => navigator.clipboard?.writeText(codes.join("\n"))}>Copy</Button><Button variant="ghost" onClick={download}>Download</Button></div>
      <label className="flex items-center gap-2 text-sm text-ink/80"><input type="checkbox" checked={saved} onChange={(e) => setSaved(e.target.checked)} /> I have saved these codes somewhere safe</label>
      <Button onClick={onDone} disabled={!saved}>Done</Button>
    </div>
  );
}
