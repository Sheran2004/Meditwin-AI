"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { DashboardShell } from "@/components/dashboard/DashboardShell";
import clsx from "clsx";
import { edgeClass } from "@/components/common/Flags";
import { Card } from "@/components/ui/Card";
import { Badge, TabBar, fmtDate } from "@/components/ui/Extras";
import { EmptyState, SkeletonRows } from "@/components/ui/Feedback";
import { listStudies, type Study } from "@/lib/api";

type Filter = "todo" | "imaged" | "released";
const FILTERS: Record<Filter, string[]> = { todo: ["ordered", "screened"], imaged: ["imaged"], released: ["released"] };

export default function RadiologyHome() {
  const [studies, setStudies] = useState<Study[]>([]);
  const [tab, setTab] = useState<Filter>("todo");
  const [loading, setLoading] = useState(true);
  useEffect(() => { listStudies().then(setStudies).finally(() => setLoading(false)); }, []);
  const rows = studies.filter((s) => FILTERS[tab].includes(s.status));

  return (
    <DashboardShell allowedRoles={["radiology_tech", "admin"]} title="Imaging worklist" subtitle="Urgent and AI-flagged studies come first.">
      <TabBar value={tab} onChange={setTab} tabs={[
        { id: "todo", label: `To scan (${studies.filter((s) => FILTERS.todo.includes(s.status)).length})` },
        { id: "imaged", label: `Imaged, to release (${studies.filter((s) => s.status === "imaged").length})` },
        { id: "released", label: "Released" }]} />
      <Card className="overflow-hidden p-0 sm:p-0">
        {loading ? <div className="p-6"><SkeletonRows rows={4} /></div> : rows.length === 0 ? (
          <EmptyState icon="scan" title={tab === "todo" ? "No scans waiting" : tab === "imaged" ? "Nothing to release" : "No released scans yet"}>
            {tab === "todo" ? "New imaging orders from reception will show up here." : tab === "imaged" ? "Studies you have imaged but not yet released appear here." : "Studies you release will be listed here."}
          </EmptyState>
        ) : (
          <div className="flex flex-col">
            {rows.map((s) => (
              <Link key={s.id} href={`/radiology/studies/${s.id}`}
                className={clsx("flex flex-wrap items-center justify-between gap-3 border-b border-l-[3px] border-b-line px-5 py-4 transition-colors last:border-b-0 hover:bg-raised/60",
                  edgeClass(s.screening_status === "blocked" ? "crit" : s.priority === "urgent" || s.ai_flagged || s.screening_status === "needs_review" || s.qc?.verdict === "consider_retake" ? "warn" : "none"))}>
                <div>
                  <p className="font-semibold text-ink">{s.patient_name} <span className="font-normal text-muted">{s.modality.toUpperCase()} {s.body_part}</span></p>
                  <p className="mt-0.5 text-xs text-muted">Ordered {fmtDate(s.created_at)}{s.indication ? `. ${s.indication}` : ""}</p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {s.priority === "urgent" && <Badge tone="bad">Urgent</Badge>}
                  {s.ai_flagged && <Badge tone="warn">AI flagged, review soon</Badge>}
                  {s.screening_status === "blocked" && <Badge tone="bad">Safety blocked</Badge>}
                  {s.screening_status === "needs_review" && <Badge tone="warn">Safety review</Badge>}
                  {s.qc?.verdict === "consider_retake" && <Badge tone="warn">Retake suggested</Badge>}
                  <Badge tone={s.status === "released" ? "good" : "info"}>{s.status}</Badge>
                </div>
              </Link>
            ))}
          </div>
        )}
      </Card>
    </DashboardShell>
  );
}
