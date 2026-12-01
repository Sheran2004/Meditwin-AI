"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Badge, ErrorText, Hint, SectionTitle } from "@/components/ui/Extras";
import { SkeletonRows } from "@/components/ui/Feedback";
import { errorMessage, getPrices, setPrices, type PriceList } from "@/lib/api";

type Kind = "test" | "panel" | "imaging";
const k = (kind: Kind, code: string) => `${kind}:${code}`;

/** The lab's price list. A panel price wins; if a panel has no price, the prices of its tests are added up. Items without any price block billing until confirmed as free. */
export function PricesTab() {
  const [list, setList] = useState<PriceList | null>(null);
  const [orig, setOrig] = useState<Record<string, string>>({});
  const [vals, setVals] = useState<Record<string, string>>({});
  const [open, setOpen] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = () => getPrices().then((l) => {
    const m: Record<string, string> = {};
    l.panels.forEach((p) => { if (p.price) m[k("panel", p.code)] = p.price; p.tests.forEach((t) => { if (t.price) m[k("test", t.code)] = t.price; }); });
    l.imaging.forEach((i) => { if (i.price) m[k("imaging", i.code)] = i.price; });
    setList(l); setOrig(m); setVals(m);
  }).catch((e) => setErr(errorMessage(e)));
  useEffect(() => { load(); }, []);

  const changed = Object.keys({ ...orig, ...vals }).filter((key) => (orig[key] ?? "") !== (vals[key] ?? ""));
  async function save() {
    setBusy(true); setErr(null); setMsg(null);
    try {
      await setPrices(changed.map((key) => { const [kind, ...rest] = key.split(":"); const v = (vals[key] ?? "").trim(); return { kind: kind as Kind, code: rest.join(":"), price: v === "" ? null : v }; }));
      setMsg("Saved. New invoices use these prices; old invoices never change."); await load();
    } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  }
  const input = (key: string, ph = "not set") => (
    <input aria-label={key} type="number" step="0.01" min="0" placeholder={ph} value={vals[key] ?? ""} onChange={(e) => setVals({ ...vals, [key]: e.target.value })}
      className="h-8 w-28 rounded-control border border-line bg-surface px-2 text-right text-sm text-ink" />
  );
  if (!list) return err ? <ErrorText>{err}</ErrorText> : <SkeletonRows rows={5} />;

  return (
    <div className="flex flex-col gap-5">
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div><SectionTitle>Price list (₹)</SectionTitle><p className="max-w-2xl text-sm text-ink/80">Set the price of each panel, or of individual tests (a panel without its own price is the sum of its priced tests). Scans are priced by type and body part.</p></div>
          <div className="flex items-center gap-3">{msg && <span className="text-sm text-ok">{msg}</span>}<Button onClick={save} isLoading={busy} disabled={changed.length === 0}>Save {changed.length > 0 ? `${changed.length} change${changed.length > 1 ? "s" : ""}` : ""}</Button></div>
        </div>
        <div className="mt-2"><ErrorText>{err}</ErrorText></div>
      </Card>
      <Card className="overflow-hidden p-0 sm:p-0">
        <div className="border-b border-line p-5"><SectionTitle>Blood tests</SectionTitle></div>
        {list.panels.map((p) => (
          <div key={p.code} className="border-b border-line last:border-0">
            <div className="flex items-center justify-between gap-3 px-5 py-3">
              <button className="text-left text-sm text-ink hover:underline" onClick={() => setOpen(open === p.code ? null : p.code)}>{p.name} <span className="text-xs text-muted">({p.tests.length} tests, {open === p.code ? "hide" : "show"} individual prices)</span></button>
              <div className="flex items-center gap-2">{!vals[k("panel", p.code)] && !p.tests.some((t) => vals[k("test", t.code)]) && <Badge tone="warn">no price</Badge>}{input(k("panel", p.code), "panel price")}</div>
            </div>
            {open === p.code && <div className="grid gap-x-8 gap-y-1 bg-raised/40 px-5 py-3 sm:grid-cols-2">{p.tests.map((t) => <div key={t.code} className="flex items-center justify-between gap-2 text-sm text-ink/80"><span>{t.name}</span>{input(k("test", t.code))}</div>)}</div>}
          </div>))}
      </Card>
      <Card className="overflow-hidden p-0 sm:p-0">
        <div className="border-b border-line p-5"><SectionTitle>Scans</SectionTitle><Hint>Leave a row empty if you do not offer it.</Hint></div>
        <div className="grid sm:grid-cols-2">{list.imaging.map((i) => <div key={i.code} className="flex items-center justify-between gap-2 border-b border-line px-5 py-2 text-sm text-ink/80"><span>{i.label}</span>{input(k("imaging", i.code))}</div>)}</div>
      </Card>
    </div>
  );
}
