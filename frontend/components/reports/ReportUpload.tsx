"use client";

import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { fieldClass } from "@/components/ui/Input";
import { errorMessage, uploadReport, type Report } from "@/lib/api";

interface Props {
  patientId: string;
  onUploaded: (report: Report) => void;
}

export function ReportUpload({ patientId, onUploaded }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [language, setLanguage] = useState<"en" | "hi">("en");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleUpload() {
    if (!file) return;
    setIsLoading(true);
    setError(null);
    try {
      onUploaded(await uploadReport(patientId, file, language));
      setFile(null);
    } catch (err) {
      setError(errorMessage(err, "Upload failed. Please try again."));
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
      <div className="flex-1">
        <label className="text-[13px] font-medium text-ink/80">Lab report (PDF, PNG or JPEG)</label>
        <input type="file" accept="application/pdf,image/png,image/jpeg" onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          className="mt-1.5 block w-full text-sm text-muted file:mr-3 file:cursor-pointer file:rounded-control file:border-0 file:bg-raised file:px-3 file:py-2 file:text-sm file:font-medium file:text-ink hover:file:bg-line" />
      </div>
      <select aria-label="Explanation language" value={language} onChange={(e) => setLanguage(e.target.value as "en" | "hi")} className={`${fieldClass} sm:w-36`}>
        <option value="en">English</option>
        <option value="hi">Hindi</option>
      </select>
      <Button onClick={handleUpload} isLoading={isLoading} disabled={!file}>Explain report</Button>
      {error && <p role="alert" className="text-sm text-crit">{error}</p>}
    </div>
  );
}
