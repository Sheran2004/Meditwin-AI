"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { DashboardShell } from "@/components/dashboard/DashboardShell";
import clsx from "clsx";
import { edgeClass } from "@/components/common/Flags";
import { Card } from "@/components/ui/Card";
import { Badge, TabBar, fmtDate } from "@/components/ui/Extras";
import { EmptyState, SkeletonRows } from "@/components/ui/Feedback";
import { AnalyserInbox } from "@/components/lab/AnalyserInbox";
import { listLabOrders, type LabOrder } from "@/lib/api";

type Filter = "todo" | "in_review" | "released" | "analyser";
const FILTERS: Record<Filter, string[]> = { todo: ["ordered", "collected"], in_review: ["in_review"], released: ["released"], analyser: [] };

export default function LabHome() {
  const [orders, setOrders] = useState<LabOrder[]>([]);
  const [tab, setTab] = useState<Filter>("todo");
  const [loading, setLoading] = useState(true);
  useEffect(() => { listLabOrders().then(setOrders).finally(() => setLoading(false)); }, []);
  const rows = orders.filter((o) => FILTERS[tab].includes(o.status));

  return (
    <DashboardShell allowedRoles={["lab_tech", "admin"]} title="Lab worklist" subtitle="Urgent orders come first. Open an order to enter or upload results.">
      <TabBar value={tab} onChange={setTab} tabs={[
        { id: "todo", label: `To process (${orders.filter((o) => FILTERS.todo.includes(o.status)).length})` },
        { id: "in_review", label: `Awaiting my review (${orders.filter((o) => o.status === "in_review").length})` },
        { id: "released", label: "Released" },
        { id: "analyser", label: "Analyser inbox" }]} />
      {tab === "analyser" ? <AnalyserInbox /> : <Card className="overflow-hidden p-0 sm:p-0">
        {loading ? <div className="p-6"><SkeletonRows rows={4} /></div> : rows.length === 0 ? (
          <EmptyState icon="flask" title={tab === "todo" ? "Nothing waiting" : tab === "in_review" ? "Nothing to review" : "No released results yet"}>
            {tab === "todo" ? "New orders from reception will show up here." : tab === "in_review" ? "Orders with entered results that still need your verification appear here." : "Orders you release will be listed here."}
          </EmptyState>
        ) : (
          <div className="flex flex-col">
            {rows.map((o) => (
              <Link key={o.id} href={`/lab/orders/${o.id}`}
                className={clsx("flex flex-wrap items-center justify-between gap-3 border-b border-l-[3px] border-b-line px-5 py-4 transition-colors last:border-b-0 hover:bg-raised/60",
                  edgeClass(o.has_critical ? "crit" : o.priority === "urgent" ? "warn" : "none"))}>
                <div>
                  <p className="font-semibold text-ink">{o.patient_name} <span className="font-normal text-muted">{o.panels.join(", ")}</span></p>
                  <p className="mt-0.5 text-xs text-muted">{o.accession_no}. Ordered {fmtDate(o.created_at)}</p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {o.priority === "urgent" && <Badge tone="bad">Urgent</Badge>}
                  {o.has_critical && <Badge tone="bad">Critical value</Badge>}
                  {o.n_unverified > 0 && <Badge tone="warn">{o.n_unverified} to verify</Badge>}
                  <Badge tone={o.status === "released" ? "good" : "info"}>{o.status.replace("_", " ")}</Badge>
                </div>
              </Link>
            ))}
          </div>
        )}
      </Card>}
    </DashboardShell>
  );
}
