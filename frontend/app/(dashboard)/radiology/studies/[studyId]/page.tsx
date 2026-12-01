"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { DashboardShell } from "@/components/dashboard/DashboardShell";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Badge, ErrorText, Hint, SectionTitle, Textarea, fmtDate, type Tone } from "@/components/ui/Extras";
import { aiSecondLook, errorMessage, fetchStudyImageUrl, getQuestions, getStudy, overrideScreening, releaseStudy, submitScreening, uploadStudyImage, type Study } from "@/lib/api";

const LEVEL: Record<string, Tone> = { block: "bad", review: "warn", info: "info" };

export default function StudyPage() {
  const studyId = useParams().studyId as string;
  const [study, setStudy] = useState<Study | null>(null);
  const [questions, setQuestions] = useState<{ id: string; text: string }[]>([]);
  const [answers, setAnswers] = useState<Record<string, boolean>>({});
  const [reason, setReason] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [imgUrl, setImgUrl] = useState<string | null>(null);
  const [notes, setNotes] = useState("");
  const [keep, setKeep] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    const s = await getStudy(studyId);
    setStudy(s);
    if (s.screening) setAnswers(s.screening.answers);
    return s;
  }, [studyId]);

  useEffect(() => { load().then((s) => getQuestions(s.modality).then(setQuestions)); }, [load]);
  useEffect(() => {
    let url: string | null = null;
    if (study?.has_image) fetchStudyImageUrl(studyId).then((u) => { url = u; setImgUrl(u); }).catch(() => setImgUrl(null));
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [study?.has_image, study?.imaged_at, studyId]);

  async function run(label: string, fn: () => Promise<Study>) {
    setBusy(label); setErr(null);
    try { setStudy(await fn()); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(null); }
  }

  if (!study) return <DashboardShell allowedRoles={["radiology_tech", "admin"]} title="Study"><p className="text-sm text-muted">Loading…</p></DashboardShell>;
  const released = study.status === "released";
  const safetyOk = study.screening_status === "clear" || !!study.override_reason;
  const canAi = study.modality === "xray" && study.body_part === "chest";

  return (
    <DashboardShell allowedRoles={["radiology_tech", "admin"]} title={`${study.patient_name ?? "Patient"} · ${study.modality.toUpperCase()} ${study.body_part}`}>
      <div className="-mt-4 mb-6 flex flex-wrap items-center gap-2 text-sm text-muted">
        <span>Ordered {fmtDate(study.created_at)}{study.indication ? ` · ${study.indication}` : ""}</span>
        <Badge tone={released ? "good" : "info"}>{study.status}</Badge>{study.priority === "urgent" && <Badge tone="bad">Urgent</Badge>}
      </div>
      <ErrorText>{err}</ErrorText>
      <div className="flex flex-col gap-6">
        <Card>
          <SectionTitle>1. Pre-scan safety screening</SectionTitle>
          {!released && (
            <>
              <div className="grid gap-2 sm:grid-cols-2">
                {questions.map((q) => (
                  <label key={q.id} className="flex items-start gap-2 text-sm text-ink/80">
                    <input type="checkbox" className="mt-1" checked={!!answers[q.id]} onChange={(e) => setAnswers({ ...answers, [q.id]: e.target.checked })} /> {q.text}
                  </label>
                ))}
              </div>
              <Button className="mt-3" onClick={() => run("screen", () => submitScreening(studyId, answers))} isLoading={busy === "screen"}>Check safety</Button>
              <Hint>Tick YES answers only. The check uses the patient latest verified creatinine (if any) to estimate eGFR for contrast safety.</Hint>
            </>
          )}
          {study.screening && (
            <div className="mt-4 flex flex-col gap-2">
              <Badge tone={study.screening.status === "clear" ? "good" : study.screening.status === "blocked" ? "bad" : "warn"}>Screening: {study.screening.status.replace("_", " ")}</Badge>
              {study.screening.findings.map((f, i) => <p key={i} className="text-sm"><Badge tone={LEVEL[f.level]}>{f.level}</Badge> <span className="text-ink/80">{f.message}</span></p>)}
              {study.screening.egfr_used !== null && <Hint>eGFR used: {Math.round(study.screening.egfr_used)}</Hint>}
              {(study.screening_status === "needs_review" || study.screening_status === "blocked") && !released && (
                study.override_reason ? <p className="text-sm text-warn">Acknowledged by technician: {study.override_reason}</p> : (
                  <div className="mt-2 rounded border border-warn/40 p-3">
                    <Textarea label="You are responsible for proceeding. Write why it is safe (min 10 characters, audited)" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
                    <Button className="mt-2" variant="ghost" onClick={() => run("override", () => overrideScreening(studyId, reason))} isLoading={busy === "override"} disabled={reason.trim().length < 10}>Reviewed, proceed</Button>
                  </div>
                )
              )}
            </div>
          )}
        </Card>

        {safetyOk && (
          <Card>
            <SectionTitle>2. Image and quality check</SectionTitle>
            {!released && (
              <div className="flex flex-wrap items-center gap-3">
                <input type="file" accept="image/png,image/jpeg,.dcm,application/dicom" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="text-sm" />
                <Button onClick={() => file && run("upload", () => uploadStudyImage(studyId, file))} isLoading={busy === "upload"} disabled={!file}>{study.has_image ? "Replace image" : "Upload image"}</Button>
              </div>
            )}
            <Hint>PNG, JPEG or DICOM. DICOM patient name and ID are never read or stored. The file is encrypted at rest.</Hint>
            {imgUrl && (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={imgUrl} alt="Uploaded scan preview" className="mt-4 max-h-96 rounded border border-line" />
            )}
            {study.qc && (
              <div className="mt-4 text-sm">
                <Badge tone={study.qc.verdict === "acceptable" ? "good" : study.qc.verdict === "consider_retake" ? "warn" : "neutral"}>Quality: {study.qc.verdict.replace("_", " ")}</Badge>
                {study.qc.issues.map((i) => <p key={i.code} className="mt-1 text-ink/80">• {i.message}</p>)}
                {study.qc.note && <Hint>{study.qc.note}</Hint>}
              </div>
            )}
          </Card>
        )}

        {study.has_image && (
          <Card>
            <SectionTitle>3. AI second look</SectionTitle>
            {canAi ? (
              <>
                {!released && <Button variant="ghost" onClick={() => run("ai", () => aiSecondLook(studyId))} isLoading={busy === "ai"}>Run AI second look</Button>}
                <Hint>Chest X-ray only. Research-grade model that helps prioritise which studies get reviewed first. It never gives a diagnosis and is never shown to the patient. Needs patient AI consent.</Hint>
                {study.ai && (
                  <div className="mt-3 text-sm">
                    <Badge tone={study.ai.flagged ? "warn" : "good"}>{study.ai.flagged ? `Flagged for faster review: ${study.ai.flag_reasons.join(", ")}` : "No finding above the flag threshold"}</Badge>
                    <div className="mt-2 grid gap-1 sm:grid-cols-2">{study.ai.findings.map((f) => <p key={f.name} className="text-ink/75">{f.name}: {(f.probability * 100).toFixed(0)}%</p>)}</div>
                    <Hint>{study.ai.model}. {study.ai.disclaimer}</Hint>
                  </div>
                )}
              </>
            ) : <p className="text-sm text-muted">No validated AI model is included for {study.modality.toUpperCase()} {study.body_part}. Review is fully manual, and we do not pretend otherwise.</p>}
          </Card>
        )}

        {study.status === "imaged" && (
          <Card>
            <SectionTitle>4. Release</SectionTitle>
            <Textarea label="Technician notes (internal, not shown to the patient)" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} />
            {study.qc?.verdict === "consider_retake" && <label className="mt-3 flex items-center gap-2 text-sm text-warn"><input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} /> Quality check suggests a retake. I reviewed the image and keep it.</label>}
            <Button className="mt-3" onClick={() => run("release", () => releaseStudy(studyId, notes, keep))} isLoading={busy === "release"} disabled={study.qc?.verdict === "consider_retake" && !keep}>Release to patient record</Button>
          </Card>
        )}
        {released && <Card><SectionTitle>Released</SectionTitle><p className="whitespace-pre-line text-sm text-ink/80">{study.patient_summary}</p><Hint>Estimated dose {study.est_dose_msv} mSv · {fmtDate(study.released_at)}</Hint></Card>}
      </div>
    </DashboardShell>
  );
}
