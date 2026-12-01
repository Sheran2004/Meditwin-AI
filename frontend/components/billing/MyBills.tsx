"use client";

import { useEffect, useState } from "react";
import { inr } from "@/components/billing/BillingPanel";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Badge, ErrorText, fmtDate } from "@/components/ui/Extras";
import { EmptyState, SkeletonRows } from "@/components/ui/Feedback";
import { errorMessage, openInvoicePdf, openReceiptPdf, patientInvoices, type Invoice } from "@/lib/api";

export function MyBills({ patientId }: { patientId: string }) {
  const [rows, setRows] = useState<Invoice[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { patientInvoices(patientId).then(setRows).catch((e) => setErr(errorMessage(e))); }, [patientId]);
  if (err) return <ErrorText>{err}</ErrorText>;
  if (!rows) return <SkeletonRows rows={3} />;
  if (rows.length === 0) return <Card><EmptyState icon="file" title="No bills yet">Bills for your tests and scans appear here after the laboratory issues them.</EmptyState></Card>;
  return (
    <div className="flex max-w-3xl flex-col gap-4">
      {rows.map((i) => (
        <Card key={i.id}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm text-ink"><span className="font-mono">{i.invoice_no}</span> <span className="text-muted">{fmtDate(i.issued_at)}</span></p>
            <span className="flex items-center gap-2"><Badge tone={i.status === "paid" ? "good" : i.status === "partial" ? "warn" : i.status === "void" ? "neutral" : "bad"}>{i.status === "partial" ? "part-paid" : i.status}</Badge><b className="text-ink">{inr(i.total)}</b></span>
          </div>
          <div className="mt-2 text-sm text-ink/80">{i.lines.map((l, n) => <p key={n} className="flex justify-between gap-3"><span>{l.description}</span><span>{inr(l.amount)}</span></p>)}</div>
          {i.status !== "void" && Number(i.balance) > 0 && <p className="mt-2 text-sm text-bad">Balance to pay at the laboratory: {inr(i.balance)}</p>}
          <div className="mt-3 flex flex-wrap gap-2"><Button size="sm" variant="ghost" onClick={() => openInvoicePdf(i.id)}>Open invoice (PDF)</Button>
            {(i.payments ?? []).filter((p) => p.kind === "payment").map((p, n) => <Button key={p.id} size="sm" variant="subtle" onClick={() => openReceiptPdf(p.id)}>Receipt {n + 1}</Button>)}</div>
        </Card>))}
    </div>
  );
}
