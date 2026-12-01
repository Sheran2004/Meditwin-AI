"""Billing API. Reception and administrators handle money; patients can see and print their own invoices; nobody else touches it."""
import uuid
from datetime import timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.patients import load_accessible
from app.core.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.billing import Invoice, Payment, ServicePrice
from app.models.imaging_study import ImagingStudy
from app.models.lab import LabOrder
from app.models.org import Organization
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.schemas.billing import InvoiceCreate, PaymentCreate, PriceUpdate, RefundCreate, VoidRequest
from app.services import billing_pdf, billing_service as bs, catalog
from app.services.audit import audit

router = APIRouter(tags=["billing"])
BILLING = (UserRole.ADMIN, UserRole.RECEPTION)


def _err(e: bs.BillingError) -> HTTPException:
    return HTTPException(e.status_code, str(e))


def _pay_out(p: Payment) -> dict:
    return {"id": str(p.id), "kind": p.kind, "amount": str(bs.money(p.amount)), "method": p.method, "reference": p.reference, "reason": p.reason, "at": p.received_at.isoformat()}


async def _inv_out(db: AsyncSession, inv: Invoice, patient_name: str | None = None, with_payments: bool = True) -> dict:
    paid = await bs.net_paid(db, inv.id)
    out = {"id": str(inv.id), "invoice_no": inv.invoice_no, "patient_id": str(inv.patient_id), "patient_name": patient_name, "status": bs.status_label(inv, paid),
           "lines": inv.lines, "subtotal": str(bs.money(inv.subtotal)), "discount": str(bs.money(inv.discount)), "discount_reason": inv.discount_reason,
           "tax_pct": str(inv.tax_pct), "tax_label": inv.tax_label, "tax_amount": str(bs.money(inv.tax_amount)), "total": str(bs.money(inv.total)),
           "paid": str(paid), "balance": str(bs.money(inv.total) - paid if inv.status == "issued" else Decimal("0.00")), "notes": inv.notes,
           "issued_at": inv.issued_at.isoformat(), "void_reason": inv.void_reason}
    if with_payments:
        rows = (await db.execute(select(Payment).where(Payment.invoice_id == inv.id).order_by(Payment.received_at, Payment.id))).scalars().all()
        out["payments"] = [_pay_out(p) for p in rows]
    return out


async def _org(db: AsyncSession, user: User) -> Organization:
    return (await db.execute(select(Organization).where(Organization.id == user.organization_id))).scalar_one()


async def _invoice_for(db: AsyncSession, inv_id: uuid.UUID, user: User) -> tuple[Invoice, Patient, str]:
    inv = (await db.execute(select(Invoice).where(Invoice.id == inv_id, Invoice.organization_id == user.organization_id))).scalar_one_or_none()
    if inv is None:
        raise HTTPException(404, "Invoice not found.")
    p = (await db.execute(select(Patient).where(Patient.id == inv.patient_id))).scalar_one()
    if user.role == UserRole.PATIENT:
        if p.user_id != user.id:
            raise HTTPException(404, "Invoice not found.")
    elif user.role not in BILLING:
        raise HTTPException(403, "Your role cannot view billing.")
    name = (await db.execute(select(User.full_name).where(User.id == p.user_id))).scalar_one()
    return inv, p, name


# ---------------- price list ----------------

@router.get("/admin/prices")
async def get_prices(admin: User = Depends(require_roles(UserRole.ADMIN)), db: AsyncSession = Depends(get_db)):
    cat = await catalog.load_catalogue(db, admin.organization_id)
    prices = await bs.price_map(db, admin.organization_id)
    get = lambda k, c: (str(prices[(k, c)]) if (k, c) in prices else None)
    return {"panels": [{"code": c, "name": p["name"], "price": get("panel", c), "tests": [{"code": a, "name": cat.analytes[a].name, "price": get("test", a)} for a in p["codes"] if a in cat.analytes]}
                       for c, p in cat.panels.items()],
            "imaging": [{"code": c, "label": f"{bs.MODALITY_LABEL[c.split(':')[0]]}, {c.split(':')[1]}", "price": get("imaging", c)} for c in bs.IMAGING_CODES]}


