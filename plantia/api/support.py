"""Customer support and operator queue. No customer can access another thread."""
from datetime import date, datetime, timezone
from time import time
from typing import Literal
import json
import os
import re

from fastapi import APIRouter, Form, HTTPException, Query, Request, UploadFile, File
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.responses import RedirectResponse, Response
from sqlalchemy import text

from plantia import accounts, commercial, refunds, support
from plantia.api.auth import normalized
from plantia.api.commercial import _require
from plantia.database import get_engine
from plantia.i18n import LANGUAGES, locale_for
from plantia.services.gemini_service import GeminiService

router = APIRouter()
Category = Literal["suggestion", "complaint", "bug", "identification", "payment", "question", "refund"]
Status = Literal["pending", "working", "resolved"]
IMAGE_BYTES = 2 * 1024 * 1024


def render(request, name, **context):
    from plantia.api.routes import templates
    return templates.TemplateResponse(request, name, context)


def _ticket(db, protocol, owner=None, *, staff=False):
    row = db.execute(text("""SELECT * FROM support_tickets WHERE id=:id
        AND (:staff OR owner=:owner)"""), {"id": protocol, "owner": owner, "staff": staff}).mappings().first()
    if not row:
        raise HTTPException(404, "Not found")
    return row


def _timestamp(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if value is not None else "—"


@router.get("/suporte")
@router.get("/api/suporte")
def list_tickets(request: Request, page: int = Query(1, ge=1, le=200)):
    owner = request.state.account_id
    can_submit = bool(owner and accounts.purchase_allowed(owner))
    with get_engine().connect() as db:
        whatsapp = db.exec_driver_sql("SELECT whatsapp FROM support_contacts WHERE id=1").scalar()
        contact = support.contact_email(db)
        if not can_submit:
            return render(request, "support.html", can_submit=False, whatsapp=whatsapp, contact=contact)
        rows = db.execute(text("""SELECT id,category,status,updated,client_unread
            FROM support_tickets WHERE owner=:owner ORDER BY updated DESC,id DESC LIMIT 31 OFFSET :offset"""),
                          {"owner": owner, "offset": (page - 1) * 30}).mappings().all()
        unread = db.execute(text("SELECT count(*) FROM support_tickets WHERE owner=:owner AND client_unread=1"),
                            {"owner": owner}).scalar()
    if request.url.path.startswith("/api/"):
        return {"items": [dict(row) for row in rows[:30]], "unread": unread, "more": len(rows) > 30}
    return render(request, "support.html", tickets=rows[:30], categories=support.CATEGORIES,
                  page=page, more=len(rows) > 30, unread=unread, can_submit=True,
                  whatsapp=whatsapp, contact=contact)


@router.get("/api/suporte/notificacoes")
@router.get("/admin/suporte/notificacoes")
def notifications(request: Request):
    with get_engine().connect() as db:
        if request.state.admin_site:
            _require(db, request)
            count = db.exec_driver_sql("SELECT count(*) FROM support_tickets WHERE status='pending'").scalar()
        else:
            count = db.execute(text("SELECT count(*) FROM support_tickets WHERE owner=:owner AND client_unread=1"),
                               {"owner": request.state.account_id}).scalar()
    return {"unread": count}


@router.post("/suporte")
@router.post("/api/suporte", status_code=201)
async def new_ticket(request: Request, category: Category = Form(...),
                     name: str = Form(..., min_length=1, max_length=80),
                     country: str = Form("", max_length=2),
                     message: str = Form(..., min_length=1, max_length=4000),
                     photo: UploadFile | None = File(None),
                     invoice: str = Form("", max_length=183),
                     refund_reason: str = Form("", max_length=16)):
    owner = request.state.account_id
    country = country.strip().upper()
    if not name.strip() or not message.strip() or (country and not re.fullmatch(r"[A-Z]{2}", country)):
        raise HTTPException(400, "Invalid request")
    if not await run_in_threadpool(accounts.allow_request, f"support:{owner}", 5, 3600):
        raise HTTPException(429, "Too many requests")
    invoice = invoice.strip()
    if (invoice or refund_reason) and (category != "refund" or not refunds.invoice_id(invoice)
                                      or refund_reason not in refunds.REASONS):
        raise HTTPException(400, "support.refund_invalid")
    image = await _safe_photo(photo)
    protocol = await run_in_threadpool(support.create, owner, name.strip(), category, country,
                                        locale_for(request), message.strip(), image,
                                        invoice=invoice, refund_reason=refund_reason)
    background = BackgroundTask(support.notify_due)
    if request.url.path.startswith("/api/"):
        from fastapi.responses import JSONResponse
        return JSONResponse({"protocol": protocol}, 201, background=background)
    return RedirectResponse(f"/suporte/{protocol}", 303, background=background)


async def _safe_photo(photo):
    image = None
    if photo and photo.filename:
        raw = await photo.read(IMAGE_BYTES + 1)
        if len(raw) > IMAGE_BYTES:
            raise HTTPException(413, "File or request too large")
        if photo.content_type not in {"image/jpeg", "image/png", "image/webp"}:
            raise HTTPException(400, "Choose a JPEG, PNG or WebP image")
        try:
            image, _ = await run_in_threadpool(GeminiService.preparar_imagen, raw, photo.content_type,
                                               max_dimension=1280, jpeg_only=True, quality=82)
        except (ValueError, OSError):
            raise HTTPException(400, "Could not process the image") from None
        if len(image) > IMAGE_BYTES:
            raise HTTPException(413, "File or request too large")
    return image


@router.post("/suporte/{protocol}/mensagem")
@router.post("/api/suporte/{protocol}/mensagem", status_code=201)
async def customer_reply(request: Request, protocol: str, message: str = Form(..., min_length=1, max_length=4000),
                         photo: UploadFile | None = File(None)):
    owner = request.state.account_id
    with get_engine().connect() as db:
        _ticket(db, protocol, owner)
    if not message.strip():
        raise HTTPException(400, "Invalid request")
    if not await run_in_threadpool(accounts.allow_request, f"support:reply:{owner}", 15, 3600):
        raise HTTPException(429, "Too many requests")
    image = await _safe_photo(photo)

    def save():
        with commercial.transaction() as db:
            _ticket(db, protocol, owner)
            now = int(time())
            db.execute(text("""INSERT INTO support_messages(ticket,kind,body,created,photo)
                VALUES (:id,'customer',:body,:now,:photo)"""), {"id": protocol, "body": message.strip(), "now": now, "photo": image})
            db.execute(text("""UPDATE support_tickets SET status='pending',updated=:now,resolved=NULL,client_unread=0
                WHERE id=:id"""), {"id": protocol, "now": now})

    await run_in_threadpool(save)
    if request.url.path.startswith("/api/"):
        return {"protocol": protocol}
    return RedirectResponse(f"/suporte/{protocol}", 303)


@router.get("/suporte/{protocol}")
@router.get("/api/suporte/{protocol}")
@router.get("/admin/suporte/ficha/{protocol}")
def thread(request: Request, protocol: str, page: int = Query(1, ge=1, le=200)):
    admin = request.state.admin_site
    with commercial.transaction() as db:
        editable = admin and _require(db, request)[1] == "admin"
        ticket = _ticket(db, protocol, request.state.account_id, staff=admin)
        if not admin:
            db.execute(text("UPDATE support_tickets SET client_unread=0 WHERE id=:id"), {"id": protocol})
        refund = db.execute(text("""SELECT reason,status,amount,currency,requested FROM refund_cases
            WHERE ticket=:id"""), {"id": protocol}).mappings().first()
        messages = db.execute(text("""SELECT id,kind,body,created,photo IS NOT NULL as has_photo
            FROM support_messages WHERE ticket=:id ORDER BY id LIMIT 51 OFFSET :offset"""),
                              {"id": protocol, "offset": (page - 1) * 50}).mappings().all()
    if request.url.path.startswith("/api/"):
        return {"ticket": {k: ticket[k] for k in ("id", "category", "status", "created", "updated")},
                "refund": dict(refund) if refund else None, "messages": [dict(row) for row in messages[:50]], "more": len(messages) > 50}
    return render(request, "support_thread.html", ticket=ticket, messages=messages[:50],
                  refund=refund, admin=admin, editable=editable, states=support.STATES, timestamp=_timestamp,
                  page=page, more=len(messages) > 50)


@router.get("/suporte/{protocol}/foto/{message}")
@router.get("/api/suporte/{protocol}/foto/{message}")
@router.get("/admin/suporte/ficha/{protocol}/foto/{message}")
def attachment(request: Request, protocol: str, message: int):
    with get_engine().connect() as db:
        if request.state.admin_site:
            _require(db, request)
        _ticket(db, protocol, request.state.account_id, staff=request.state.admin_site)
        image = db.execute(text("SELECT photo FROM support_messages WHERE ticket=:ticket AND id=:id"),
                           {"ticket": protocol, "id": message}).scalar()
    if image is None:
        raise HTTPException(404, "Not found")
    return Response(image, media_type="image/jpeg")


@router.get("/admin/suporte")
def queue(request: Request, category: str = "", status: str = "", locale: str = "", country: str = "",
          since: str = "", until: str = "", owner: str = "",
          page: int = Query(1, ge=1, le=500)):
    country = country.strip().upper()
    if (category and category not in support.CATEGORIES or status and status not in support.STATES
            or locale and locale not in LANGUAGES or country and not re.fullmatch(r"[A-Z]{2}", country)):
        raise HTTPException(400, "Invalid request")
    try:
        since = date.fromisoformat(since) if since else None
        until = date.fromisoformat(until) if until else None
        owner = int(owner) if owner else None
    except ValueError:
        raise HTTPException(400, "Invalid request") from None
    lower = int(datetime.combine(since, datetime.min.time(), timezone.utc).timestamp()) if since else None
    upper = int(datetime.combine(until, datetime.min.time(), timezone.utc).timestamp()) + 86400 if until else None
    params = dict(category=category, status=status, locale=locale, country=country, owner=owner,
                  lower=lower, upper=upper, offset=(page - 1) * 40)
    filters = """WHERE (:category='' OR category=:category) AND (:status='' OR status=:status)
        AND (:locale='' OR locale=:locale) AND (:country='' OR country=:country)
        AND (:owner IS NULL OR owner=:owner) AND (:lower IS NULL OR created>=:lower)
        AND (:upper IS NULL OR created<:upper)"""
    with get_engine().connect() as db:
        _, role = _require(db, request)
        rows = db.execute(text("SELECT id,owner,category,status,country,locale,created FROM support_tickets "
                               + filters + " ORDER BY updated DESC,id DESC LIMIT 41 OFFSET :offset"), params).mappings().all()
        refund_rows = db.execute(text("""SELECT r.ticket,r.reason,r.status,r.amount,r.currency
            FROM refund_cases r JOIN support_tickets t ON t.id=r.ticket
            WHERE r.ticket IN (SELECT id FROM json_each(:tickets))"""),
            {"tickets": json.dumps([row["id"] for row in rows[:40]])}).mappings().all()
        refund_rows = {row["ticket"]: row for row in refund_rows}
        mail_failed = db.exec_driver_sql("SELECT count(*) FROM support_mail WHERE due=-1").scalar()
        stats = db.execute(text("""SELECT status,count(*) total FROM support_tickets GROUP BY status""")).mappings().all()
        whatsapp = db.exec_driver_sql("SELECT whatsapp FROM support_contacts WHERE id=1").scalar()
        saved_email = db.exec_driver_sql("SELECT email FROM support_contacts WHERE id=1").scalar() or ""
        contact = support.contact_email(db)
        report = db.execute(text("""SELECT category,count(*) total,avg(first_reply-created) first_seconds,
                       avg(resolved-created) resolution_seconds FROM support_tickets """
                       + filters + " GROUP BY category"), params).mappings().all()
    return render(request, "support_queue.html", editable=role == "admin", mail_failed=mail_failed, tickets=rows[:40], stats=stats, report=report, refund_rows=refund_rows,
                  whatsapp=whatsapp, contact=contact, saved_email=saved_email, official_contact=support.OFFICIAL_CONTACT,
                  filters=params, categories=support.CATEGORIES, states=support.STATES, since=since, until=until,
                  timestamp=_timestamp, page=page, more=len(rows) > 40)


@router.post("/admin/suporte/ficha/{protocol}/responder")
def reply(request: Request, protocol: str, status: Status = Form(...),
          message: str = Form("", max_length=4000)):
    with commercial.transaction() as db:
        actor, _ = _require(db, request, write=True)
        ticket = _ticket(db, protocol, staff=True)
        now = int(time())
        message = message.strip()
        if message:
            db.execute(text("INSERT INTO support_messages(ticket,kind,body,created) VALUES (:id,'staff',:body,:now)"),
                       {"id": protocol, "body": message, "now": now})
        if message or status != ticket["status"]:
            db.execute(text("""UPDATE support_tickets SET status=:status,updated=:now,
                first_reply=CASE WHEN :answered THEN coalesce(first_reply,:now) ELSE first_reply END,
                resolved=CASE WHEN :status='resolved' THEN coalesce(resolved,:now) ELSE NULL END,
                client_unread=1 WHERE id=:id"""), {"status": status, "now": now, "id": protocol, "answered": bool(message)})
            support.enqueue(db, protocol, "reply")
            commercial.audit(db, actor, "support.reply", protocol, {"status": status, "answered": bool(message)})
    return RedirectResponse(f"/admin/suporte/ficha/{protocol}", 303, background=BackgroundTask(support.notify_due))


@router.get("/admin/suporte/modelos")
def templates(request: Request, category: Category = "suggestion", locale: str = "pt-BR"):
    if locale not in LANGUAGES:
        raise HTTPException(400, "Invalid request")
    with get_engine().connect() as db:
        _require(db, request, write=True)
        model = support.template(db, category, locale)
    return render(request, "support_templates.html", model=model, category=category, language=locale,
                  categories=support.CATEGORIES)


@router.post("/admin/suporte/modelos")
def edit_template(request: Request, category: Category = Form(...), locale: str = Form(...),
                  message: str = Form(..., max_length=4000)):
    with commercial.transaction() as db:
        actor, _ = _require(db, request, write=True)
        if locale not in LANGUAGES or not support.valid_template(message):
            raise HTTPException(400, "support.template_invalid")
        db.execute(text("""INSERT INTO support_templates VALUES (:cat,:lang,:body)
            ON CONFLICT(category,locale) DO UPDATE SET body=excluded.body"""),
                   {"cat": category, "lang": locale, "body": message})
        commercial.audit(db, actor, "support.template", category, {"locale": locale})
    return RedirectResponse(f"/admin/suporte/modelos?category={category}&locale={locale}", 303)


@router.post("/admin/suporte/contato")
def set_contact(request: Request, whatsapp: str = Form("", max_length=16),
                email: str | None = Form(None, max_length=254), email_field: str = Form("")):
    if whatsapp and not re.fullmatch(r"\+[1-9][0-9]{7,14}", whatsapp):
        raise HTTPException(400, "support.whatsapp_invalid")
    address = None
    if email and email.strip():
        address = normalized(email)
        if not address:
            raise HTTPException(400, "support.email_invalid")
    with commercial.transaction() as db:
        actor, _ = _require(db, request, write=True)
        db.execute(text("""INSERT INTO support_contacts (id, whatsapp) VALUES (1,:number)
            ON CONFLICT(id) DO UPDATE SET whatsapp=excluded.whatsapp"""),
                   {"number": whatsapp})
        if email_field or email:
            db.execute(text("UPDATE support_contacts SET email=:email WHERE id=1"), {"email": address or ""})
            commercial.audit(db, actor, "support.contact", "email", {"custom": bool(address)})
        commercial.audit(db, actor, "support.contact", "whatsapp", {"enabled": bool(whatsapp)})
    return RedirectResponse("/admin/suporte", 303)


@router.post("/admin/suporte/ficha/{protocol}/reembolso")
def refund_decision(request: Request, protocol: str, decision: Literal["approve", "reject"] = Form(...),
                    confirm: bool = Form(False)):
    if not confirm:
        raise HTTPException(400, "support.refund_confirm")
    with get_engine().connect() as db:
        actor, _ = _require(db, request, write=True)
        _ticket(db, protocol, staff=True)
    changed = (refunds.approve if decision == "approve" else refunds.reject)(actor, protocol)
    if not changed:
        raise HTTPException(409, "commercial.refund_unavailable")
    return RedirectResponse(f"/admin/suporte/ficha/{protocol}", 303, background=BackgroundTask(support.notify_due))
