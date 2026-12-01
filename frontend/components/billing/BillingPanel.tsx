"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { PatientPicker } from "@/components/common/PatientPicker";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Badge, ErrorText, Hint, SectionTitle, Select, Textarea, fmtDate } from "@/components/ui/Extras";
import { EmptyState, SkeletonRows } from "@/components/ui/Feedback";
import { Icon } from "@/components/ui/Icons";
import { Input } from "@/components/ui/Input";
import {
  billingSummary, createInvoice, errorMessage, getInvoice, listInvoices, openInvoicePdf, openReceiptPdf, payInvoice, refundInvoice, unbilledFor, voidInvoice,
  type BillingSummary, type Invoice, type Patient, type Unbilled,
} from "@/lib/api";

export const inr = (v: string | number) => "₹" + Number(v).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const tone = (s: Invoice["status"]) => (s === "paid" ? "good" : s === "partial" ? "warn" : s === "void" ? "neutral" : "bad");
const newKey = () => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));

function Tile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return <div className="rounded-panel border border-line bg-surface p-5"><p className="text-sm text-muted">{label}</p><p className="mt-2 text-2xl font-semibold tracking-tight text-ink">{value}</p>{sub && <p className="mt-1 text-xs text-muted">{sub}</p>}</div>;
}

