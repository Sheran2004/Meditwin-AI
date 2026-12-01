"""
Billing: price list, invoices, payments and refunds.
Money is handled as exact Decimal rupees (never floats), rounded half-up to paise. Anything that changes money takes a row lock so two
people recording a payment at the same moment cannot take the same balance twice. Everything is written to the audit log by the caller.
"""
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.billing import Invoice, InvoiceCounter, Payment, ServicePrice
from app.models.imaging_study import ImagingStudy
from app.models.lab import LabOrder
from app.models.org import Organization
from app.services import catalog

MAX_AMOUNT = Decimal("1000000.00")
CENT = Decimal("0.01")
METHODS = ("cash", "upi", "card", "bank", "other")
IMAGING_CODES = [f"{m}:{b}" for m in ("xray", "ct", "mri", "ultrasound") for b in ("chest", "abdomen", "pelvis", "head", "spine", "extremity", "other")]
MODALITY_LABEL = {"xray": "X-ray", "ct": "CT scan", "mri": "MRI scan", "ultrasound": "Ultrasound"}


class BillingError(Exception):
    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


def money(v) -> Decimal:
    return Decimal(str(v)).quantize(CENT, rounding=ROUND_HALF_UP)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def financial_year(d: date) -> str:
    """Indian financial year, April to March: 1 Jun 2026 -> '2627'."""
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start % 100:02d}{(start + 1) % 100:02d}"


async def next_invoice_no(db: AsyncSession, org_id) -> str:
    fy = financial_year(date.today())
    stmt = pg_insert(InvoiceCounter).values(organization_id=org_id, fy=fy, seq=1)
    stmt = stmt.on_conflict_do_update(index_elements=["organization_id", "fy"], set_={"seq": InvoiceCounter.seq + 1}).returning(InvoiceCounter.seq)
    seq = (await db.execute(stmt)).scalar_one()
    return f"INV-{fy}-{seq:06d}"


async def price_map(db: AsyncSession, org_id) -> dict[tuple[str, str], Decimal]:
    rows = (await db.execute(select(ServicePrice).where(ServicePrice.organization_id == org_id))).scalars().all()
    return {(r.kind, r.code): money(r.price) for r in rows}


def lab_lines(order: LabOrder, cat: catalog.Catalogue, prices: dict) -> list[dict]:
    lines = []
    for panel in order.panels:
        info = cat.panels.get(panel)
        name = info["name"] if info else panel
        if ("panel", panel) in prices:
            amount, missing = prices[("panel", panel)], False
        else:
            tests = [prices[("test", c)] for c in (info["codes"] if info else []) if ("test", c) in prices]
            amount, missing = (sum(tests, Decimal("0.00")), False) if tests else (Decimal("0.00"), True)
        lines.append({"description": f"{name} ({order.accession_no})", "kind": "lab", "ref_id": str(order.id), "code": panel, "qty": 1,
                      "unit_price": str(money(amount)), "amount": str(money(amount)), "price_missing": missing})
    return lines


def imaging_line(s: ImagingStudy, prices: dict) -> dict:
    code = f"{s.modality}:{s.body_part}"
    amount = prices.get(("imaging", code))
    return {"description": f"{MODALITY_LABEL.get(s.modality, s.modality)}, {s.body_part}", "kind": "imaging", "ref_id": str(s.id), "code": code, "qty": 1,
            "unit_price": str(money(amount or 0)), "amount": str(money(amount or 0)), "price_missing": amount is None}


def totals(lines: list[dict], discount, tax_pct) -> dict:
    subtotal = sum((Decimal(l["amount"]) for l in lines), Decimal("0.00"))
    discount = money(discount or 0)
    if discount < 0 or discount > subtotal:
        raise BillingError("The discount cannot be more than the bill.")
    taxable = subtotal - discount
    tax = money(taxable * Decimal(str(tax_pct or 0)) / 100)
    return {"subtotal": money(subtotal), "discount": discount, "tax_amount": tax, "total": money(taxable + tax)}


