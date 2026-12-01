"""Billing: price list, invoices, payments (including double-click and simultaneous payments), refunds, void, tax, PDFs, access."""
import re
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import fitz

from app.services.billing_service import financial_year, words_rupees
from tests.conftest import PW, _email, hdr, login

API = "/api/v1"


def _text(pdf: bytes) -> str:
    return "\n".join(p.get_text() for p in fitz.open(stream=pdf, filetype="pdf"))


def _prices(client, admin, items):
    r = client.put(f"{API}/admin/prices", json={"items": items}, headers=admin)
    assert r.status_code == 200, r.text


def _lab(client, staff, patient, panels):
    r = client.post(f"{API}/lab/orders", json={"patient_id": patient["id"], "panels": panels}, headers=staff["reception"])
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _scan(client, staff, patient, modality="xray", part="chest"):
    r = client.post(f"{API}/imaging/studies", json={"patient_id": patient["id"], "modality": modality, "body_part": part}, headers=staff["reception"])
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _invoice(client, staff, patient, **body):
    return client.post(f"{API}/billing/invoices", json={"patient_id": patient["id"], **body}, headers=staff["reception"])


def _standard_prices(client, admin):
    _prices(client, admin, [{"kind": "panel", "code": "CBC", "price": "300.00"}, {"kind": "test", "code": "CREAT", "price": "100"}, {"kind": "test", "code": "UREA", "price": "80"},
                            {"kind": "test", "code": "UA", "price": "70"}, {"kind": "imaging", "code": "xray:chest", "price": "250"}])


def test_amount_in_words_and_financial_year():
    from datetime import date
    assert words_rupees(Decimal("1250")) == "Rupees One Thousand Two Hundred and Fifty Only"
    assert words_rupees(Decimal("100000")) == "Rupees One Lakh Only"
    assert words_rupees(Decimal("12345.67")) == "Rupees Twelve Thousand Three Hundred and Forty Five and Sixty Seven Paise Only"
    assert words_rupees(Decimal("10000000")) == "Rupees One Crore Only" and words_rupees(Decimal("0")) == "Rupees Zero Only"
    assert financial_year(date(2026, 6, 1)) == "2627" and financial_year(date(2027, 3, 31)) == "2627" and financial_year(date(2027, 4, 1)) == "2728"


def test_price_list_is_validated_and_admin_only(client, admin, staff):
    d = client.get(f"{API}/admin/prices", headers=admin).json()
    assert len(d["imaging"]) == 28 and any(p["code"] == "CBC" for p in d["panels"])
    assert client.put(f"{API}/admin/prices", json={"items": [{"kind": "panel", "code": "NOPE", "price": "1"}]}, headers=admin).status_code == 422
    assert client.put(f"{API}/admin/prices", json={"items": [{"kind": "test", "code": "HGB", "price": "-5"}]}, headers=admin).status_code == 422
    assert client.put(f"{API}/admin/prices", json={"items": [{"kind": "test", "code": "HGB", "price": "1.234"}]}, headers=admin).status_code == 422     # at most paise
    assert client.put(f"{API}/admin/prices", json={"items": [{"kind": "test", "code": "HGB", "price": "1000001"}]}, headers=admin).status_code == 422
    assert client.put(f"{API}/admin/prices", json={"items": [{"kind": "test", "code": "HGB", "price": "10"}]}, headers=staff["reception"]).status_code == 403
    _prices(client, admin, [{"kind": "test", "code": "HGB", "price": "120.50"}])
    assert next(t for p in client.get(f"{API}/admin/prices", headers=admin).json()["panels"] for t in p["tests"] if t["code"] == "HGB")["price"] == "120.50"
    _prices(client, admin, [{"kind": "test", "code": "HGB", "price": None}])                        # null removes it
    assert next(t for p in client.get(f"{API}/admin/prices", headers=admin).json()["panels"] for t in p["tests"] if t["code"] == "HGB")["price"] is None


