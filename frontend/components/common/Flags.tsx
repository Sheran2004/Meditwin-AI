import { Badge, type Tone } from "@/components/ui/Extras";

const FLAG: Record<string, [string, Tone]> = {
  normal: ["Normal", "good"], low: ["Low", "warn"], high: ["High", "warn"], critical_low: ["Critical low", "bad"], critical_high: ["Critical high", "bad"],
  implausible: ["Check value", "bad"],
};
export function FlagBadge({ flag }: { flag: string }) {
  const [label, tone] = FLAG[flag] ?? [flag, "neutral" as Tone];
  return <Badge tone={tone}>{label}</Badge>;
}

const BAND: Record<string, [string, Tone]> = { low: ["Low risk", "good"], low_medium: ["Low-medium risk", "warn"], medium: ["Medium risk", "warn"], high: ["High risk", "bad"] };
export function NewsBadge({ score, band }: { score: number | null; band: string | null }) {
  if (score === null || band === null) return <Badge>Not scored</Badge>;
  const [label, tone] = BAND[band] ?? [band, "neutral" as Tone];
  return <Badge tone={tone}>NEWS2 {score}, {label}</Badge>;
}

/** Left edge colour for list rows: lets a long list be scanned by status before reading it. */
export function edgeClass(tone: "ok" | "warn" | "crit" | "none"): string {
  return tone === "ok" ? "border-l-ok" : tone === "warn" ? "border-l-warn" : tone === "crit" ? "border-l-crit" : "border-l-transparent";
}
export const bandEdge = (band: string | null) => (band === "high" ? "crit" : band === "medium" || band === "low_medium" ? "warn" : band === "low" ? "ok" : "none") as "ok" | "warn" | "crit" | "none";
