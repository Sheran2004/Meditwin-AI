"use client";

import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { ErrorText, Hint } from "@/components/ui/Extras";
import { Input } from "@/components/ui/Input";
import { errorMessage, setNotificationPrefs, type User } from "@/lib/api";

export function NotificationPrefs({ user, onSaved }: { user: User; onSaved: () => void }) {
  const [phone, setPhone] = useState(user.phone ?? "");
  const [email, setEmail] = useState(user.notify_email);
  const [sms, setSms] = useState(user.notify_sms);
  const [wa, setWa] = useState(user.notify_whatsapp);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  async function save() {
    setBusy(true); setErr(null); setMsg(null);
    try { await setNotificationPrefs({ phone: phone.trim() || null, notify_email: email, notify_sms: sms, notify_whatsapp: wa }); setMsg("Saved."); onSaved(); }
    catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  }
  const box = "flex items-center gap-2 text-sm text-ink/80";
  return (
    <div className="flex max-w-md flex-col gap-4">
      <p className="text-sm text-ink/80">Choose how you want to be told that a report or scan is ready. Messages only say that something is ready and where to sign in. They never contain results.</p>
      <Input label="Mobile number with country code" placeholder="+919876543210" value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" />
      <label className={box}><input type="checkbox" checked={email} onChange={(e) => setEmail(e.target.checked)} /> E-mail to {user.email}</label>
      <label className={box}><input type="checkbox" checked={sms} onChange={(e) => setSms(e.target.checked)} /> SMS</label>
      <label className={box}><input type="checkbox" checked={wa} onChange={(e) => setWa(e.target.checked)} /> WhatsApp</label>
      <Hint>You can change or switch these off at any time.</Hint>
      <div className="flex items-center gap-3"><Button onClick={save} isLoading={busy}>Save</Button>{msg && <span className="text-sm text-ok">{msg}</span>}</div>
      <ErrorText>{err}</ErrorText>
    </div>
  );
}
