"""Invoice and payment-receipt PDFs (A4), with the lab's letterhead. Drawn with PyMuPDF like the lab report."""
from datetime import datetime
from decimal import Decimal

import fitz

from app.services.billing_service import money, words_rupees

W, H, M = 595, 842, 42
INK, MUTED, LINE, RED, GREEN = (0.07, 0.11, 0.15), (0.36, 0.43, 0.48), (0.82, 0.86, 0.88), (0.78, 0.18, 0.12), (0.15, 0.58, 0.38)


def _right(page, x_right: float, y: float, text: str, size=9.5, font="helv", color=INK):
    page.insert_text((x_right - fitz.get_text_length(text, fontname=font, fontsize=size), y), text, fontsize=size, fontname=font, color=color)


def _rs(v) -> str:
    return f"{money(v):,.2f}"


def _letterhead(page, org: dict) -> float:
    y = M
    page.insert_text((M, y + 16), org["name"], fontsize=17, fontname="hebo", color=INK)
    y += 30
    for line in filter(None, [org.get("address"), " | ".join(x for x in (org.get("phone"), org.get("email")) if x), org.get("tax_registration")]):
        page.insert_text((M, y + 8), str(line)[:110], fontsize=8.5, fontname="helv", color=MUTED)
        y += 12
    y += 6
    page.draw_line((M, y), (W - M, y), color=LINE, width=0.8)
    return y + 16


def _footer(doc, org: dict, label: str):
    n = doc.page_count
    for i, pg in enumerate(doc):
        pg.insert_text((M, H - 36), (org.get("invoice_footer") or "This is a computer-generated document.")[:140], fontsize=7.5, fontname="helv", color=MUTED)
        pg.insert_text((M, H - 22), f"{label}  printed {datetime.utcnow().strftime('%d %b %Y %H:%M')} UTC", fontsize=7.5, fontname="helv", color=MUTED)
        pg.insert_text((W - M - 60, H - 22), f"Page {i + 1} of {n}", fontsize=7.5, fontname="helv", color=MUTED)


