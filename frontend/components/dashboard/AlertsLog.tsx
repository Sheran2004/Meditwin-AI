import { Badge } from "@/components/ui/Extras";
import { EmptyState } from "@/components/ui/Feedback";
import type { AlertLog } from "@/lib/api";

const LABEL: Record<string, string> = { news2: "Early-warning score", lab_critical: "Critical lab result", spo2: "Oxygen saturation", heart_rate: "Pulse", bp_systolic: "Systolic pressure", temperature: "Temperature" };

export function AlertsLog({ alerts }: { alerts: AlertLog[] }) {
  if (alerts.length === 0) return <EmptyState icon="shield" title="No alerts so far">An alert is logged when a reading or a released lab result needs urgent attention.</EmptyState>;
  return (
    <div className="flex flex-col divide-y divide-line">
      {alerts.map((a) => (
        <div key={a.id} className="flex items-center justify-between gap-3 py-3 text-sm">
          <div>
            <p className="font-medium text-ink">{LABEL[a.trigger_vital] ?? a.trigger_vital.replace("_", " ")}</p>
            <p className="text-xs text-muted">{a.message}. {new Date(a.sent_at + "Z").toLocaleString()}</p>
          </div>
          <Badge tone={a.sent_via === "sms" ? "info" : "neutral"}>{a.sent_via === "sms" ? "SMS sent" : "Logged only"}</Badge>
        </div>
      ))}
    </div>
  );
}
