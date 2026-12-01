"""
Parsers for what lab analysers send: HL7 v2 (ORU^R01) and ASTM E1394 (CLSI LIS2-A2).
They only EXTRACT: sample number, test code, numeric value and unit. They never decide normal or abnormal, and they ignore any
flags and any patient name or ID the analyser includes. Patient identity comes from the sample barcode matched to an order here.
"""
import re
from dataclasses import dataclass, field

MAX_RESULTS = 300
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_NUM = re.compile(r"^[+-]?\d+(?:\.\d+)?$")


@dataclass
class ParsedResult:
    code: str
    name: str
    value: float
    unit: str | None


@dataclass
class ParsedReport:
    protocol: str
    accession_no: str | None = None
    results: list[ParsedResult] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)       # [{code, reason}] things we saw but did not take
    errors: list[str] = field(default_factory=list)


def _number(text: str) -> float | None:
    t = (text or "").strip().replace(",", ".")
    return float(t) if _NUM.match(t) else None


def parse_hl7(raw: str) -> ParsedReport:
    out = ParsedReport(protocol="hl7")
    text = raw.replace("\x0b", "").replace("\x1c", "").replace("\r\n", "\r").replace("\n", "\r")
    segments = [s for s in text.split("\r") if s.strip()]
    if not segments or not segments[0].startswith("MSH") or len(segments[0]) < 8:
        out.errors.append("Not an HL7 message (it must start with an MSH segment).")
        return out
    fs = segments[0][3]
    comp = segments[0][4] if len(segments[0]) > 4 else "^"
    msh = segments[0].split(fs)
    mtype = msh[8] if len(msh) > 8 else ""
    if not mtype.upper().startswith("ORU"):
        out.errors.append(f"Only result messages (ORU) are accepted, not '{mtype.split(comp)[0] or 'unknown'}'.")
        return out
    accessions: list[str] = []
    for seg in segments[1:]:
        parts = seg.split(fs)
        name = parts[0]
        if name == "OBR":
            for idx in (3, 2):                                       # filler order number, then placer order number
                if len(parts) > idx and parts[idx].strip():
                    accessions.append(parts[idx].split(comp)[0].strip())
                    break
        elif name == "SPM" and len(parts) > 2 and parts[2].strip():
            accessions.append(parts[2].split(comp)[0].strip())
        elif name == "OBX":
            if len(out.results) + len(out.skipped) >= MAX_RESULTS:
                out.errors.append("Too many results in one message.")
                break
            get = lambda i: parts[i] if len(parts) > i else ""
            ident = get(3).split(comp)
            code = (ident[0] or (ident[1] if len(ident) > 1 else "")).strip()
            label = (ident[1] if len(ident) > 1 else ident[0]).strip()
            status = get(11).strip().upper()
            vtype = get(2).strip().upper()
            if not code:
                out.skipped.append({"code": "", "reason": "no test code"})
            elif status not in ("", "F", "C"):
                out.skipped.append({"code": code, "reason": f"result status '{status}' (only final or corrected results are taken)"})
            else:
                raw_val = get(5)
                if vtype == "SN":                                    # structured numeric: only an exact value ("=^7.5") is taken
                    sn = raw_val.split(comp)
                    raw_val = sn[1] if len(sn) > 1 and sn[0] in ("", "=") else ""
                v = _number(raw_val)
                if v is None:
                    out.skipped.append({"code": code, "reason": "not a plain number"})
                else:
                    out.results.append(ParsedResult(code=code, name=label, value=v, unit=(get(6).split(comp)[0].strip() or None)))
    uniq = {a for a in accessions if a}
    if len(uniq) > 1:
        out.errors.append("The message holds more than one sample number. Send each sample as its own message.")
    elif uniq:
        out.accession_no = next(iter(uniq))
    return out


def clean_astm(raw: str) -> list[str]:
    """Accepts records as the bridge delivers them, and also tolerates leftover framing characters and frame numbers."""
    text = raw.replace("\r\n", "\r").replace("\n", "\r")
    text = re.sub(r"\x02\d?", "", text)                              # STX and frame number
    text = re.sub(r"[\x03\x17][0-9A-Fa-f]{2}", "", text)             # ETX/ETB and checksum
    text = _CTRL.sub("", text)
    recs = [r.strip("\x00 ") for r in text.split("\r") if r.strip("\x00 ")]
    return [re.sub(r"^\d(?=[HPORCLMQS]\|)", "", r) for r in recs]    # a stray leading frame digit


def parse_astm(raw: str) -> ParsedReport:
    out = ParsedReport(protocol="astm")
    recs = clean_astm(raw)
    if not recs or not recs[0].startswith("H") or len(recs[0]) < 5:
        out.errors.append("Not an ASTM message (it must start with an H record).")
        return out
    fs, comp = recs[0][1], recs[0][3]
    accessions: list[str] = []
    for rec in recs[1:]:
        parts = rec.split(fs)
        kind = parts[0][:1].upper()
        get = lambda i: parts[i] if len(parts) > i else ""
        if kind == "O":
            sid = get(2).split(comp)[0].strip() or get(3).split(comp)[0].strip()
            if sid:
                accessions.append(sid)
        elif kind == "R":
            if len(out.results) + len(out.skipped) >= MAX_RESULTS:
                out.errors.append("Too many results in one message.")
                break
            tid = get(2).split(comp)
            code = next((c.strip() for c in (tid[3:4] + tid[0:3] + tid[4:]) if c.strip()), "")
            status = get(8).strip().upper()
            if not code:
                out.skipped.append({"code": "", "reason": "no test code"})
            elif status not in ("", "F", "C"):
                out.skipped.append({"code": code, "reason": f"result status '{status}' (only final or corrected results are taken)"})
            else:
                v = _number(get(3))
                if v is None:
                    out.skipped.append({"code": code, "reason": "not a plain number"})
                else:
                    out.results.append(ParsedResult(code=code, name=code, value=v, unit=(get(4).split(comp)[0].strip() or None)))
    uniq = set(accessions)
    if len(uniq) > 1:
        out.errors.append("The message holds more than one sample number. Send each sample as its own message.")
    elif uniq:
        out.accession_no = next(iter(uniq))
    return out


def parse(protocol: str, raw: str) -> ParsedReport:
    return parse_hl7(raw) if protocol == "hl7" else parse_astm(raw)


def redact(protocol: str, raw: str) -> str:
    """What we store for troubleshooting: the same message without patient segments (PID/PV1 in HL7, P records in ASTM)."""
    if protocol == "hl7":
        text = raw.replace("\x0b", "").replace("\x1c", "").replace("\r\n", "\r").replace("\n", "\r")
        keep = [s for s in text.split("\r") if s.strip() and not s.startswith(("PID", "PV1", "NK1", "IN1", "GT1"))]
        return "\n".join(keep)
    return "\n".join(r for r in clean_astm(raw) if not r.startswith("P"))