def test_invoice_totals_numbering_and_double_billing(client, admin, staff, patient):
    _standard_prices(client, admin)
    cbc, kft, scan = _lab(client, staff, patient, ["CBC"]), _lab(client, staff, patient, ["KFT"]), _scan(client, staff, patient)
    un = client.get(f"{API}/billing/unbilled/{patient['id']}", headers=staff["reception"]).json()
    assert {o["id"] for o in un["lab_orders"]} >= {cbc, kft} and {s["id"] for s in un["studies"]} >= {scan}

    r = _invoice(client, staff, patient, lab_order_ids=[cbc, kft], study_ids=[scan], extra_lines=[{"description": "Home collection", "amount": "100"}], discount="50", discount_reason="Senior citizen")
    assert r.status_code == 201, r.text
    inv = r.json()
    assert re.fullmatch(r"INV-\d{4}-\d{6}", inv["invoice_no"]) and inv["invoice_no"].split("-")[1] == financial_year(__import__("datetime").date.today())
    assert (inv["subtotal"], inv["discount"], inv["total"], inv["balance"], inv["status"]) == ("900.00", "50.00", "850.00", "850.00", "unpaid")
    assert [l["amount"] for l in inv["lines"]] == ["300.00", "250.00", "250.00", "100.00"]
    assert _invoice(client, staff, patient, lab_order_ids=[cbc]).status_code == 409                    # already on an invoice
    assert _invoice(client, staff, patient, study_ids=[scan]).status_code == 409

    # nothing is invented: an unpriced order needs a deliberate confirmation
    lft = _lab(client, staff, patient, ["LFT"])
    blocked = _invoice(client, staff, patient, lab_order_ids=[lft])
    assert blocked.status_code == 422 and "No price is set" in blocked.json()["detail"]
    ok = _invoice(client, staff, patient, lab_order_ids=[lft], confirm_unpriced=True)
    assert ok.status_code == 201 and ok.json()["total"] == "0.00" and ok.json()["status"] == "paid"        # a free invoice owes nothing
    assert int(ok.json()["invoice_no"].split("-")[2]) == int(inv["invoice_no"].split("-")[2]) + 1             # numbers run on without gaps

    other = _lab(client, staff, patient, ["CBC"])
    assert _invoice(client, staff, patient, lab_order_ids=[other], discount="500", discount_reason="x").status_code == 422     # more than the bill
    assert _invoice(client, staff, patient, lab_order_ids=[other], discount="10").status_code == 422                          # no reason
    assert _invoice(client, staff, patient).status_code == 422                                                                  # nothing to bill
    assert _invoice(client, staff, patient, lab_order_ids=[other], extra_lines=[{"description": "x", "amount": "-1"}]).status_code == 422
    # a failed invoice must not consume an invoice number or mark the order as billed
    good = _invoice(client, staff, patient, lab_order_ids=[other])
    assert good.status_code == 201 and int(good.json()["invoice_no"].split("-")[2]) == int(ok.json()["invoice_no"].split("-")[2]) + 1

    for who in ("lab_tech", "nurse", "radiology_tech"):
        assert client.post(f"{API}/billing/invoices", json={"patient_id": patient["id"], "lab_order_ids": [other]}, headers=staff[who]).status_code == 403
        assert client.get(f"{API}/billing/invoices", headers=staff[who]).status_code == 403
    assert client.post(f"{API}/billing/invoices", json={"patient_id": patient["id"], "lab_order_ids": [other]}, headers=patient["h"]).status_code == 403


def test_payments_partial_overpay_double_click_and_simultaneous(client, admin, staff, patient):
    _standard_prices(client, admin)
    inv = _invoice(client, staff, patient, lab_order_ids=[_lab(client, staff, patient, ["CBC"]), _lab(client, staff, patient, ["KFT"])]).json()      # 300 + 250
    pay = f"{API}/billing/invoices/{inv['id']}/payments"
    assert client.post(pay, json={"amount": "0", "method": "cash"}, headers=staff["reception"]).status_code == 422
    assert client.post(pay, json={"amount": "10", "method": "bitcoin"}, headers=staff["reception"]).status_code == 422
    assert client.post(pay, json={"amount": "10.005", "method": "cash"}, headers=staff["reception"]).status_code == 422
    assert client.post(pay, json={"amount": "551", "method": "cash"}, headers=staff["reception"]).status_code == 422                       # more than owed
    first = client.post(pay, json={"amount": "200", "method": "upi", "reference": "UPI-123456", "idempotency_key": "key-aaaa-0001"}, headers=staff["reception"])
    assert first.status_code == 201 and first.json()["status"] == "partial" and first.json()["balance"] == "350.00"
    again = client.post(pay, json={"amount": "200", "method": "upi", "reference": "UPI-123456", "idempotency_key": "key-aaaa-0001"}, headers=staff["reception"])
    assert again.status_code == 200 and again.json()["paid"] == "200.00" and len(again.json()["payments"]) == 1                              # the double click took nothing

    # two people take the last 350 at the same moment: only one can succeed
    body = lambda k: {"amount": "350", "method": "cash", "idempotency_key": k}
    with ThreadPoolExecutor(2) as ex:
        a, b = ex.map(lambda k: client.post(pay, json=body(k), headers=staff["reception"]).status_code, ["key-race-0001", "key-race-0002"])
    assert sorted([a, b]) == [201, 422]
    final = client.get(f"{API}/billing/invoices/{inv['id']}", headers=staff["reception"]).json()
    assert final["paid"] == "550.00" and final["balance"] == "0.00" and final["status"] == "paid" and len(final["payments"]) == 2
    assert client.post(pay, json={"amount": "1", "method": "cash"}, headers=staff["reception"]).status_code == 422                            # nothing left to pay

    pdf = client.get(f"{API}/billing/invoices/{inv['id']}/invoice.pdf", headers=staff["reception"])
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-" and pdf.headers["cache-control"] == "no-store"
    t = _text(pdf.content)
    assert inv["invoice_no"] in t and "550.00" in t and "PAID IN FULL" in t and "UPI" in t
    rc = client.get(f"{API}/billing/payments/{final['payments'][0]['id']}/receipt.pdf", headers=staff["reception"])
    rt = _text(rc.content)
    assert "PAYMENT RECEIPT" in rt and f"R-{inv['invoice_no']}-1" in rt and "Rupees Two Hundred Only" in rt