async def net_paid(db: AsyncSession, invoice_id) -> Decimal:
    rows = (await db.execute(select(Payment.kind, func.coalesce(func.sum(Payment.amount), 0)).where(Payment.invoice_id == invoice_id).group_by(Payment.kind))).all()
    got = {k: Decimal(str(v)) for k, v in rows}
    return money(got.get("payment", Decimal(0)) - got.get("refund", Decimal(0)))


def status_label(inv: Invoice, paid: Decimal) -> str:
    if inv.status == "void":
        return "void"
    total = money(inv.total)
    return "paid" if (paid >= total and total > 0) or total == 0 else "partial" if paid > 0 else "unpaid"


async def create_invoice(db: AsyncSession, org: Organization, patient_id, by, lab_order_ids: list, study_ids: list, extra: list[dict],
                         discount, discount_reason: str | None, notes: str | None, confirm_unpriced: bool) -> Invoice:
    cat = await catalog.load_catalogue(db, org.id)
    prices = await price_map(db, org.id)
    lines: list[dict] = []
    for oid in lab_order_ids:
        o = (await db.execute(select(LabOrder).where(LabOrder.id == oid, LabOrder.organization_id == org.id).with_for_update())).scalar_one_or_none()
        if o is None or o.patient_id != patient_id:
            raise BillingError("A lab order was not found for this patient.", 404)
        if o.invoice_id is not None:
            raise BillingError(f"{o.accession_no} is already on an invoice.", 409)
        lines += lab_lines(o, cat, prices)
    for sid in study_ids:
        s = (await db.execute(select(ImagingStudy).where(ImagingStudy.id == sid, ImagingStudy.organization_id == org.id).with_for_update())).scalar_one_or_none()
        if s is None or s.patient_id != patient_id:
            raise BillingError("A scan was not found for this patient.", 404)
        if s.invoice_id is not None:
            raise BillingError("A scan is already on an invoice.", 409)
        lines.append(imaging_line(s, prices))
    for e in extra:
        amt = money(e["amount"])
        lines.append({"description": e["description"], "kind": "extra", "ref_id": None, "code": None, "qty": 1, "unit_price": str(amt), "amount": str(amt), "price_missing": False})
    if not lines:
        raise BillingError("Choose at least one order or add a line.")
    if any(l["price_missing"] for l in lines) and not confirm_unpriced:
        names = ", ".join(l["description"] for l in lines if l["price_missing"])
        raise BillingError(f"No price is set for: {names}. Set the price list, or confirm that these are free.")
    if any(Decimal(l["amount"]) > MAX_AMOUNT for l in lines):
        raise BillingError("A line is more than the maximum amount.")
    t = totals(lines, discount, org.tax_pct)
    if t["discount"] > 0 and not (discount_reason and len(discount_reason.strip()) >= 3):
        raise BillingError("Say why a discount is given.")
    inv = Invoice(organization_id=org.id, patient_id=patient_id, invoice_no=await next_invoice_no(db, org.id), lines=lines, issued_by=by.id, issued_at=_now(),
                  discount=t["discount"], discount_reason=(discount_reason or None), tax_pct=org.tax_pct, tax_label=org.tax_label, tax_amount=t["tax_amount"],
                  subtotal=t["subtotal"], total=t["total"], notes=notes)
    db.add(inv)
    await db.flush()
    for l in lines:
        if l["kind"] == "lab":
            (await db.execute(select(LabOrder).where(LabOrder.id == l["ref_id"]))).scalar_one().invoice_id = inv.id
        elif l["kind"] == "imaging":
            (await db.execute(select(ImagingStudy).where(ImagingStudy.id == l["ref_id"]))).scalar_one().invoice_id = inv.id
    return inv


async def lock_invoice(db: AsyncSession, org_id, invoice_id) -> Invoice:
    inv = (await db.execute(select(Invoice).where(Invoice.id == invoice_id, Invoice.organization_id == org_id).with_for_update())).scalar_one_or_none()
    if inv is None:
        raise BillingError("Invoice not found.", 404)
    return inv


