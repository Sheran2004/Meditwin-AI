"use client";

import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Badge, ErrorText, Hint, SectionTitle, Select, fmtDate } from "@/components/ui/Extras";
import { EmptyState, SkeletonRows } from "@/components/ui/Feedback";
import { Input } from "@/components/ui/Input";
import { analyserInbox, attachAnalyserMessage, dismissAnalyserMessage, errorMessage, listLabOrders, type InboxMessage, type LabOrder } from "@/lib/api";

const tone = (s: string) => (s === "applied" ? "good" : s === "held" ? "warn" : s === "dismissed" ? "neutral" : "bad");

/** Messages from analysers that need a person: samples not scanned yet, sample numbers that match no order, codes the lab has not mapped. */
export function AnalyserInbox() {
  const [rows, setRows] = useState<InboxMessage[] | null>(null);
  const [orders, setOrders] = useState<LabOrder[]>([]);
  const [show, setShow] = useState("open");
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(() => {
    analyserInbox().then(setRows).catch((e) => setErr(errorMessage(e)));
    listLabOrders().then((o) => setOrders(o.filter((x) => x.status !== "released" && x.sample_verified))).catch(() => undefined);
  }, []);
  useEffect(load, [load]);
  const list = (rows ?? []).filter((m) => (show === "open" ? ["held", "unmatched", "error"].includes(m.status) : show === "all" ? true : m.status === show));

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div><SectionTitle>Analyser inbox</SectionTitle>
            <p className="max-w-2xl text-sm text-ink/80">Results arrive from the analyser on their own when the sample was scanned here first. Anything else waits below for you to decide. Results you attach are filed <b>unverified</b>: check them before release.</p></div>
          <div className="w-44"><Select label="Show" value={show} onChange={(e) => setShow(e.target.value)}><option value="open">Needs attention</option><option value="applied">Applied</option><option value="dismissed">Dismissed</option><option value="all">All</option></Select></div>
        </div>
      </Card>
      <ErrorText>{err}</ErrorText>
      {rows === null ? <SkeletonRows rows={3} /> : list.length === 0 ? (
        <Card><EmptyState icon="inbox" title="Nothing waiting">No analyser messages need attention. If you expect results, check that the bridge is running and the sample was scanned.</EmptyState></Card>
      ) : list.map((m) => <Message key={m.id} m={m} orders={orders} onDone={load} />)}
    </div>
  );
}

function Message({ m, orders, onDone }: { m: InboxMessage; orders: LabOrder[]; onDone: () => void }) {
  const [orderId, setOrderId] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [why, setWhy] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const open = ["held", "unmatched", "error"].includes(m.status);
  const target = orders.find((o) => o.id === orderId);
  const mismatch = !!target && !!m.accession_no && target.accession_no?.toUpperCase() !== m.accession_no.toUpperCase();
  async function run(fn: () => Promise<unknown>) { setBusy(true); setErr(null); try { await fn(); onDone(); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); } }

  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-ink"><span className="font-mono">{m.accession_no ?? "no sample number"}</span> <span className="text-muted">from {m.instrument}, {fmtDate(m.received_at)}</span></p>
        <Badge tone={tone(m.status)}>{m.status}</Badge>
      </div>
      {m.error && <p className="mt-2 text-sm text-warn">{m.error}</p>}
      {m.applied.length > 0 && <p className="mt-2 text-sm text-ink/80">Filed: {m.applied.join(", ")}</p>}
      {m.unmapped.length > 0 && <p className="mt-2 text-sm text-warn">Not recognised (add them to the analyser&apos;s code map): {m.unmapped.map((u) => `${u.code} ${u.value} ${u.unit ?? ""}`).join("; ")}</p>}
      {open && (
        <div className="mt-4 grid gap-3 border-t border-line pt-4 md:grid-cols-[1fr_auto]">
          <div className="flex flex-col gap-2">
            <Select label="File these results on order" value={orderId} onChange={(e) => { setOrderId(e.target.value); setConfirm(false); }}>
              <option value="">Choose an order whose tube has been scanned…</option>
              {orders.map((o) => <option key={o.id} value={o.id}>{o.accession_no}, {o.patient_name}, {o.panels.join("+")}</option>)}
            </Select>
            {mismatch && <label className="flex items-start gap-2 text-sm text-crit"><input type="checkbox" className="mt-1" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} /> This message is for sample {m.accession_no}, not {target?.accession_no}. I am sure it is the same sample. (Recorded in the audit log.)</label>}
            <Button onClick={() => run(() => attachAnalyserMessage(m.id, orderId, confirm))} isLoading={busy} disabled={!orderId || (mismatch && !confirm)}>Attach to this order</Button>
          </div>
          <div className="flex flex-col gap-2"><Input label="Or dismiss, with a reason" value={why} onChange={(e) => setWhy(e.target.value)} /><Button variant="ghost" onClick={() => run(() => dismissAnalyserMessage(m.id, why))} disabled={why.trim().length < 3 || busy}>Dismiss</Button></div>
        </div>
      )}
      <div className="mt-2"><ErrorText>{err}</ErrorText>{!open && m.status === "dismissed" && <Hint>Dismissed.</Hint>}</div>
    </Card>
  );
}