def test_refund_void_and_rebilling(client, admin, staff, patient):
    _standard_prices(client, admin)
    order = _lab(client, staff, patient, ["CBC"])
    inv = _invoice(client, staff, patient, lab_order_ids=[order]).json()
    pay, ref, vd = (f"{API}/billing/invoices/{inv['id']}/{x}" for x in ("payments", "refunds", "void"))
    assert client.post(pay, json={"amount": "300", "method": "cash"}, headers=staff["reception"]).status_code == 201
    assert client.post(ref, json={"amount": "100", "method": "cash", "reason": "Test cancelled"}, headers=staff["reception"]).status_code == 403    # money out is for administrators
    assert client.post(ref, json={"amount": "400", "method": "cash", "reason": "too much"}, headers=admin).status_code == 422
    assert client.post(ref, json={"amount": "100", "method": "cash", "reason": "no"}, headers=admin).status_code == 422                         # a reason is required
    assert client.post(vd, json={"reason": "Wrong patient billed"}, headers=staff["reception"]).status_code == 403
    assert client.post(vd, json={"reason": "Wrong patient billed"}, headers=admin).status_code == 409                                          # money was received
    r = client.post(ref, json={"amount": "100", "method": "cash", "reason": "Test cancelled"}, headers=admin)
    assert r.status_code == 201 and r.json()["paid"] == "200.00" and r.json()["balance"] == "100.00" and r.json()["status"] == "partial"
    assert "REFUND RECEIPT" in _text(client.get(f"{API}/billing/payments/{[p for p in r.json()['payments'] if p['kind'] == 'refund'][0]['id']}/receipt.pdf", headers=admin).content)
    assert client.post(ref, json={"amount": "200", "method": "cash", "reason": "Refund the rest"}, headers=admin).status_code == 201
    v = client.post(vd, json={"reason": "Wrong patient billed"}, headers=admin)
    assert v.status_code == 200 and v.json()["status"] == "void" and v.json()["balance"] == "0.00"
    assert client.post(vd, json={"reason": "Wrong patient billed"}, headers=admin).status_code == 409
    assert client.post(pay, json={"amount": "10", "method": "cash"}, headers=staff["reception"]).status_code == 409                            # void invoices take no money
    assert "VOID" in _text(client.get(f"{API}/billing/invoices/{inv['id']}/invoice.pdf", headers=admin).content)
    assert order in [o["id"] for o in client.get(f"{API}/billing/unbilled/{patient['id']}", headers=staff["reception"]).json()["lab_orders"]]     # can be billed again
    assert _invoice(client, staff, patient, lab_order_ids=[order]).status_code == 201


