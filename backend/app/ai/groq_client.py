"""
Groq (LLM) wrapper. In MediTwin v2 the LLM is only used for language jobs:
  1. extract_lab_values  — read OCR text of a lab report into structured {name, value, unit}
  2. draft_lab_explanation — explain *already-computed* flags in plain English/Hindi
  3. drug_interaction_explanation — explain the rule-based drug interaction findings
It never decides whether a value is normal or abnormal (rules/lab_engine.py does), never sees the
patient's name (see app/privacy.py), and everything it writes is a DRAFT that a human approves.
"""
import json

from groq import Groq

from app.core.config import settings

# Groq's current developer-tier production model for structured-JSON tasks. llama-3.3-70b-versatile and
# llama-3.1-8b-instant moved to Enterprise-only access on Groq (see console.groq.com/docs/models).
_MODEL_NAME = "openai/gpt-oss-120b"


class GroqNotConfiguredError(Exception):
    pass


def _get_client() -> Groq:
    if not settings.GROQ_API_KEY:
        raise GroqNotConfiguredError("GROQ_API_KEY is not set in the backend .env file. "
                                     "Get a key at https://console.groq.com/keys and add it before using AI features.")
    return Groq(api_key=settings.GROQ_API_KEY, timeout=45.0, max_retries=1)


def _chat_json(system_prompt: str, user_prompt: str) -> dict:
    completion = _get_client().chat.completions.create(
        model=_MODEL_NAME,
        messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
        response_format={"type": "json_object"},
        temperature=0.2,
    )
    raw = completion.choices[0].message.content or "{}"
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {"_raw": raw}
    except json.JSONDecodeError:
        return {"_raw": raw}


def extract_lab_values(scrubbed_text: str) -> list[dict]:
    """Returns [{"name": str, "value": float, "unit": str|None}, ...]. Text must already be PII-scrubbed."""
    system = ("You read OCR text of a medical lab report and extract the test results. "
              'Return ONLY JSON: {"results":[{"name": "<test name exactly as printed>", "value": <number>, "unit": "<unit as printed or null>"}]}. '
              "Rules: one entry per test; value must be a single number; skip anything non-numeric, reference ranges, "
              "dates, ages and page headers; NEVER invent or guess a value that is not in the text.")
    data = _chat_json(system, "REPORT TEXT:\n" + scrubbed_text[:14000])
    out = []
    for r in data.get("results", []) if isinstance(data.get("results"), list) else []:
        try:
            out.append({"name": str(r["name"])[:80], "value": float(r["value"]), "unit": (str(r["unit"])[:30] if r.get("unit") else None)})
        except (KeyError, TypeError, ValueError):
            continue
    return out


def draft_lab_explanation(results: list[dict], language: str = "en", age: float | None = None, sex: str | None = None) -> dict:
    """
    results = [{code, name, value, unit, flag, ref_text, interpretation}] where `flag` was computed by software.
    Returns {"summary": str, "items": [{"code","text"}], "when_to_seek_care": str}.
    """
    lang = "Hindi (Devanagari script, simple everyday words)" if language == "hi" else "simple English"
    system = (
        "You help a lab technician prepare a patient-friendly explanation of blood test results. Write in " + lang + ", at about "
        "a Class 6 reading level. STRICT RULES: (1) The flags (normal/low/high/critical) were computed by lab software — never change "
        "them. (2) Do NOT diagnose any disease, do NOT name medicines or doses. (3) For each abnormal item, in 1-2 sentences say what "
        "the test measures and that many things can cause such a result, and that a physician should interpret it. (4) For critical "
        "items say the patient should seek medical attention promptly. (5) For normal items give one short reassuring sentence in the "
        'summary only. Return ONLY JSON: {"summary": "<3-5 sentences overall>", "items": [{"code": "<code from input>", "text": '
        '"<explanation>"}], "when_to_seek_care": "<2 sentences about warning signs / when to see a doctor soon>"}. '
        "Include items only for abnormal or critical results.")
    user = json.dumps({"age": age, "sex": sex, "results": results}, ensure_ascii=False)
    data = _chat_json(system, user)
    if "_raw" in data:
        return {"summary": "", "items": [], "when_to_seek_care": ""}
    valid_codes = {r["code"] for r in results}
    items = [{"code": i["code"], "text": str(i.get("text", ""))[:600]} for i in data.get("items", [])
             if isinstance(i, dict) and i.get("code") in valid_codes]
    return {"summary": str(data.get("summary", ""))[:1500], "items": items, "when_to_seek_care": str(data.get("when_to_seek_care", ""))[:600]}


def drug_interaction_explanation(drug_names: list[str], rule_based_findings: dict) -> dict:
    system = ('You are a pharmacology assistant. Return ONLY JSON: {"plain_language_summary": "2-3 sentences", '
              '"alternative_suggestions": [{"replace": "drug", "with": "safer alternative to DISCUSS with a prescriber", "reason": "why"}], '
              '"disclaimer": "AI-generated aid; a pharmacist or prescriber must confirm."} '
              "Never tell the user to stop or change a medicine on their own. If there are no interactions, alternative_suggestions is [].")
    data = _chat_json(system, f"Medicines: {', '.join(drug_names)}\nRule-based findings: {json.dumps(rule_based_findings)}")
    if "_raw" in data:
        return {"plain_language_summary": "", "alternative_suggestions": [], "disclaimer": "AI-generated aid; a pharmacist or prescriber must confirm."}
    alts = [a for a in data.get("alternative_suggestions", []) if isinstance(a, dict) and {"replace", "with", "reason"} <= set(a)]
    return {"plain_language_summary": str(data.get("plain_language_summary", "")), "alternative_suggestions": alts,
            "disclaimer": str(data.get("disclaimer", "AI-generated aid; a pharmacist or prescriber must confirm."))}
