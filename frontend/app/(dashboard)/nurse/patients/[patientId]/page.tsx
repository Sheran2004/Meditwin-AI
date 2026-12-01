"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { VitalsChart } from "@/components/charts/VitalsChart";
import { NewsBadge } from "@/components/common/Flags";
import { AlertsLog } from "@/components/dashboard/AlertsLog";
import { DashboardShell } from "@/components/dashboard/DashboardShell";
import { DrugInteractionPanel } from "@/components/clinical/DrugInteractionPanel";
import { CalculatedList, ResultsTable } from "@/components/lab/ResultsTable";
import { Badge, SectionTitle, TabBar, fmtDate } from "@/components/ui/Extras";
import { Card } from "@/components/ui/Card";
import { VitalsForm } from "@/components/vitals/VitalsForm";
import { getAlerts, getPatient, getPatientLabOrders, getVitalsTimeline, type AlertLog, type LabOrder, type Patient, type Vitals } from "@/lib/api";

type Tab = "vitals" | "labs" | "medication";

export default function NursePatientPage() {
  const patientId = useParams().patientId as string;
  const [patient, setPatient] = useState<Patient | null>(null);
  const [vitals, setVitals] = useState<Vitals[]>([]);
  const [alerts, setAlerts] = useState<AlertLog[]>([]);
  const [labs, setLabs] = useState<LabOrder[]>([]);
  const [tab, setTab] = useState<Tab>("vitals");

  const load = useCallback(async () => {
    const [p, v, a, l] = await Promise.all([getPatient(patientId), getVitalsTimeline(patientId), getAlerts(patientId), getPatientLabOrders(patientId)]);
    setPatient(p); setVitals(v); setAlerts(a); setLabs(l);
  }, [patientId]);
  useEffect(() => { load(); }, [load]);

  const latest = vitals[vitals.length - 1];
  return (
    <DashboardShell allowedRoles={["nurse", "admin"]} title={patient?.full_name ?? "Patient"}>
      {patient && (
        <div className="-mt-4 mb-6 flex flex-wrap items-center gap-2 text-sm text-muted">
          <span>{patient.gender ?? "—"} · DOB {patient.date_of_birth ?? "—"} · {patient.blood_group ?? "—"}</span>
          <Badge tone={patient.ai_consent ? "good" : "neutral"}>{patient.ai_consent ? "AI consent given" : "No AI consent"}</Badge>
          {latest && <NewsBadge score={latest.news2_score} band={latest.news2_band} />}
        </div>
      )}
      <TabBar value={tab} onChange={setTab} tabs={[{ id: "vitals", label: "Vitals and alerts" }, { id: "labs", label: "Lab results" }, { id: "medication", label: "Medication safety" }]} />
      {tab === "vitals" && (
        <div className="flex flex-col gap-6">
          <VitalsForm patientId={patientId} onRecorded={() => load()} />
          <Card><SectionTitle>Vitals timeline</SectionTitle><VitalsChart data={vitals} /></Card>
          <Card><SectionTitle>Alert history</SectionTitle><AlertsLog alerts={alerts} /></Card>
        </div>
      )}
      {tab === "labs" && (
        <div className="flex flex-col gap-4">
          {labs.length === 0 && <Card><p className="text-sm text-muted">No lab orders for this patient.</p></Card>}
          {labs.map((o) => (
            <Card key={o.id}>
              <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
                <b>{o.panels.join(", ")}</b><Badge tone={o.status === "released" ? "good" : "info"}>{o.status}</Badge>
                {o.has_critical && <Badge tone="bad">Critical value</Badge>}<span className="text-xs text-muted">{fmtDate(o.created_at)}</span>
              </div>
              {o.results && o.results.length > 0 ? <><ResultsTable results={o.results} /><CalculatedList items={o.calculated ?? []} /></> : <p className="text-sm text-muted">Results not entered yet.</p>}
            </Card>
          ))}
        </div>
      )}
      {tab === "medication" && <DrugInteractionPanel />}
    </DashboardShell>
  );
}