async def add_payment(db: AsyncSession, org_id, invoice_id, by, amount, method: str, reference: str | None, idem_key: str | None = None) -> tuple[Payment, bool]:
    """Returns (payment, created). Sending the same idempotency key again returns the first payment instead of taking the money twice."""
    inv = await lock_invoice(db, org_id, invoice_id)
    if idem_key:
        same = (await db.execute(select(Payment).where(Payment.invoice_id == inv.id, Payment.idem_key == idem_key))).scalar_one_or_none()
        if same is not None:
            return same, False
    if inv.status != "issued":
        raise BillingError("This invoice is void.", 409)
    amt = money(amount)
    if amt <= 0 or amt > MAX_AMOUNT:
        raise BillingError("Enter an amount greater than zero.")
    if method not in METHODS:
        raise BillingError("Unknown payment method.")
    due = money(inv.total) - await net_paid(db, inv.id)
    if amt > due:
        raise BillingError(f"That is more than the balance due (Rs {due}).", 422)
    p = Payment(organization_id=org_id, invoice_id=inv.id, kind="payment", amount=amt, method=method, reference=reference, idem_key=idem_key, received_by=by.id, received_at=_now())
    db.add(p)
    await db.flush()
    return p, True


async def add_refund(db: AsyncSession, org_id, invoice_id, by, amount, method: str, reason: str) -> Payment:
    inv = await lock_invoice(db, org_id, invoice_id)
    amt = money(amount)
    if amt <= 0:
        raise BillingError("Enter an amount greater than zero.")
    if method not in METHODS:
        raise BillingError("Unknown payment method.")
    if amt > await net_paid(db, inv.id):
        raise BillingError("You cannot refund more than has been paid.")
    p = Payment(organization_id=org_id, invoice_id=inv.id, kind="refund", amount=amt, method=method, reason=reason, received_by=by.id, received_at=_now())
    db.add(p)
    await db.flush()
    return p


async def void_invoice(db: AsyncSession, org_id, invoice_id, by, reason: str) -> Invoice:
    inv = await lock_invoice(db, org_id, invoice_id)
    if inv.status == "void":
        raise BillingError("Already void.", 409)
    if await net_paid(db, inv.id) != 0:
        raise BillingError("Money has been received on this invoice. Refund it first, then void.", 409)
    inv.status, inv.void_reason, inv.voided_at, inv.voided_by = "void", reason, _now(), by.id
    for model in (LabOrder, ImagingStudy):
        for row in (await db.execute(select(model).where(model.invoice_id == inv.id))).scalars():
            row.invoice_id = None                                  # the work can be billed again on a corrected invoice
    await db.flush()
    return inv


def words_rupees(amount: Decimal) -> str:
    """Amount in words, Indian system: 'Rupees One Thousand Two Hundred and Fifty Only'."""
    ones = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
            "Seventeen", "Eighteen", "Nineteen"]
    tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]

    def below100(n):
        return ones[n] if n < 20 else tens[n // 10] + (" " + ones[n % 10] if n % 10 else "")

    def below1000(n):
        return (ones[n // 100] + " Hundred" + (" and " if n % 100 else "") if n >= 100 else "") + (below100(n % 100) if n % 100 else "")

    rupees, paise = divmod(int((money(amount) * 100).to_integral_value()), 100)
    if rupees == 0 and paise == 0:
        return "Rupees Zero Only"
    parts = []
    for div, name in ((10 ** 7, "Crore"), (10 ** 5, "Lakh"), (1000, "Thousand")):
        if rupees >= div:
            parts.append(below100(rupees // div) + " " + name)
            rupees %= div
    if rupees:
        parts.append(below1000(rupees))
    out = "Rupees " + " ".join(parts) if parts else "Rupees"
    if paise:
        out += f" and {below100(paise)} Paise"
    return out + " Only"
