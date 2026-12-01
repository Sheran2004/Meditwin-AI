"use client";

import clsx from "clsx";
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Hint, SectionTitle } from "@/components/ui/Extras";
import { fieldClass } from "@/components/ui/Input";
import { checkDrugInteractions, type DrugInteractionResult } from "@/lib/api";

export function DrugInteractionPanel() {
  const [medsInput, setMedsInput] = useState("");
  const [result, setResult] = useState<DrugInteractionResult | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleCheck() {
    const medicines = medsInput.split(",").map((m) => m.trim()).filter(Boolean);
    if (medicines.length === 0) return;
    setIsLoading(true);
    setError(null);
    try {
      setResult(await checkDrugInteractions(medicines));
    } catch (err: any) {
      setError(err?.response?.data?.detail ?? "Request failed. Is GROQ_API_KEY set in backend/.env?");
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <SectionTitle>Medicine safety check</SectionTitle>
        <label htmlFor="meds" className="text-[13px] font-medium text-ink/80">Medicines, separated by commas</label>
        <input id="meds" value={medsInput} onChange={(e) => setMedsInput(e.target.value)} placeholder="warfarin, aspirin, metformin" className={`${fieldClass} mt-1.5`} />
        <Button className="mt-4" onClick={handleCheck} isLoading={isLoading} disabled={medsInput.trim().length < 2}>
          Check interactions
        </Button>
        {error && <p className="mt-3 text-sm text-crit">{error}</p>}
      </Card>

      {result && (
        <Card>
          {result.interactions.length === 0 ? (
            <p className="text-sm text-ok">No known dangerous interactions found in this combination.</p>
          ) : (
            <div className="flex flex-col gap-2">
              {result.interactions.map((i, idx) => (
                <div
                  key={idx}
                  className={clsx(
                    "rounded-control border border-line p-3 text-sm",
                    i.severity === "high" && "border-crit/40 bg-crit/10",
                    i.severity === "medium" && "border-warn/40 bg-warn/10"
                  )}
                >
                  <p className="font-medium text-ink">
                    {i.drug_a} + {i.drug_b} <span className="text-xs text-muted">{i.severity} severity</span>
                  </p>
                  <p className="mt-1 text-ink/75">{i.note}</p>
                </div>
              ))}
            </div>
          )}

          {(result.pregnancy_risk_drugs.length > 0 || result.kidney_risk_drugs.length > 0 || result.liver_risk_drugs.length > 0) && (
            <div className="mt-4 flex flex-wrap gap-4 text-xs text-muted">
              {result.pregnancy_risk_drugs.length > 0 && <span>Pregnancy risk: {result.pregnancy_risk_drugs.join(", ")}</span>}
              {result.kidney_risk_drugs.length > 0 && <span>Kidney risk: {result.kidney_risk_drugs.join(", ")}</span>}
              {result.liver_risk_drugs.length > 0 && <span>Liver risk: {result.liver_risk_drugs.join(", ")}</span>}
            </div>
          )}

          {result.plain_language_summary && (
            <p className="mt-4 text-sm text-ink/80">{result.plain_language_summary}</p>
          )}

          {result.alternative_suggestions.length > 0 && (
            <>
              <p className="mb-2 mt-4 text-sm font-medium text-ink/80">Suggested alternatives</p>
              <ul className="list-inside list-disc text-sm text-ink/75">
                {result.alternative_suggestions.map((s, i) => (
                  <li key={i}>Replace <b>{s.replace}</b> with <b>{s.with}</b> — {s.reason}</li>
                ))}
              </ul>
            </>
          )}

          <div className="mt-5"><Hint>{result.disclaimer}</Hint></div>
        </Card>
      )}
    </div>
  );
}
