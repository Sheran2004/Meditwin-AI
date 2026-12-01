"use client";

import clsx from "clsx";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { NewsBadge, bandEdge, edgeClass } from "@/components/common/Flags";
import { PatientPicker } from "@/components/common/PatientPicker";
import { DashboardShell } from "@/components/dashboard/DashboardShell";
import { Card } from "@/components/ui/Card";
import { Hint, SectionTitle, fmtDate } from "@/components/ui/Extras";
import { EmptyState, SkeletonRows } from "@/components/ui/Feedback";
import { getBoard, type BoardRow } from "@/lib/api";

export default function NurseHome() {
  const router = useRouter();
  const [rows, setRows] = useState<BoardRow[] | null>(null);

  const load = useCallback(() => { getBoard().then(setRows).catch(() => setRows([])); }, []);
  useEffect(() => { load(); const t = setInterval(load, 30000); return () => clearInterval(t); }, [load]);

  return (
    <DashboardShell allowedRoles={["nurse", "admin"]} title="Ward board" subtitle="Patients with the highest early-warning score come first. Refreshes every 30 seconds.">
      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <Card className="overflow-hidden p-0 sm:p-0">
          {rows === null ? <div className="p-6"><SkeletonRows rows={5} /></div> : rows.length === 0 ? (
            <EmptyState icon="activity" title="No readings recorded yet">Search for a patient on the right and record their first set of vitals. They will appear here, ranked by risk.</EmptyState>
          ) : (
            <div className="flex flex-col">
              {rows.map((r) => (
                <Link key={r.patient_id} href={`/nurse/patients/${r.patient_id}`}
                  className={clsx("flex flex-wrap items-center justify-between gap-3 border-b border-l-[3px] border-b-line px-5 py-4 transition-colors first:rounded-tr-panel last:border-b-0 hover:bg-raised/60", edgeClass(bandEdge(r.news2_band)))}>
                  <div className="min-w-0">
                    <p className="font-semibold text-ink">{r.full_name}</p>
                    <p className="mt-0.5 text-xs text-muted">Pulse {r.heart_rate ?? "–"}, SpO2 {r.spo2 ?? "–"}, systolic {r.bp_systolic ?? "–"}, temperature {r.temperature ?? "–"}. Recorded {fmtDate(r.recorded_at)}</p>
                  </div>
                  <NewsBadge score={r.news2_score} band={r.news2_band} />
                </Link>
              ))}
            </div>
          )}
        </Card>
        <Card className="h-fit">
          <SectionTitle>Open a patient</SectionTitle>
          <PatientPicker onSelect={(p) => router.push(`/nurse/patients/${p.id}`)} label="Name or email" />
          <div className="mt-3"><Hint>Opening a patient is recorded in the audit log.</Hint></div>
        </Card>
      </div>
    </DashboardShell>
  );
}