/** Reception and administrators: create an invoice from a patient's unbilled work, take payments, print invoices and receipts. Administrators can also refund and void. */
export function BillingPanel({ admin = false }: { admin?: boolean }) {
  const [sum, setSum] = useState<BillingSummary | null>(null);
  const [invoices, setInvoices] = useState<Invoice[] | null>(null);
  const [state, setState] = useState("");
  const [open, setOpen] = useState<Invoice | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(() => {
    billingSummary(30).then(setSum).catch(() => undefined);
    listInvoices(state || undefined).then(setInvoices).catch((e) => setErr(errorMessage(e)));
  }, [state]);
  useEffect(load, [load]);
  async function show(id: string) { try { setOpen(await getInvoice(id)); } catch (e) { setErr(errorMessage(e)); } }

  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-3">
        <Tile label="Billed, last 30 days" value={sum ? inr(sum.invoiced) : "…"} sub={sum ? `${sum.invoices} invoices` : undefined} />
        <Tile label="Collected, last 30 days" value={sum ? inr(sum.collected) : "…"} sub={sum ? Object.entries(sum.by_method).map(([m, v]) => `${m} ${inr(v)}`).join("  ") : undefined} />
        <Tile label="Still to collect (all time)" value={sum ? inr(sum.outstanding) : "…"} />
      </div>
      <ErrorText>{err}</ErrorText>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,420px)_1fr]">
        <NewInvoice onCreated={(inv) => { load(); setOpen(inv); }} />
        <div className="flex flex-col gap-6">
          {open ? <InvoiceDetail key={open.id} inv={open} admin={admin} onChange={(i) => { setOpen(i); load(); }} onClose={() => setOpen(null)} /> : (
            <Card className="overflow-hidden p-0 sm:p-0">
              <div className="flex items-end justify-between gap-3 border-b border-line p-5">
                <SectionTitle>Invoices</SectionTitle>
                <div className="w-40"><Select label="Show" value={state} onChange={(e) => setState(e.target.value)}><option value="">All</option><option value="unpaid">Unpaid</option><option value="partial">Part-paid</option><option value="paid">Paid</option><option value="void">Void</option></Select></div>
              </div>
              {invoices === null ? <div className="p-5"><SkeletonRows rows={4} /></div> : invoices.length === 0 ? (
                <EmptyState icon="file" title="No invoices yet">Pick a patient on the left and bill their orders.</EmptyState>
              ) : (
                <div className="flex flex-col">{invoices.map((i) => (
                  <button key={i.id} onClick={() => show(i.id)} className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-3 text-left last:border-0 hover:bg-raised/60">
                    <span><span className="font-mono text-sm text-ink">{i.invoice_no}</span> <span className="text-sm text-ink/80">{i.patient_name}</span><br /><span className="text-xs text-muted">{fmtDate(i.issued_at)}</span></span>
                    <span className="flex items-center gap-3"><span className="text-sm text-ink">{inr(i.total)}</span>{i.status !== "paid" && i.status !== "void" && <span className="text-xs text-bad">due {inr(i.balance)}</span>}<Badge tone={tone(i.status)}>{i.status}</Badge></span>
                  </button>))}</div>
              )}
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}

function NewInvoice({ onCreated }: { onCreated: (i: Invoice) => void }) {
  const [patient, setPatient] = useState<Patient | null>(null);
  const [ub, setUb] = useState<Unbilled | null>(null);
  const [labs, setLabs] = useState<string[]>([]);
  const [studies, setStudies] = useState<string[]>([]);
  const [extraD, setExtraD] = useState("");
  const [extraA, setExtraA] = useState("");
  const [discount, setDiscount] = useState("");
  const [why, setWhy] = useState("");
  const [free, setFree] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function pick(p: Patient) {
    setPatient(p); setErr(null); setLabs([]); setStudies([]); setUb(null);
    try { const u = await unbilledFor(p.id); setUb(u); setLabs(u.lab_orders.map((o) => o.id)); setStudies(u.studies.map((s) => s.id)); } catch (e) { setErr(errorMessage(e)); }
  }
  const missing = !!ub && (ub.lab_orders.filter((o) => labs.includes(o.id)).some((o) => o.lines.some((l) => l.price_missing)) || ub.studies.filter((s) => studies.includes(s.id)).some((s) => s.line.price_missing));
  async function create() {
    if (!patient) return;
    setBusy(true); setErr(null);
    try {
      const inv = await createInvoice({ patient_id: patient.id, lab_order_ids: labs, study_ids: studies, discount: discount || "0", discount_reason: why || undefined, confirm_unpriced: free,
        extra_lines: extraD.trim() && extraA ? [{ description: extraD.trim(), amount: extraA }] : [] });
      setUb(null); setPatient(null); setExtraD(""); setExtraA(""); setDiscount(""); setWhy(""); setFree(false); onCreated(inv);
    } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  }
  const box = "flex items-start gap-2 rounded-control border border-line p-3 text-sm";
  return (
    <Card>
      <SectionTitle>New invoice</SectionTitle>
      <PatientPicker onSelect={pick} />
      {patient && (
        <div className="mt-4 flex flex-col gap-3">
          <p className="text-sm font-medium text-ink">{patient.full_name}</p>
          {!ub ? <SkeletonRows rows={2} /> : ub.lab_orders.length + ub.studies.length === 0 ? <Hint>Nothing waiting to be billed. You can still add a line below.</Hint> : (
            <>
              {ub.lab_orders.map((o) => (
                <label key={o.id} className={box}><input type="checkbox" className="mt-1" checked={labs.includes(o.id)} onChange={(e) => setLabs(e.target.checked ? [...labs, o.id] : labs.filter((x) => x !== o.id))} />
                  <span className="flex-1">{o.lines.map((l) => l.description).join(", ")}{o.lines.some((l) => l.price_missing) && <Badge tone="warn">no price set</Badge>}</span><b>{inr(o.total)}</b></label>))}
              {ub.studies.map((s) => (
                <label key={s.id} className={box}><input type="checkbox" className="mt-1" checked={studies.includes(s.id)} onChange={(e) => setStudies(e.target.checked ? [...studies, s.id] : studies.filter((x) => x !== s.id))} />
                  <span className="flex-1">{s.line.description}{s.line.price_missing && <Badge tone="warn">no price set</Badge>}</span><b>{inr(s.line.amount)}</b></label>))}
            </>
          )}
          <div className="grid grid-cols-[1fr_110px] gap-2"><Input label="Extra line (optional)" value={extraD} onChange={(e) => setExtraD(e.target.value)} placeholder="Home collection" /><Input label="Amount" type="number" step="0.01" min="0" value={extraA} onChange={(e) => setExtraA(e.target.value)} /></div>
          <div className="grid grid-cols-[110px_1fr] gap-2"><Input label="Discount" type="number" step="0.01" min="0" value={discount} onChange={(e) => setDiscount(e.target.value)} />{Number(discount) > 0 && <Input label="Reason for the discount" value={why} onChange={(e) => setWhy(e.target.value)} />}</div>
          {missing && <label className="flex items-start gap-2 text-sm text-warn"><input type="checkbox" className="mt-1" checked={free} onChange={(e) => setFree(e.target.checked)} /> A price is not set for some items. Tick to bill them as free, or ask the administrator to set the price list.</label>}
          <Button onClick={create} isLoading={busy} disabled={(labs.length + studies.length === 0 && !(extraD.trim() && extraA)) || (missing && !free)}>Create invoice</Button>
        </div>
      )}
      <div className="mt-2"><ErrorText>{err}</ErrorText></div>
    </Card>
  );
}

function InvoiceDetail({ inv, admin, onChange, onClose }: { inv: Invoice; admin: boolean; onChange: (i: Invoice) => void; onClose: () => void }) {
  const [amount, setAmount] = useState(inv.balance);
  const [method, setMethod] = useState("cash");
  const [ref, setRef] = useState("");
  const key = useRef(newKey());
  const [rAmt, setRAmt] = useState("");
  const [rWhy, setRWhy] = useState("");
  const [vWhy, setVWhy] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<Invoice>, after?: () => void) => { setBusy(true); setErr(null); try { const i = await fn(); after?.(); onChange(i); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); } };
  const can = inv.status !== "void";

  return (
    <Card>
      <div className="mb-3 flex items-start justify-between gap-3">
        <div><p className="font-mono text-sm text-ink">{inv.invoice_no} <Badge tone={tone(inv.status)}>{inv.status}</Badge></p><p className="text-sm text-ink/80">{inv.patient_name} · {fmtDate(inv.issued_at)}</p></div>
        <div className="flex gap-2"><Button size="sm" variant="ghost" onClick={() => openInvoicePdf(inv.id)}><Icon name="printer" size={15} /> Print</Button><Button size="sm" variant="subtle" onClick={onClose}>Back</Button></div>
      </div>
      <div className="divide-y divide-line rounded-control border border-line text-sm">
        {inv.lines.map((l, i) => <div key={i} className="flex justify-between gap-3 px-3 py-2"><span>{l.description}</span><span>{inr(l.amount)}</span></div>)}
        <div className="flex justify-between px-3 py-2 text-muted"><span>Subtotal</span><span>{inr(inv.subtotal)}</span></div>
        {Number(inv.discount) > 0 && <div className="flex justify-between px-3 py-2 text-muted"><span>Discount ({inv.discount_reason})</span><span>-{inr(inv.discount)}</span></div>}
        {Number(inv.tax_amount) > 0 && <div className="flex justify-between px-3 py-2 text-muted"><span>{inv.tax_label || "Tax"} @ {Number(inv.tax_pct)}%</span><span>{inr(inv.tax_amount)}</span></div>}
        <div className="flex justify-between px-3 py-2 font-semibold text-ink"><span>Total</span><span>{inr(inv.total)}</span></div>
        <div className="flex justify-between px-3 py-2"><span>Paid</span><span>{inr(inv.paid)}</span></div>
        {can && <div className="flex justify-between px-3 py-2 font-semibold"><span>Balance</span><span className={Number(inv.balance) > 0 ? "text-bad" : "text-ok"}>{inr(inv.balance)}</span></div>}
      </div>
      {inv.status === "void" && <p className="mt-2 text-sm text-muted">Void: {inv.void_reason}</p>}

      {(inv.payments?.length ?? 0) > 0 && (
        <div className="mt-4"><p className="mb-1 text-[13px] font-medium text-muted">Payments</p>
          {inv.payments!.map((p) => <div key={p.id} className="flex items-center justify-between gap-2 border-t border-line py-2 text-sm first:border-0">
            <span>{fmtDate(p.at)} · {p.kind === "refund" ? "Refund" : "Payment"} · {p.method.toUpperCase()} {p.reference ?? ""}</span>
            <span className="flex items-center gap-2"><b className={p.kind === "refund" ? "text-bad" : ""}>{p.kind === "refund" ? "-" : ""}{inr(p.amount)}</b><Button size="sm" variant="subtle" onClick={() => openReceiptPdf(p.id)}>Receipt</Button></span></div>)}
        </div>
      )}

      {can && Number(inv.balance) > 0 && (
        <form className="mt-4 grid gap-2 border-t border-line pt-4 sm:grid-cols-[120px_130px_1fr_auto] sm:items-end" onSubmit={(e) => { e.preventDefault(); run(() => payInvoice(inv.id, { amount, method, reference: ref || undefined, idempotency_key: key.current }), () => { key.current = newKey(); setRef(""); }); }}>
          <Input label="Amount" type="number" step="0.01" min="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} />
          <Select label="Method" value={method} onChange={(e) => setMethod(e.target.value)}><option value="cash">Cash</option><option value="upi">UPI</option><option value="card">Card</option><option value="bank">Bank</option><option value="other">Other</option></Select>
          <Input label="Reference (optional)" value={ref} onChange={(e) => setRef(e.target.value)} />
          <Button type="submit" isLoading={busy}>Record payment</Button>
        </form>
      )}
      {admin && can && Number(inv.paid) > 0 && (
        <form className="mt-4 grid gap-2 border-t border-line pt-4 sm:grid-cols-[120px_1fr_auto] sm:items-end" onSubmit={(e) => { e.preventDefault(); run(() => refundInvoice(inv.id, { amount: rAmt, method: "cash", reason: rWhy }), () => { setRAmt(""); setRWhy(""); }); }}>
          <Input label="Refund amount" type="number" step="0.01" min="0.01" value={rAmt} onChange={(e) => setRAmt(e.target.value)} />
          <Input label="Reason" value={rWhy} onChange={(e) => setRWhy(e.target.value)} />
          <Button type="submit" variant="danger" isLoading={busy} disabled={!rAmt || rWhy.trim().length < 5}>Refund</Button>
        </form>
      )}
      {admin && can && Number(inv.paid) === 0 && (
        <div className="mt-4 border-t border-line pt-4"><Textarea label="Void this invoice (the orders can be billed again)" rows={2} value={vWhy} onChange={(e) => setVWhy(e.target.value)} />
          <Button className="mt-2" variant="danger" isLoading={busy} disabled={vWhy.trim().length < 5} onClick={() => run(() => voidInvoice(inv.id, vWhy))}>Void invoice</Button></div>
      )}
      <div className="mt-2"><ErrorText>{err}</ErrorText></div>
    </Card>
  );
}