def test_tax_is_applied_and_rounded_to_paise(client, admin, staff, patient):
    assert client.patch(f"{API}/org", json={"tax_pct": "29"}, headers=admin).status_code == 422
    assert client.patch(f"{API}/org", json={"tax_pct": "5", "tax_label": "GST", "tax_registration": "GSTIN 27AAAAA0000A1Z5", "invoice_footer": "Thank you"}, headers=admin).status_code == 200
    try:
        inv = _invoice(client, staff, patient, extra_lines=[{"description": "Special test", "amount": "99.50"}]).json()
        assert (inv["tax_amount"], inv["total"]) == ("4.98", "104.48")                              # 4.975 rounds half up
        t = _text(client.get(f"{API}/billing/invoices/{inv['id']}/invoice.pdf", headers=admin).content)
        assert "GST @ 5%" in t and "GSTIN 27AAAAA0000A1Z5" in t and "Thank you" in t
        old = client.get(f"{API}/billing/invoices/{inv['id']}", headers=admin).json()
        client.patch(f"{API}/org", json={"tax_pct": "0"}, headers=admin)
        assert client.get(f"{API}/billing/invoices/{inv['id']}", headers=admin).json()["total"] == old["total"]      # past invoices never change
    finally:
        client.patch(f"{API}/org", json={"tax_pct": "0"}, headers=admin)


def test_patients_see_only_their_own_invoices_and_labs_are_isolated(client, admin, staff, patient):
    _standard_prices(client, admin)
    inv = _invoice(client, staff, patient, lab_order_ids=[_lab(client, staff, patient, ["CBC"])]).json()
    mine = client.get(f"{API}/patients/{patient['id']}/invoices", headers=patient["h"])
    assert mine.status_code == 200 and inv["id"] in [i["id"] for i in mine.json()]
    assert client.get(f"{API}/billing/invoices/{inv['id']}", headers=patient["h"]).status_code == 200
    assert client.get(f"{API}/billing/invoices/{inv['id']}/invoice.pdf", headers=patient["h"]).status_code == 200
    assert client.get(f"{API}/billing/invoices", headers=patient["h"]).status_code == 403                    # the list of everyone's bills is staff only
    assert client.post(f"{API}/billing/invoices/{inv['id']}/payments", json={"amount": "10", "method": "cash"}, headers=patient["h"]).status_code == 403

    other_email = _email("other")
    client.post(f"{API}/auth/register", json={"email": other_email, "password": PW, "full_name": "Other Person", "lab": "default"})
    oh = hdr(login(client, other_email))
    assert client.get(f"{API}/billing/invoices/{inv['id']}", headers=oh).status_code == 404
    assert client.get(f"{API}/patients/{patient['id']}/invoices", headers=oh).status_code == 403                    # same lab, someone else's record

    slug = "bill-" + _email("x").split("-")[1][:6]
    adm = _email("billb")
    r = client.post(f"{API}/platform/orgs", json={"name": "Billing Lab B", "slug": slug, "admin_email": adm, "admin_name": "B Admin"}, headers=admin).json()
    t = login(client, adm, r["temporary_password"])
    client.post(f"{API}/auth/change-password", json={"current_password": r["temporary_password"], "new_password": PW}, headers=hdr(t))
    b_admin = hdr(login(client, adm))
    assert client.get(f"{API}/billing/invoices/{inv['id']}", headers=b_admin).status_code == 404
    assert client.post(f"{API}/billing/invoices/{inv['id']}/void", json={"reason": "not yours to void"}, headers=b_admin).status_code == 404
    assert inv["id"] not in [i["id"] for i in client.get(f"{API}/billing/invoices", headers=b_admin).json()]
    assert client.get(f"{API}/admin/prices", headers=b_admin).json()["panels"][0]["price"] is None            # another lab's price list is its own


def test_summary_and_audit_trail(client, admin, staff, patient):
    _standard_prices(client, admin)
    before = client.get(f"{API}/billing/summary?days=30", headers=staff["reception"]).json()
    inv = _invoice(client, staff, patient, lab_order_ids=[_lab(client, staff, patient, ["CBC"])]).json()
    client.post(f"{API}/billing/invoices/{inv['id']}/payments", json={"amount": "120", "method": "upi"}, headers=staff["reception"])
    after = client.get(f"{API}/billing/summary?days=30", headers=staff["reception"]).json()
    d = lambda k: Decimal(after[k]) - Decimal(before[k])
    assert d("invoiced") == Decimal("300.00") and d("collected") == Decimal("120.00") and d("outstanding") == Decimal("180.00") and after["by_method"]["upi"]
    assert client.get(f"{API}/billing/summary", headers=staff["lab_tech"]).status_code == 403
    log = {r["action"] for r in client.get(f"{API}/admin/audit?action=billing.&limit=100", headers=admin).json()}
    assert {"billing.invoice", "billing.payment", "billing.set_prices"} <= log
