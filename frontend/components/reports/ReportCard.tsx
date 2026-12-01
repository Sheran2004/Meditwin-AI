import { Badge } from "@/components/ui/Extras";
import type { Report } from "@/lib/api";

export function ReportCard({ report }: { report: Report }) {
  const items = report.abnormal_values?.items ?? [];
  return (
    <div className="rounded-panel border border-line bg-surface p-5 shadow-panel">
      <div className="flex items-center justify-between">
        <p className="text-xs text-muted">Uploaded {new Date(report.uploaded_at + "Z").toLocaleString()}</p>
        <Badge tone="info">{report.language === "hi" ? "Hindi" : "English"}</Badge>
      </div>
      <p className="mt-3 text-sm leading-relaxed text-ink/90">{report.ai_summary?.summary}</p>

      {items.length > 0 ? (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-line text-[13px] text-muted">
                <th className="pb-2 pr-4 font-medium">Test</th><th className="pb-2 pr-4 font-medium">Value</th><th className="pb-2 pr-4 font-medium">Reference range</th><th className="pb-2 font-medium">What it means</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item, i) => (
                <tr key={i} className="border-b border-line align-top last:border-0">
                  <td className="py-2.5 pr-4 font-medium text-ink">{item.name}</td>
                  <td className="py-2.5 pr-4 font-semibold text-warn">{item.value}</td>
                  <td className="py-2.5 pr-4 text-muted">{item.normal_range}</td>
                  <td className="py-2.5 text-ink/80">{item.explanation}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="mt-3 text-sm text-ok">No values outside the reference range were found.</p>
      )}
      {report.ai_summary?.unmapped && report.ai_summary.unmapped.length > 0 && (
        <p className="mt-3 text-xs text-muted">Not recognised, so not checked: {report.ai_summary.unmapped.join(", ")}.</p>
      )}
      <p className="mt-4 text-xs text-muted">{report.ai_summary?.note ?? "AI-assisted explanation. Not a diagnosis."}</p>
    </div>
  );
}
