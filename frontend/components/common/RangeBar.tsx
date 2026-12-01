import clsx from "clsx";

/**
 * The reference-range bar from a lab report: a track, the normal zone shaded, and a marker for the measured value.
 * Colour comes from the flag computed by the rules engine (never from the AI).
 */
export function RangeBar({ value, low, high, flag, width = 112, animateFrom }: {
  value: number; low: number | null; high: number | null; flag: string; width?: number; animateFrom?: number;
}) {
  if (low === null && high === null) return null;
  let min: number, max: number, zoneFrom: number, zoneTo: number;
  if (low !== null && high !== null) {
    const span = high - low;
    min = Math.max(0, low - span * 0.8); max = high + span * 0.8; zoneFrom = low; zoneTo = high;
  } else if (high !== null) {
    min = 0; max = high * 1.7; zoneFrom = 0; zoneTo = high;
  } else {
    min = 0; max = (low as number) * 2.2; zoneFrom = low as number; zoneTo = max;
  }
  const pct = (x: number) => Math.min(100, Math.max(0, ((x - min) / (max - min)) * 100));
  const tone = flag === "normal" ? "bg-ok" : flag.startsWith("critical") || flag === "implausible" ? "bg-crit" : "bg-warn";
  const pos = animateFrom !== undefined ? animateFrom : pct(value);
  return (
    <div className="relative h-4" style={{ width }} role="img"
      aria-label={`Value ${value}, reference ${low ?? "no minimum"} to ${high ?? "no maximum"}, ${flag.replace("_", " ")}`}>
      <div className="absolute inset-x-0 top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-raised" />
      <div className="absolute top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-ok/35" style={{ left: `${pct(zoneFrom)}%`, width: `${pct(zoneTo) - pct(zoneFrom)}%` }} />
      <div className={clsx("marker-slide absolute top-1/2 h-3.5 w-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-surface", tone)} style={{ left: `${pos}%` }} />
    </div>
  );
}
