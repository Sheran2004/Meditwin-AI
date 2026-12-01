"""
Best-effort PII scrubbing before any text leaves our servers for an external LLM.
It removes emails, phone numbers, 12-digit national-ID-style numbers (Aadhaar pattern), labelled
name/address/doctor lines, and any known names (e.g. the patient's own name from our DB).
It is a safety net, not a guarantee — which is why AI processing also requires patient consent.
"""
import re

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_AADHAAR = re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}\b")
_LABELLED = re.compile(r"(?im)^\s*(patient\s*name|name|father'?s?\s*name|husband'?s?\s*name|address|referred\s*by|"
                       r"ref\.?\s*by|consultant|doctor|dr\.?|uhid|mrn|patient\s*id|reg(?:istration)?\.?\s*no|"
                       r"phone|mobile|contact|email)\s*[:\-]\s*.*$")


def _is_lab_value_line(line: str) -> bool:
    return bool(re.search(r"\d+\.?\d*\s*(mg/dl|g/dl|%|u/l|mmol/l|fl|pg|ng/ml|pg/ml|miu/l|/cumm|lakh)", line, re.I))


def scrub_text(text: str, known_names: list[str] | None = None) -> str:
    out_lines = []
    for line in text.splitlines():
        if _LABELLED.match(line) and not _is_lab_value_line(line):
            label = line.split(":")[0].split("-")[0].strip()
            out_lines.append(f"{label}: [REDACTED]")
        else:
            out_lines.append(line)
    t = "\n".join(out_lines)
    t = _EMAIL.sub("[EMAIL]", t)
    t = _AADHAAR.sub("[ID]", t)
    # phone numbers: only redact long digit groups that are not obviously decimal lab values
    t = re.sub(r"(?<![\d.])(?:\+?91[ -]?)?[6-9]\d{4}[ -]?\d{5}(?![\d.])", "[PHONE]", t)
    for name in known_names or []:
        for token in {name.strip(), *[p for p in name.split() if len(p) >= 3]}:
            if token:
                t = re.sub(re.escape(token), "[PATIENT]", t, flags=re.I)
    return t
