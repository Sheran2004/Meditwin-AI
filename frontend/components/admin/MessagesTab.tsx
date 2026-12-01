"use client";

import { useEffect, useState } from "react";
import { Badge, fmtDate } from "@/components/ui/Extras";
import { Card } from "@/components/ui/Card";
import { EmptyState, SkeletonRows } from "@/components/ui/Feedback";
import { notificationLog } from "@/lib/api";

export function MessagesTab() {
  const [rows, setRows] = useState<Awaited<ReturnType<typeof notificationLog>> | null>(null);
  useEffect(() => { notificationLog().then(setRows).catch(() => setRows([])); }, []);
  return (
    <Card className="overflow-hidden p-0 sm:p-0">
      {rows === null ? <div className="p-5"><SkeletonRows rows={4} /></div> : rows.length === 0 ? (
        <EmptyState icon="mail" title="No messages sent yet">When a report or scan is released, or someone resets a password, the messages and their outcome appear here. Messages never contain results.</EmptyState>
      ) : (
        <div className="overflow-x-auto"><table className="w-full text-left text-sm">
          <thead><tr className="border-b border-line text-[13px] text-muted"><th className="px-5 py-3 font-medium">When</th><th className="px-5 py-3 font-medium">Channel</th><th className="px-5 py-3 font-medium">Message</th><th className="px-5 py-3 font-medium">To</th><th className="px-5 py-3 font-medium">Outcome</th></tr></thead>
          <tbody>{rows.map((n, i) => (
            <tr key={i} className="border-b border-line last:border-0">
              <td className="whitespace-nowrap px-5 py-2.5 text-xs text-muted">{fmtDate(n.at)}</td><td className="px-5 py-2.5 text-ink">{n.channel}</td>
              <td className="px-5 py-2.5 text-ink/80">{n.template.replace("_", " ")}</td><td className="px-5 py-2.5 font-mono text-xs text-muted">{n.to}</td>
              <td className="px-5 py-2.5"><Badge tone={n.status === "sent" ? "good" : "bad"}>{n.status}</Badge>{n.error && <p className="mt-1 max-w-xs text-xs text-muted">{n.error}</p>}</td>
            </tr>))}</tbody>
        </table></div>
      )}
    </Card>
  );
}