@router.put("/admin/prices")
async def set_prices(payload: PriceUpdate, admin: User = Depends(require_roles(UserRole.ADMIN)), db: AsyncSession = Depends(get_db)):
    cat = await catalog.load_catalogue(db, admin.organization_id)
    valid = {"test": set(cat.analytes), "panel": set(cat.panels), "imaging": set(bs.IMAGING_CODES)}
    existing = {(r.kind, r.code): r for r in (await db.execute(select(ServicePrice).where(ServicePrice.organization_id == admin.organization_id))).scalars()}
    for it in payload.items:
        if it.code not in valid[it.kind]:
            raise HTTPException(422, f"Unknown {it.kind}: {it.code}")
    for it in payload.items:
        row = existing.get((it.kind, it.code))
        if it.price is None:
            if row is not None:
                await db.delete(row)
        elif row is None:
            db.add(ServicePrice(organization_id=admin.organization_id, kind=it.kind, code=it.code, price=bs.money(it.price), updated_by=admin.id))
        else:
            row.price, row.updated_by, row.updated_at = bs.money(it.price), admin.id, bs._now()
    audit(db, admin, "billing.set_prices", "service_prices", f"{len(payload.items)} items")
    await db.commit()
    return {"updated": len(payload.items)}


# ---------------- invoices ----------------

@router.get("/billing/unbilled/{patient_id}")
async def unbilled(patient_id: uuid.UUID, user: User = Depends(require_roles(*BILLING)), db: AsyncSession = Depends(get_db)):
    """Orders and scans for this patient that are not on an invoice yet, with the price each would be charged."""
    p = await load_accessible(db, patient_id, user)
    cat = await catalog.load_catalogue(db, user.organization_id)
    prices = await bs.price_map(db, user.organization_id)
    labs = (await db.execute(select(LabOrder).where(LabOrder.patient_id == p.id, LabOrder.invoice_id.is_(None)).order_by(LabOrder.created_at))).scalars().all()
    scans = (await db.execute(select(ImagingStudy).where(ImagingStudy.patient_id == p.id, ImagingStudy.invoice_id.is_(None)).order_by(ImagingStudy.created_at))).scalars().all()
    return {"lab_orders": [{"id": str(o.id), "lines": bs.lab_lines(o, cat, prices), "total": str(sum((Decimal(l["amount"]) for l in bs.lab_lines(o, cat, prices)), Decimal("0.00")))} for o in labs],
            "studies": [{"id": str(s.id), "line": bs.imaging_line(s, prices)} for s in scans]}


@router.post("/billing/invoices", status_code=status.HTTP_201_CREATED)
async def create_invoice(payload: InvoiceCreate, user: User = Depends(require_roles(*BILLING)), db: AsyncSession = Depends(get_db)):
    p = await load_accessible(db, payload.patient_id, user)
    org = await _org(db, user)
    try:
        inv = await bs.create_invoice(db, org, p.id, user, payload.lab_order_ids, payload.study_ids, [e.model_dump() for e in payload.extra_lines],
                                      payload.discount, payload.discount_reason, payload.notes, payload.confirm_unpriced)
    except bs.BillingError as e:
        raise _err(e)
    audit(db, user, "billing.invoice", "invoices", inv.id)
    await db.commit()
    name = (await db.execute(select(User.full_name).where(User.id == p.user_id))).scalar_one()
    return await _inv_out(db, inv, name)


@router.get("/billing/invoices")
async def list_invoices(patient_id: uuid.UUID | None = None, state: str | None = Query(default=None, pattern="^(unpaid|partial|paid|void)$"),
                        limit: int = Query(default=100, le=200), user: User = Depends(require_roles(*BILLING)), db: AsyncSession = Depends(get_db)):
    q = (select(Invoice, User.full_name).join(Patient, Patient.id == Invoice.patient_id).join(User, User.id == Patient.user_id)
         .where(Invoice.organization_id == user.organization_id).order_by(Invoice.issued_at.desc()).limit(limit))
    if patient_id:
        q = q.where(Invoice.patient_id == patient_id)
    out = [await _inv_out(db, inv, name, with_payments=False) for inv, name in (await db.execute(q)).all()]
    return [o for o in out if not state or o["status"] == state]


