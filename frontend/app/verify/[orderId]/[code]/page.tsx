"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Wordmark } from "@/components/brand/Logo";
import { Badge } from "@/components/ui/Extras";
import { Skeleton } from "@/components/ui/Feedback";
import { publicVerify } from "@/lib/api";

type Result = Awaited<ReturnType<typeof publicVerify>>;

/** Public page opened by the QR code on a printed report. It shows no results and only the patient's initials. */
export default function VerifyReportPage() {
  const { orderId, code } = useParams() as { orderId: string; code: string };
  const [r, setR] = useState<Result | null>(null);
  const [bad, setBad] = useState(false);
  useEffect(() => { publicVerify(orderId, code).then(setR).catch(() => setBad(true)); }, [orderId, code]);

  return (
    <main className="flex min-h-screen items-center justify-center bg-bg px-4">
      <div className="w-full max-w-md rounded-panel border border-line bg-surface p-7 shadow-panel">
        <Wordmark className="text-ink" />
        <h1 className="mt-6 text-xl font-semibold tracking-tight text-ink">Report check</h1>
        {!r && !bad && <div className="mt-4 space-y-3"><Skeleton className="h-4 w-3/4" /><Skeleton className="h-4 w-1/2" /></div>}
        {bad && (
          <div className="mt-4">
            <Badge tone="bad">Not recognised</Badge>
            <p className="mt-3 text-sm leading-relaxed text-ink/80">This code does not match any report we issued. The printout may be forged or the link may be damaged. Contact the laboratory.</p>
          </div>
        )}
        {r && (
          <div className="mt-4">
            <Badge tone={r.state === "current" ? "good" : r.state === "superseded" ? "warn" : "bad"}>{r.state === "current" ? "Genuine and current" : r.state === "superseded" ? "Genuine, but corrected later" : "Under correction"}</Badge>
            <p className="mt-3 text-sm leading-relaxed text-ink/80">{r.message}</p>
            <dl className="mt-5 grid grid-cols-[120px_1fr] gap-y-2 text-sm">
              <dt className="text-muted">Laboratory</dt><dd className="font-medium text-ink">{r.lab}</dd>
              <dt className="text-muted">Report number</dt><dd className="font-medium text-ink">{r.accession_no}</dd>
              <dt className="text-muted">Patient</dt><dd className="font-medium text-ink">{r.patient_initials}</dd>
              <dt className="text-muted">Version</dt><dd className="font-medium text-ink">{r.printed_version} of {r.latest_version}</dd>
              {r.released_at && (<><dt className="text-muted">Issued</dt><dd className="font-medium text-ink">{new Date(r.released_at + "Z").toLocaleDateString()}</dd></>)}
            </dl>
            <p className="mt-5 text-xs text-muted">This page confirms a report exists and which version you hold. It does not show any results.</p>
          </div>
        )}
      </div>
    </main>
  );
}
