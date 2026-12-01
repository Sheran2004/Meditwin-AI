"use client";

import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend } from "recharts";
import type { Vitals } from "@/lib/api";

interface VitalsChartProps {
  data: Vitals[];
}

export function VitalsChart({ data }: VitalsChartProps) {
  const chartData = data.map((v) => ({
    time: new Date(v.recorded_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
    "Heart rate": v.heart_rate,
    "SpO2": v.spo2,
    "Systolic BP": v.bp_systolic,
  }));

  if (chartData.length === 0) {
    return (
      <div className="flex h-64 items-center justify-center text-sm text-muted">
        No readings yet. Record the first one above and the trend appears here.
      </div>
    );
  }

  return (
    <ResponsiveContainer width="100%" height={280}>
      <LineChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="rgb(var(--line))" vertical={false} />
        <XAxis dataKey="time" fontSize={12} tickLine={false} axisLine={false} tick={{ fill: "rgb(var(--muted))" }} />
        <YAxis fontSize={12} tickLine={false} axisLine={false} tick={{ fill: "rgb(var(--muted))" }} />
        <Tooltip
          contentStyle={{ borderRadius: 10, fontSize: 12, border: "1px solid rgb(var(--line))", background: "rgb(var(--surface))", color: "rgb(var(--ink))" }}
        />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        <Line type="monotone" dataKey="Heart rate" stroke="rgb(var(--signal))" strokeWidth={2} dot={false} />
        <Line type="monotone" dataKey="SpO2" stroke="rgb(var(--info))" strokeWidth={2} dot={false} />
        <Line type="monotone" dataKey="Systolic BP" stroke="rgb(var(--crit))" strokeWidth={2} dot={false} />
      </LineChart>
    </ResponsiveContainer>
  );
}