def build_invoice_pdf(*, org: dict, patient: dict, invoice: dict, payments: list[dict], paid: Decimal, balance: Decimal) -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=W, height=H)
    y = _letterhead(page, org)
    void = invoice["status"] == "void"
    page.insert_text((M, y + 12), "INVOICE (VOID)" if void else "INVOICE", fontsize=13, fontname="hebo", color=RED if void else INK)
    y += 26
    for i, (k, v) in enumerate([("Invoice no.", invoice["invoice_no"]), ("Date", invoice["date"]), ("Patient", patient["name"]), ("Patient ID", patient["code"])]):
        cx, cy = M + (i % 2) * 270, y + (i // 2) * 15
        page.insert_text((cx, cy), k, fontsize=8, fontname="helv", color=MUTED)
        page.insert_text((cx + 70, cy), str(v)[:34], fontsize=9.5, fontname="hebo", color=INK)
    y += 44
    page.draw_line((M, y), (W - M, y), color=LINE, width=0.8)
    page.insert_text((M, y + 14), "#", fontsize=7.5, fontname="hebo", color=MUTED)
    page.insert_text((M + 24, y + 14), "DESCRIPTION", fontsize=7.5, fontname="hebo", color=MUTED)
    _right(page, W - M, y + 14, "AMOUNT (Rs)", 7.5, "hebo", MUTED)
    y += 30
    for n, l in enumerate(invoice["lines"], 1):
        if y > H - 260:
            page = doc.new_page(width=W, height=H)
            y = M + 10
        page.insert_text((M, y), str(n), fontsize=9.5, fontname="helv", color=MUTED)
        page.insert_text((M + 24, y), l["description"][:70], fontsize=9.5, fontname="helv", color=INK)
        _right(page, W - M, y, _rs(l["amount"]))
        y += 16
    page.draw_line((M, y - 6), (W - M, y - 6), color=LINE, width=0.8)
    y += 8
    rows = [("Subtotal", _rs(invoice["subtotal"]))]
    if Decimal(invoice["discount"]) > 0:
        rows.append((f"Discount ({invoice['discount_reason']})"[:48], "-" + _rs(invoice["discount"])))
    if Decimal(invoice["tax_amount"]) > 0:
        rows.append((f"{invoice.get('tax_label') or 'Tax'} @ {Decimal(invoice['tax_pct']).normalize():f}%", _rs(invoice["tax_amount"])))
    for k, v in rows:
        _right(page, W - M - 110, y, k, 9.5, "helv", MUTED)
        _right(page, W - M, y, v)
        y += 15
    _right(page, W - M - 110, y + 4, "TOTAL", 11, "hebo")
    _right(page, W - M, y + 4, _rs(invoice["total"]), 11, "hebo")
    y += 30
    if payments:
        page.insert_text((M, y), "Payments received", fontsize=9.5, fontname="hebo", color=INK)
        y += 14
        for p in payments:
            sign = "-" if p["kind"] == "refund" else ""
            page.insert_text((M, y), f"{p['date']}  {'Refund' if p['kind'] == 'refund' else 'Payment'}  {p['method'].upper()}  {p.get('reference') or ''}"[:80], fontsize=8.5, fontname="helv", color=MUTED)
            _right(page, W - M, y, sign + _rs(p["amount"]), 9)
            y += 13
        y += 6
    if void:
        page.insert_text((140, 520), "VOID", fontsize=110, fontname="hebo", color=(0.95, 0.85, 0.85))
        page.insert_text((M, y + 12), f"Void: {invoice.get('void_reason') or ''}"[:100], fontsize=9, fontname="helv", color=RED)
    elif balance <= 0:
        page.insert_text((M, y + 14), "PAID IN FULL", fontsize=14, fontname="hebo", color=GREEN)
    else:
        page.insert_text((M, y + 14), f"Balance due: Rs {_rs(balance)}", fontsize=12, fontname="hebo", color=RED)
    if invoice.get("notes"):
        page.insert_textbox(fitz.Rect(M, y + 28, W - M, y + 70), str(invoice["notes"])[:300], fontsize=8.5, fontname="helv", color=MUTED)
    _footer(doc, org, f"Invoice {invoice['invoice_no']}")
    out = doc.tobytes()
    doc.close()
    return out


def build_receipt_pdf(*, org: dict, patient: dict, invoice_no: str, payment: dict, serial: int, received_by: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=W, height=H)
    y = _letterhead(page, org)
    refund = payment["kind"] == "refund"
    page.insert_text((M, y + 12), "REFUND RECEIPT" if refund else "PAYMENT RECEIPT", fontsize=13, fontname="hebo", color=RED if refund else INK)
    y += 34
    rows = [("Receipt no.", f"R-{invoice_no}-{serial}"), ("Invoice no.", invoice_no), ("Date", payment["date"]), ("Patient", patient["name"]),
            ("Method", payment["method"].upper() + (f"  ref {payment['reference']}" if payment.get("reference") else "")), ("Received by", received_by)]
    for k, v in rows:
        page.insert_text((M, y), k, fontsize=8.5, fontname="helv", color=MUTED)
        page.insert_text((M + 90, y), str(v)[:60], fontsize=10, fontname="hebo", color=INK)
        y += 18
    y += 10
    page.draw_rect(fitz.Rect(M, y, W - M, y + 60), color=LINE, width=0.8)
    page.insert_text((M + 14, y + 24), "Amount", fontsize=9, fontname="helv", color=MUTED)
    _right(page, W - M - 14, y + 26, "Rs " + _rs(payment["amount"]), 16, "hebo", RED if refund else INK)
    page.insert_textbox(fitz.Rect(M + 14, y + 34, W - M - 14, y + 58), words_rupees(Decimal(str(payment["amount"]))), fontsize=9, fontname="helv", color=MUTED)
    if payment.get("reason"):
        page.insert_text((M, y + 82), f"Reason: {payment['reason']}"[:100], fontsize=9, fontname="helv", color=MUTED)
    _footer(doc, org, f"Receipt R-{invoice_no}-{serial}")
    out = doc.tobytes()
    doc.close()
    return out
