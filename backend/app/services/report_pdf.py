"""
Printable lab report (A4 PDF): letterhead, patient block, results with flags, calculated values, approval + signature,
and a QR code that opens the public verification page. Drawn with PyMuPDF, so no extra system packages are needed.
"""
import hashlib
import hmac
import io
from datetime import datetime

import fitz  # PyMuPDF
import segno

from app.core.config import settings

PAGE_W, PAGE_H, MARGIN = 595, 842, 42
INK, MUTED, LINE = (0.07, 0.11, 0.15), (0.36, 0.43, 0.48), (0.82, 0.86, 0.88)
RED, AMBER, GREEN = (0.78, 0.18, 0.12), (0.72, 0.45, 0.02), (0.15, 0.58, 0.38)
FLAG_MARK = {"low": "L", "high": "H", "critical_low": "L*", "critical_high": "H*", "implausible": "?", "normal": ""}


def verify_code(order_id, version: int) -> str:
    """Anyone holding the printed report can check it; nobody can guess a code for another report."""
    return hmac.new(settings.JWT_SECRET_KEY.encode(), f"verify:{order_id}:{version}".encode(), hashlib.sha256).hexdigest()[:20]


def verify_url(order_id, version: int) -> str:
    return f"{settings.PUBLIC_BASE_URL.rstrip('/')}/verify/{order_id}/{verify_code(order_id, version)}"


def _qr_png(url: str) -> bytes:
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="png", scale=4, border=1)
    return buf.getvalue()


def _fmt(v) -> str:
    f = float(v)
    return str(int(f)) if f.is_integer() else f"{f:g}"


