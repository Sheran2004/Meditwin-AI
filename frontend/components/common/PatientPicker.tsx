"use client";

import { useEffect, useState } from "react";
import { Input } from "@/components/ui/Input";
import { listPatients, type Patient } from "@/lib/api";

export function PatientPicker({ onSelect, label = "Find patient (name or email)" }: { onSelect: (p: Patient) => void; label?: string }) {
  const [q, setQ] = useState("");
  const [rows, setRows] = useState<Patient[]>([]);

  useEffect(() => {
    const t = setTimeout(() => { listPatients(q.trim() || undefined).then(setRows).catch(() => setRows([])); }, 250);
    return () => clearTimeout(t);
  }, [q]);

  return (
    <div className="flex flex-col gap-2">
      <Input label={label} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Start typing…" />
      <div className="max-h-52 overflow-auto rounded-lg border border-line">
        {rows.length === 0 && <p className="p-3 text-sm text-muted">No patients found.</p>}
        {rows.map((p) => (
          <button key={p.id} onClick={() => onSelect(p)} className="flex w-full items-center justify-between px-3 py-2 text-left text-sm hover:bg-raised/60">
            <span className="font-medium text-ink">{p.full_name}</span>
            <span className="text-xs text-muted">{p.email}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