@router.get("/billing/invoices/{invoice_id}")
async def get_invoice(invoice_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    inv, _p, name = await _invoice_for(db, invoice_id, user)
    return await _inv_out(db, inv, name)


@router.post("/billing/invoices/{invoice_id}/payments", status_code=status.HTTP_201_CREATED)
async def pay(invoice_id: uuid.UUID, payload: PaymentCreate, response: Response, user: User = Depends(require_roles(*BILLING)), db: AsyncSession = Depends(get_db)):
    inv, _p, name = await _invoice_for(db, invoice_id, user)
    if payload.reference and len(payload.reference) > 60:
        raise HTTPException(422, "Reference is too long.")
    try:
        _pay, created = await bs.add_payment(db, user.organization_id, invoice_id, user, payload.amount, payload.method, payload.reference, payload.idempotency_key)
    except bs.BillingError as e:
        raise _err(e)
    if created:
        audit(db, user, "billing.payment", "invoices", invoice_id)
    else:
        response.status_code = status.HTTP_200_OK            # the same request again: nothing new was taken
    await db.commit()
    await db.refresh(inv)
    return await _inv_out(db, inv, name)


@router.post("/billing/invoices/{invoice_id}/refunds", status_code=status.HTTP_201_CREATED)
async def refund(invoice_id: uuid.UUID, payload: RefundCreate, user: User = Depends(require_roles(UserRole.ADMIN)), db: AsyncSession = Depends(get_db)):
    inv, _p, name = await _invoice_for(db, invoice_id, user)
    try:
        await bs.add_refund(db, user.organization_id, invoice_id, user, payload.amount, payload.method, payload.reason)
    except bs.BillingError as e:
        raise _err(e)
    audit(db, user, "billing.refund", "invoices", invoice_id)
    await db.commit()
    await db.refresh(inv)
    return await _inv_out(db, inv, name)


@router.post("/billing/invoices/{invoice_id}/void")
async def void(invoice_id: uuid.UUID, payload: VoidRequest, user: User = Depends(require_roles(UserRole.ADMIN)), db: AsyncSession = Depends(get_db)):
    inv, _p, name = await _invoice_for(db, invoice_id, user)
    try:
        await bs.void_invoice(db, user.organization_id, invoice_id, user, payload.reason)
    except bs.BillingError as e:
        raise _err(e)
    audit(db, user, "billing.void", "invoices", invoice_id)
    await db.commit()
    await db.refresh(inv)
    return await _inv_out(db, inv, name)


def _org_dict(o: Organization) -> dict:
    return {"name": o.name, "address": o.address, "phone": o.phone, "email": o.email, "tax_registration": o.tax_registration, "invoice_footer": o.invoice_footer}


@router.get("/billing/invoices/{invoice_id}/invoice.pdf")
async def invoice_pdf(invoice_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    inv, p, name = await _invoice_for(db, invoice_id, user)
    org = await _org(db, user)
    o = await _inv_out(db, inv, name)
    pdf = billing_pdf.build_invoice_pdf(
        org=_org_dict(org), patient={"name": name, "code": str(p.id)[:8].upper()},
        invoice={"invoice_no": inv.invoice_no, "date": inv.issued_at.strftime("%d %b %Y"), "status": inv.status, "lines": inv.lines, "subtotal": o["subtotal"], "discount": o["discount"],
                 "discount_reason": inv.discount_reason, "tax_label": inv.tax_label, "tax_pct": o["tax_pct"], "tax_amount": o["tax_amount"], "total": o["total"], "notes": inv.notes,
                 "void_reason": inv.void_reason},
        payments=[{"date": x["at"][:10], "kind": x["kind"], "method": x["method"], "reference": x["reference"], "amount": x["amount"]} for x in o["payments"]],
        paid=Decimal(o["paid"]), balance=Decimal(o["balance"]))
    audit(db, user, "billing.invoice_pdf", "invoices", inv.id)
    await db.commit()
    return Response(pdf, media_type="application/pdf", headers={"Cache-Control": "no-store", "Content-Disposition": f'inline; filename="{inv.invoice_no}.pdf"'})


@router.get("/billing/payments/{payment_id}/receipt.pdf")
async def receipt_pdf(payment_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    pay_row = (await db.execute(select(Payment).where(Payment.id == payment_id, Payment.organization_id == user.organization_id))).scalar_one_or_none()
    if pay_row is None:
        raise HTTPException(404, "Receipt not found.")
    inv, p, name = await _invoice_for(db, pay_row.invoice_id, user)
    siblings = (await db.execute(select(Payment.id).where(Payment.invoice_id == inv.id).order_by(Payment.received_at, Payment.id))).scalars().all()
    by = (await db.execute(select(User.full_name).where(User.id == pay_row.received_by))).scalar_one()
    pdf = billing_pdf.build_receipt_pdf(org=_org_dict(await _org(db, user)), patient={"name": name}, invoice_no=inv.invoice_no,
                                        payment={"kind": pay_row.kind, "amount": pay_row.amount, "method": pay_row.method, "reference": pay_row.reference, "reason": pay_row.reason,
                                                 "date": pay_row.received_at.strftime("%d %b %Y %H:%M")}, serial=siblings.index(pay_row.id) + 1, received_by=by)
    audit(db, user, "billing.receipt_pdf", "payments", pay_row.id)
    await db.commit()
    return Response(pdf, media_type="application/pdf", headers={"Cache-Control": "no-store", "Content-Disposition": 'inline; filename="receipt.pdf"'})


@router.get("/patients/{patient_id}/invoices")
async def patient_invoices(patient_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    p = await load_accessible(db, patient_id, user)
    if user.role != UserRole.PATIENT and user.role not in BILLING:
        raise HTTPException(403, "Your role cannot view billing.")
    name = (await db.execute(select(User.full_name).where(User.id == p.user_id))).scalar_one()
    rows = (await db.execute(select(Invoice).where(Invoice.patient_id == p.id).order_by(Invoice.issued_at.desc()).limit(100))).scalars().all()
    return [await _inv_out(db, i, name) for i in rows]


@router.get("/billing/summary")
async def summary(days: int = Query(default=30, ge=1, le=366), user: User = Depends(require_roles(*BILLING)), db: AsyncSession = Depends(get_db)):
    since = bs._now() - timedelta(days=days)
    org = user.organization_id
    invoiced = (await db.execute(select(func.coalesce(func.sum(Invoice.total), 0), func.count()).where(Invoice.organization_id == org, Invoice.status == "issued", Invoice.issued_at >= since))).one()
    signed = case((Payment.kind == "refund", -Payment.amount), else_=Payment.amount)
    collected = (await db.execute(select(func.coalesce(func.sum(signed), 0)).where(Payment.organization_id == org, Payment.received_at >= since))).scalar_one()
    by_method = {m: str(bs.money(v)) for m, v in (await db.execute(select(Payment.method, func.sum(signed)).where(Payment.organization_id == org, Payment.received_at >= since).group_by(Payment.method))).all()}
    issued_total = (await db.execute(select(func.coalesce(func.sum(Invoice.total), 0)).where(Invoice.organization_id == org, Invoice.status == "issued"))).scalar_one()
    paid_on_issued = (await db.execute(select(func.coalesce(func.sum(signed), 0)).select_from(Payment).join(Invoice, Invoice.id == Payment.invoice_id)
                                       .where(Payment.organization_id == org, Invoice.status == "issued"))).scalar_one()
    return {"days": days, "invoiced": str(bs.money(invoiced[0])), "invoices": invoiced[1], "collected": str(bs.money(collected)), "by_method": by_method,
            "outstanding": str(bs.money(Decimal(str(issued_total)) - Decimal(str(paid_on_issued))))}