def build_report_pdf(*, org: dict, patient: dict, order: dict, results: list[dict], calculated: list[dict], explanation: dict | None,
                     approved_by: str | None, signature_png: bytes | None, draft: bool = False) -> bytes:
    doc = fitz.open()
    state = {"page": None, "y": 0.0}

    def new_page(first: bool):
        page = doc.new_page(width=PAGE_W, height=PAGE_H)
        state["page"] = page
        y = MARGIN
        if first:
            page.insert_text((MARGIN, y + 16), org["name"], fontsize=17, fontname="hebo", color=INK)
            y += 30
            for line in filter(None, [org.get("address"), " | ".join(x for x in (org.get("phone"), org.get("email")) if x), org.get("accreditation")]):
                page.insert_text((MARGIN, y + 8), str(line)[:110], fontsize=8.5, fontname="helv", color=MUTED)
                y += 12
            y += 6
        else:
            page.insert_text((MARGIN, y + 10), f"{org['name']}  -  Report {order['accession_no']} (continued)", fontsize=9, fontname="helv", color=MUTED)
            y += 22
        page.draw_line((MARGIN, y), (PAGE_W - MARGIN, y), color=LINE, width=0.8)
        state["y"] = y + 14
        if draft:
            page.insert_text((70, 520), "DRAFT - NOT FOR PATIENT USE", fontsize=44, fontname="hebo", color=(0.9, 0.82, 0.82), rotate=0, fill_opacity=0.6)
        return page

    page = new_page(True)
    y = state["y"]
    title = "LABORATORY REPORT" if order["version"] == 1 else f"AMENDED LABORATORY REPORT (version {order['version']})"
    page.insert_text((MARGIN, y + 12), title, fontsize=13, fontname="hebo", color=RED if order["version"] > 1 else INK)
    y += 24
    if order["version"] > 1 and order.get("amend_reason"):
        page.insert_textbox(fitz.Rect(MARGIN, y, PAGE_W - MARGIN, y + 28), f"Reason for correction: {order['amend_reason']}", fontsize=9, fontname="helv", color=RED)
        y += 30

    # patient block (two columns)
    rows = [("Patient", patient["name"]), ("Age / Sex", patient["age_sex"]), ("Patient ID", patient["code"]),
            ("Accession no.", order["accession_no"]), ("Collected", order["collected"]), ("Reported", order["reported"])]
    if order.get("referring_doctor"):
        rows.append(("Referred by", order["referring_doctor"]))
    box_h = 16 * ((len(rows) + 1) // 2) + 10
    page.draw_rect(fitz.Rect(MARGIN, y, PAGE_W - MARGIN, y + box_h), color=LINE, width=0.8)
    for i, (k, v) in enumerate(rows):
        cx = MARGIN + 10 + (i % 2) * 260
        cy = y + 16 + (i // 2) * 16
        page.insert_text((cx, cy), k, fontsize=8, fontname="helv", color=MUTED)
        page.insert_text((cx + 70, cy), str(v)[:34], fontsize=9.5, fontname="hebo", color=INK)
    y += box_h + 16

    def header(pg, yy):
        for x, label in ((MARGIN, "TEST"), (240, "RESULT"), (310, "UNIT"), (370, "REFERENCE RANGE"), (505, "FLAG")):
            pg.insert_text((x, yy), label, fontsize=7.5, fontname="hebo", color=MUTED)
        pg.draw_line((MARGIN, yy + 5), (PAGE_W - MARGIN, yy + 5), color=LINE, width=0.8)
        return yy + 19

    y = header(page, y)
    for r in results:
        if y > PAGE_H - 210:
            page = new_page(False)
            y = header(page, state["y"])
        mark = FLAG_MARK.get(r["flag"], "")
        colour = RED if r["flag"].startswith("critical") or r["flag"] == "implausible" else AMBER if mark else INK
        bold = "hebo" if mark else "helv"
        page.insert_text((MARGIN, y), r["name"][:34], fontsize=9.5, fontname="helv", color=INK)
        page.insert_text((240, y), _fmt(r["value"]), fontsize=9.5, fontname=bold, color=colour)
        page.insert_text((310, y), str(r["unit"])[:10], fontsize=8.5, fontname="helv", color=MUTED)
        page.insert_text((370, y), str(r["ref_text"])[:26], fontsize=8.5, fontname="helv", color=MUTED)
        if mark:
            page.insert_text((505, y), mark, fontsize=9.5, fontname="hebo", color=colour)
        y += 16
    page.insert_text((MARGIN, y + 6), "H = above range, L = below range, * = critical value. Reference ranges are those used by this laboratory.", fontsize=7.5, fontname="helv", color=MUTED)
    y += 24

    if calculated:
        if y > PAGE_H - 230:
            page = new_page(False); y = state["y"]
        page.insert_text((MARGIN, y), "Calculated values", fontsize=9.5, fontname="hebo", color=INK); y += 14
        for c in calculated:
            text = f"{c['name']}: {c['value']} {c.get('unit') or ''}" + (f"  -  {c['interpretation']}" if c.get("interpretation") else "")
            page.insert_textbox(fitz.Rect(MARGIN, y - 8, PAGE_W - MARGIN, y + 24), text[:230], fontsize=8.5, fontname="helv", color=INK)
            y += 14 if len(text) < 105 else 26
        y += 6

    if explanation and explanation.get("language", "en") == "en" and explanation.get("summary"):
        if y > PAGE_H - 250:
            page = new_page(False); y = state["y"]
        page.insert_text((MARGIN, y), "Comments", fontsize=9.5, fontname="hebo", color=INK); y += 6
        text = explanation["summary"] + (("\n\n" + explanation["when_to_seek_care"]) if explanation.get("when_to_seek_care") else "")
        rect = fitz.Rect(MARGIN, y, PAGE_W - MARGIN, y + 96)
        page.insert_textbox(rect, text, fontsize=8.5, fontname="helv", color=INK)
        y += 100
    elif explanation and explanation.get("language") == "hi":
        page.insert_text((MARGIN, y), "A plain-language explanation in Hindi is available in the patient app.", fontsize=8.5, fontname="helv", color=MUTED); y += 18

    # approval block, signature and QR: always on the last page
    base = PAGE_H - 150
    if y > base - 10:
        page = new_page(False)
    page.draw_line((MARGIN, base), (PAGE_W - MARGIN, base), color=LINE, width=0.8)
    if signature_png:
        try:
            page.insert_image(fitz.Rect(MARGIN, base + 10, MARGIN + 120, base + 54), stream=signature_png, keep_proportion=True)
        except Exception:
            pass
    signatory = org.get("signatory_name") or approved_by or "Authorised signatory"
    page.insert_text((MARGIN, base + 66), signatory[:60], fontsize=10, fontname="hebo", color=INK)
    if org.get("signatory_title"):
        page.insert_text((MARGIN, base + 79), org["signatory_title"][:70], fontsize=8.5, fontname="helv", color=MUTED)
    released = f"Released by {approved_by}. " if approved_by and approved_by != signatory else ""
    page.insert_text((MARGIN, base + 96), (released + "Verified and approved by the laboratory before release.")[:110], fontsize=7.5, fontname="helv", color=MUTED)
    url = verify_url(order["id"], order["version"])
    page.insert_image(fitz.Rect(PAGE_W - MARGIN - 82, base + 8, PAGE_W - MARGIN, base + 90), stream=_qr_png(url))
    page.insert_text((PAGE_W - MARGIN - 100, base + 102), "Scan to verify this report", fontsize=7, fontname="helv", color=MUTED)
    page.insert_text((MARGIN, PAGE_H - 36), (org.get("report_footer") or "This is an electronically generated report. Please correlate clinically.")[:140], fontsize=7.5, fontname="helv", color=MUTED)

    n = doc.page_count
    for i, pg in enumerate(doc):
        pg.insert_text((PAGE_W - MARGIN - 60, PAGE_H - 22), f"Page {i + 1} of {n}", fontsize=7.5, fontname="helv", color=MUTED)
        pg.insert_text((MARGIN, PAGE_H - 22), f"Report {order['accession_no']}  v{order['version']}  printed {datetime.utcnow().strftime('%d %b %Y %H:%M')} UTC", fontsize=7.5, fontname="helv", color=MUTED)
    out = doc.tobytes()
    doc.close()
    return out
