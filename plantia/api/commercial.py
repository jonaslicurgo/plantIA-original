"""Account subscriptions, signed Stripe events and operator controls."""

from datetime import datetime, timezone
import logging
import re
from time import time
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Form, HTTPException, Query, Request
from pydantic import ValidationError
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool
from starlette.responses import RedirectResponse

from plantia import accounts, commercial as billing, evaluation, markets, refunds
from plantia.database import get_engine
from plantia.i18n import catalog, legal_catalog, locale_for
from plantia.security import admin_origin, secure_cookie
from plantia.services import pix, pix_changes, plan_changes, stripe_billing as stripe

router = APIRouter()
CURRENCIES = ("BRL", "USD", "EUR", "GBP", "JPY", "CAD", "AUD", "MXN", "INR", "SAR", "KRW", "CNY", "CHF")


def _render(request, template, data):
    if request.url.path.startswith("/api/"):
        return data
    from plantia.api.routes import templates
    return templates.TemplateResponse(request, template, data)


def _offer_view(price, config, *, current, manageable, ready, blocked, coupon, pix_ready, pix_pending, pix_renewal=None,
                needs_email=False, change_scheduled=False):
    """One offer as shown to this account.

    ``blocked`` is any reason other than an unconfirmed email; ``needs_email``
    turns every payment action into "confirm the email, then pay" so the plan
    stays choosable and its payment methods stay visible.
    """
    plan = price["plan"]
    level = billing.tier(plan)
    term = "annual" if plan.endswith("annual") else "monthly"
    intro = stripe.premium_intro(price)
    same_market = bool(current and price["market"] == current["market"] and price["currency"] == current["currency"])
    is_current = same_market and current["plan"] == plan
    issue = blocked
    if not issue:
        if not ready:
            issue = "stripe_unavailable"
        elif not price["stripe_price"]:
            issue = "price_unmapped"
        elif intro and not coupon:
            issue = "intro_coupon_missing"
    changeable = bool(manageable and same_market and not is_current
                      and (pix.offer(price) if current["provider"] == "stripe_pix" else price["stripe_price"]))
    if changeable and change_scheduled:
        # A card change is already waiting: undo it first, from the current plan panel.
        changeable, issue = False, "change_scheduled"
    renewal = bool(pix_ready and pix.offer(price) and blocked == "pix_active" and pix_renewal == plan and is_current)
    # Another plan's unpaid Pix is replaced once Stripe confirms it can no longer be paid.
    pix_open = bool(pix_ready and pix.offer(price) and (not blocked or renewal))
    methods = (["card"] if issue is None else []) + (["pix"] if pix_open else [])
    return {
        **billing.public_price(price), "tier": level, "term": term,
        "limit": config.plus_limit if level == "plus" else None,
        "premium_intro": intro,
        "intro_amount": price["amount"] - stripe.intro_discount(price) if intro else None,
        "intro_cycles": stripe.PREMIUM_INTRO_CYCLES if intro else None,
        "show_intro": bool(intro and coupon and price["stripe_price"] and not blocked),
        "display_amount": current["amount"] if is_current else price["amount"],
        "is_current": is_current, "can_change": changeable and not needs_email,
        "checkout": issue is None and not needs_email,
        "checkout_issue": "email_unverified" if needs_email else issue,
        "unavailable_reason": issue,
        "payment_methods": methods,
        "verify_first": bool(needs_email and not is_current and (methods or changeable)),
        "pix_checkout": pix_open and not needs_email,
        "pix_renewal": renewal and not needs_email,
    }


def purchase_block(db, owner, sub, *, email=True):
    """Why a new purchase is refused for this account, or None."""
    if email and not accounts.purchase_allowed(owner):
        return "email_unverified"
    current = sub if billing.entitled(sub) else None
    return ("pix_conflict" if pix.unresolved_conflict(db, owner) else
            "pix_active" if current and current["provider"] == "stripe_pix" else
            "card_active" if current and current["provider"] == "stripe" else
            "subscription_blocked" if stripe.blocks_checkout(sub) or pix.has_future_access(db, owner) else None)


def _timestamp(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat() if value else None


@router.get("/termos")
def terms(request: Request):
    return _render(request, "subscription_terms.html", {"legal": legal_catalog(locale_for(request)), "policy": "terms"})


@router.get("/cancelamento-e-reembolso")
def refund_policy(request: Request):
    return _render(request, "subscription_terms.html", {"legal": legal_catalog(locale_for(request)), "policy": "refunds"})


@router.get("/mercado/{market}")
def choose_market(request: Request, market: Literal["BR", "INTL"]):
    """The customer's correction of the detected pricing market."""
    response = RedirectResponse("/assinatura#planos" if request.state.account_id else "/inicio#planos", 303)
    markets.remember(response, market)
    return response


@router.get("/assinatura/escolher")
def choose_offer(request: Request, plano: Literal["free", "plus_monthly", "plus_annual", "monthly", "annual"],
                 mercado: Literal["BR", "INTL"] | None = None):
    response = _choose_offer(request, plano)
    if mercado:
        markets.remember(response, mercado)
    return response


def _choose_offer(request, plano):
    owner = request.state.account_id
    if plano == "free":
        response = RedirectResponse("/" if owner else "/conta/cadastro", 303)
        response.delete_cookie(billing.OFFER_COOKIE, secure=secure_cookie(), httponly=True, samesite="lax")
        return response
    if owner and accounts.purchase_allowed(owner):
        response = RedirectResponse(billing.offer_destination(plano), 303)
        response.delete_cookie(billing.OFFER_COOKIE, secure=secure_cookie(), httponly=True, samesite="lax")
        return response
    # Unconfirmed: confirm first; the cookie brings the buyer back to this plan.
    response = RedirectResponse("/conta/verificar?motivo=compra" if owner else "/conta/cadastro", 303)
    response.set_cookie(billing.OFFER_COOKIE, plano, max_age=86400, httponly=True,
                        secure=secure_cookie(), samesite="lax")
    return response


@router.get("/assinatura")
@router.get("/api/assinatura")
def subscription(request: Request, market: str | None = Query(None, pattern=markets.PATTERN),
                 plano: Literal["plus_monthly", "plus_annual", "monthly", "annual"] | None = None):
    owner = request.state.account_id
    chosen = market
    with get_engine().connect() as db:
        config = billing.rules(db)
        sub = billing.current_subscription(db, owner)
        market = chosen or markets.for_request(request, db, owner)
        prices = markets.prices(db, market)
        available = db.execute(text("SELECT DISTINCT market FROM commercial_prices WHERE enabled=1 ORDER BY market")).scalars().all()
        history = db.execute(text("""SELECT kind,status,received_at FROM billing_events
            WHERE account_id=:owner ORDER BY received_at DESC LIMIT 20"""), {"owner": owner}).mappings().all()
        ready = stripe.ready()
        pix_pending = pix.pending(db, owner)
        pix_order = pix.latest(db, owner)
        pix_ready = pix.enabled() and market == "BR"
        pix_conflict = pix.unresolved_conflict(db, owner)
        renewable = pix.renewal_source(db, owner) if pix_ready else None
        if not renewable and pix_ready and pix_pending and pix_pending["renews"]:
            renewable = {"plan": pix_pending["plan"]}
        current = sub if billing.entitled(sub) else None
        blocked = purchase_block(db, owner, sub, email=False)
        needs_email = not accounts.purchase_allowed(owner)
        self_service = bool(ready and current and current["provider"] == "stripe")
        manageable = bool((self_service and not current["cancel_pending"] or pix_changes.eligible(current))
                          and not pix_conflict)
        scheduled_pix = pix_changes.scheduled(db, owner)
        scheduled_card = _scheduled_card(owner) if self_service and not current["cancel_pending"] else None
        offer_ready = bool(stripe.premium_intro_coupon(market))
        pending = stripe.card_attempt(db, owner, int(time()))
        staff = billing.role(db, owner) in {"admin", "auditor"}
        evaluation_day = billing.evaluation_until(db, owner)
        data = {"usage": billing.allowance(db, owner), "market": market, "markets": available,
                "prices": [_offer_view(p, config, current=current, manageable=manageable, ready=ready,
                                      blocked=blocked, coupon=offer_ready, pix_ready=pix_ready, pix_pending=pix_pending,
                                      pix_renewal=renewable["plan"] if renewable else None,
                                      needs_email=needs_email, change_scheduled=bool(scheduled_card))
                           for p in prices if getattr(config, p["plan"] + "_enabled") and stripe.new_checkout_price(p)],
                "purchase_blocked": bool(blocked or needs_email),
                "email_unverified": needs_email,
                "manageable": manageable,
                "scheduled_pix": {"plan": scheduled_pix["target_plan"], "effective": _timestamp(scheduled_pix["effective"]),
                                  "ready": scheduled_pix["effective"] <= int(time())} if scheduled_pix else None,
                "scheduled_change": {"plan": scheduled_card["plan"], "effective": _timestamp(scheduled_card["effective"]),
                                     "method": "card", "ready": False} if scheduled_card else
                                    {"plan": scheduled_pix["target_plan"], "effective": _timestamp(scheduled_pix["effective"]),
                                     "method": "pix", "ready": scheduled_pix["effective"] <= int(time())} if scheduled_pix else None,
                "pix_pending": bool(pix_pending),
                "payment_attempt": (
                    {"method": "pix", "status": "conflict" if pix_conflict else pix_order["state"], "plan": pix_order["plan"]}
                    if pix_pending or pix_conflict or (pix_order and not pending)
                    else {"method": "card", "status": "reconciling" if pending["expires"] <= int(time())
                          else "pending" if pending["url"] else "creating", "price_id": pending["price_id"]}
                    if pending else None
                ),
                "pix_order": {"status": pix_order["state"] if pix_order["state"] != "paid" or
                              pix_order["paid_until"] > int(time()) else "expired"} if pix_order else None,
                "self_service_renewal": self_service,
                "checkout_pending": {"price_id": pending["price_id"], "ready": bool(pending["url"]),
                                     "expires_at": _timestamp(pending["expires"])} if pending else None,
                "free_limit": config.free_limit, "test_mode": stripe.mode() == "test",
                "benefits": {level: billing.benefits(config, level) for level in ("free", "plus", "premium")},
                "plus_credits_enabled": config.plus_credits_enabled,
                "portal": ready and bool(stripe.portal_configuration() and stripe.account_customer(owner))
                          and (not stripe.staging_card_only() or self_service),
                "operator": not admin_origin() and staff,
                # Staff see why Pix is missing instead of a silently absent button.
                "pix_issues": pix.diagnostics(db)["issues"] if staff and market == "BR" and not pix_ready else [],
                "subscription": {**{k: sub[k] for k in ("plan", "provider")},
                                 "status": "expired" if sub["status"] in billing.ACTIVE and not billing.entitled(sub) else sub["status"],
                                 "cancel_pending": bool(sub["cancel_pending"]),
                                 "period_end": _timestamp(sub["period_end"])} if sub else None,
                "history": [{**row, "date": _timestamp(row["received_at"])} for row in history],
                "evaluation_until": evaluation_day.isoformat() if evaluation_day else None}
    if evaluation_day:
        # Nothing to offer: no prices, checkout, change, pending payment or billing portal.
        data.update(prices=[], portal=False, manageable=False, purchase_blocked=True, email_unverified=False,
                    payment_attempt=None, checkout_pending=None, pix_pending=False, pix_order=None,
                    scheduled_pix=None, scheduled_change=None, self_service_renewal=False,
                    subscription=None, pix_issues=[])
    if request.url.path.startswith("/api/"):
        messages = catalog(locale_for(request))
        data["labels"] = {key: value for key, value in messages.items() if key.startswith("commercial.") and (
            key.startswith(("commercial.plan.", "commercial.status.", "commercial.feature.", "commercial.checkout_reason.")) or key in {
                "commercial.title", "commercial.remaining", "commercial.cancel_pending", "commercial.unlimited", "commercial.credits", "commercial.fair_policy",
                "commercial.intro_period", "commercial.intro_renewal", "commercial.intro_accept",
                "commercial.evaluation_until"
            })}
    if plano:
        data["prices"] = [price for price in data["prices"] if price["plan"] == plano]
    response = _render(request, "subscription.html", {**data, "selected_plan": plano})
    if chosen and hasattr(response, "set_cookie"):
        markets.remember(response, chosen)
    return response


def _scheduled_card(owner):
    """Best effort: the subscription page must open even if Stripe cannot answer."""
    try:
        return plan_changes.pending(owner)
    except (stripe.BillingError, OSError, ValueError, KeyError, TypeError, IndexError):
        logging.getLogger(__name__).warning("PLANET-IA scheduled plan change unavailable")
        return None


def _no_evaluation(owner):
    """Evaluation access has nothing to buy, change or manage."""
    with get_engine().connect() as db:
        if billing.evaluation_until(db, owner):
            raise HTTPException(403, "commercial.evaluation_no_purchase")


def _payment(function, *args):
    _no_evaluation(args[0])
    try:
        return RedirectResponse(function(*args), 303)
    except stripe.BillingConflict as error:
        logging.getLogger(__name__).warning("PLANET-IA Stripe Checkout blocked reason=%s", error.reason)
        label = "commercial.intro_accept" if error.reason == "intro_consent_required" else "commercial.pending"
        raise HTTPException(409, label) from None
    except stripe.BillingError:
        _operational("stripe_unavailable")
        raise HTTPException(503, "commercial.payment_unavailable") from None


@router.post("/assinatura/checkout")
def checkout(request: Request, price: int = Form(...), accept_intro: bool = Form(False)):
    return _payment(stripe.checkout, request.state.account_id, price, accept_intro)


@router.post("/assinatura/pix")
def pix_checkout(request: Request, price: int = Form(...)):
    return _payment(pix.checkout, request.state.account_id, price, locale_for(request))


@router.post("/assinatura/pix/cancelar")
def cancel_pix(request: Request):
    return _payment(pix.cancel, request.state.account_id)


@router.post("/assinatura/checkout/retomar")
def resume_checkout(request: Request):
    return _payment(stripe.resume_checkout, request.state.account_id)


@router.post("/assinatura/checkout/cancelar")
def cancel_checkout(request: Request):
    return _payment(stripe.cancel_checkout, request.state.account_id)


def _change_result(request, operation, *args):
    _no_evaluation(request.state.account_id)
    try:
        return operation(request.state.account_id, *args)
    except stripe.BillingConflict:
        raise HTTPException(409, "commercial.change_conflict") from None
    except stripe.BillingError:
        _operational("stripe_plan_change_unavailable")
        raise HTTPException(503, "commercial.payment_unavailable") from None


def _current_pix(owner):
    with get_engine().connect() as db:
        return pix_changes.eligible(billing.current_subscription(db, owner))


@router.get("/assinatura/trocar")
def change_options(request: Request):
    # Plans are chosen on the subscription page itself; keep old links working.
    with get_engine().connect() as db:
        current = billing.current_subscription(db, request.state.account_id)
        scheduled_pix = pix_changes.scheduled(db, request.state.account_id)
    if scheduled_pix and not pix_changes.eligible(current):
        return RedirectResponse(billing.offer_destination(scheduled_pix["target_plan"]), 303)
    return RedirectResponse("/assinatura#planos", 303)


@router.post("/assinatura/trocar/previsualizar")
def change_preview(request: Request, price: int = Form(...)):
    prepaid = _current_pix(request.state.account_id)
    quote = _change_result(request, pix_changes.quote if prepaid else plan_changes.quote, price)
    quote["effective"] = _timestamp(quote["effective"])
    if not prepaid:
        quote["next_bill"] = _timestamp(quote["next_bill"])
    return _render(request, "plan_change.html", {"quote": quote, "prepaid": prepaid})


@router.post("/assinatura/trocar/confirmar")
def change_confirm(request: Request, quote: str = Form(..., max_length=2048), confirm: bool = Form(False)):
    if not confirm:
        raise HTTPException(400, "commercial.renewal_confirm")
    if quote.startswith("pix:"):
        url = _change_result(request, pix_changes.confirm, quote, locale_for(request))
        if url:
            return RedirectResponse(url, 303)
        return RedirectResponse("/assinatura?aviso=troca_agendada", 303)
    result = _change_result(request, plan_changes.confirm, quote)
    notice = {"scheduled": "troca_agendada", "payment_pending": "troca_pendente"}.get(result, "troca_atualizada")
    return RedirectResponse("/assinatura?aviso=" + notice, 303)


@router.post("/assinatura/trocar/desfazer")
def change_undo(request: Request, confirm: bool = Form(False)):
    if not confirm:
        raise HTTPException(400, "commercial.renewal_confirm")
    _change_result(request, pix_changes.undo if _current_pix(request.state.account_id) else plan_changes.undo)
    return RedirectResponse("/assinatura?aviso=troca_desfeita", 303)


@router.post("/assinatura/renovacao")
def renewal(request: Request, action: Literal["cancel", "resume"] = Form(...),
            confirm: bool = Form(False)):
    if not confirm:
        raise HTTPException(400, "commercial.renewal_confirm")
    return _payment(stripe.set_renewal, request.state.account_id, action == "cancel")


@router.post("/assinatura/portal")
def portal(request: Request):
    return _payment(stripe.portal, request.state.account_id)


@router.post("/api/stripe/webhook")
@router.post("/api/stripe/webhook/live")
async def webhook(request: Request):
    endpoint_mode = "live" if request.url.path.endswith("/live") else "test"
    if stripe.mode() != endpoint_mode:
        raise HTTPException(404, "Not found")
    payload = bytearray()
    async for chunk in request.stream():
        if len(payload) + len(chunk) > 256 * 1024:
            raise HTTPException(413, "File or request too large")
        payload.extend(chunk)
    try:
        event = stripe.verify(bytes(payload), request.headers.get("stripe-signature", ""))
        kind = event.get("type")
        handler = stripe.webhook
        if isinstance(kind, str):
            if kind in pix.EVENTS:
                handler = pix.webhook
            elif kind in refunds.EVENTS:
                handler = refunds.event
            elif kind in refunds.DISPUTE_EVENTS:
                handler = refunds.dispute_event
        await run_in_threadpool(handler, event)
    except stripe.InvalidEvent:
        raise HTTPException(400, "Invalid request") from None
    except stripe.BillingError:
        await run_in_threadpool(_operational, "stripe_webhook_retry")
        raise HTTPException(503, "commercial.payment_unavailable") from None
    return {"received": True}


def _operational(code):
    with billing.transaction() as db:
        billing.audit(db, 0, "error", "stripe", {"code": code})


def _require(db, request, write=False):
    actor = request.state.account_id
    role = billing.role(db, actor)
    if role not in (("admin",) if write else ("admin", "auditor")):
        raise HTTPException(403, "Request blocked")
    return actor, role


@router.get("/admin/comercial")
def dashboard(request: Request, page: int = Query(1, ge=1, le=100_000)):
    from time import time

    with get_engine().connect() as db:
        _, role = _require(db, request)
        now, start = int(time()), billing.month_start()
        params = {"now": now, "start": start, "offset": (page - 1) * 40}
        stats = dict(db.execute(text("""SELECT count(*) registered,
            coalesce(sum(suspended),0) suspended,
            count(*) FILTER (WHERE suspended=0 AND EXISTS
            (SELECT 1 FROM account_tokens t WHERE t.account_id=accounts.id AND t.purpose='session' AND t.expires>:now)) active
            FROM accounts WHERE """ + evaluation.excluding(db, "id")), params).mappings().one())
        paid_counts = db.execute(text("""SELECT
            count(DISTINCT CASE WHEN plan IN ('monthly','annual') THEN account_id END) premium,
            count(DISTINCT CASE WHEN plan IN ('plus_monthly','plus_annual') THEN account_id END) plus
            FROM (SELECT *,row_number() OVER (PARTITION BY account_id ORDER BY checked_at DESC,period_end DESC) rn
                  FROM subscriptions WHERE status IN ('active','trialing') AND period_end>:now)
            WHERE rn=1"""), params).mappings().one()
        stats.update(paid_counts)
        stats["free"] = stats["registered"] - stats["premium"] - stats["plus"]
        stats["canceled"] = db.execute(text("""SELECT count(DISTINCT s.account_id) FROM subscriptions s
            WHERE (s.status='canceled' OR s.cancel_pending=1) AND NOT EXISTS
            (SELECT 1 FROM subscriptions newer WHERE newer.account_id=s.account_id AND newer.checked_at>s.checked_at)""")).scalar_one()
        revenue = db.execute(text("""SELECT currency,sum(CASE WHEN plan IN ('annual','plus_annual') THEN amount/12.0 ELSE amount END) minor
            FROM subscriptions WHERE status='active' AND period_end>:now AND provider='stripe' GROUP BY currency"""), params).mappings().all()
        usage = db.execute(text("""SELECT feature,model,count(*) requests, sum(provider_calls) provider_calls,sum(input_tokens) input_tokens,sum(output_tokens) output_tokens,
            sum(token_reported) reports,sum(estimated_cost) cost,count(*) FILTER(WHERE state IN ('failed','technical_failure')) errors
            FROM ai_meter WHERE created_at>=:start GROUP BY feature,model ORDER BY requests DESC"""), params).mappings().all()
        costs = sum(row["cost"] for row in usage)
        brl = next((row["minor"] / 100 for row in revenue if row["currency"] == "BRL"), 0)
        buying_other_currency = any(row["currency"] != "BRL" for row in revenue)
        users = db.execute(text("""SELECT id,email,commercial_role,suspended FROM accounts
            ORDER BY id DESC LIMIT 41 OFFSET :offset"""), params).mappings().all()
        history = db.execute(text("""SELECT account_id,kind,status,received_at FROM billing_events
            ORDER BY received_at DESC LIMIT 30""")).mappings().all()
        audit = db.execute(text("""SELECT actor,action,target,details,created_at FROM commercial_audit
            ORDER BY id DESC LIMIT 40""")).mappings().all()
        prices = db.execute(text("""SELECT market,plan,currency,amount,stripe_price,enabled
            FROM commercial_prices WHERE enabled=1 ORDER BY market,plan""")).mappings().all()
        config = billing.rules(db).model_dump()
        pix_conflicts = db.execute(text("""SELECT id, account_id, plan, amount, created, payment_intent
            FROM pix_orders WHERE state='conflict' ORDER BY created LIMIT 40""")).mappings().all()
        pix_paid = db.execute(text("""SELECT id, account_id, plan, amount, created, paid_until, payment_intent
            FROM pix_orders WHERE state='paid' ORDER BY created DESC LIMIT 40""")).mappings().all()
        disputes = db.execute(text("""SELECT id, account_id, amount, currency, reason, status, updated
            FROM payment_disputes ORDER BY status IN ('won','lost','warning_closed'), updated DESC LIMIT 40""")).mappings().all()
        unmapped = db.execute(text("""SELECT a.target, max(a.created_at) AS recorded
            FROM commercial_audit a WHERE a.action='stripe.unmapped'
            AND NOT EXISTS (SELECT 1 FROM commercial_audit r WHERE r.target=a.target AND r.action='stripe.recovered')
            GROUP BY a.target ORDER BY recorded DESC LIMIT 40""")).mappings().all()
        introduction_video = billing.introduction_video(db) if role == "admin" else None
        pix_diagnostics = pix.diagnostics(db)
        evaluations = [{"id": i, "until": day.isoformat(),
                        "email": db.execute(text("SELECT email FROM accounts WHERE id=:id"), {"id": i}).scalar()}
                       for i in evaluation.listed_ids(db) if (day := billing.evaluation_until(db, i))]
    return _render(request, "commercial_admin.html", {
        "editable": role == "admin", "evaluations": evaluations, "introduction_video": introduction_video, "stats": stats, "revenue": revenue, "usage": usage, "cost_brl": costs / 1e6,
        "margin_brl": None if buying_other_currency else brl - costs / 1e6,
        "margin_percent": (brl - costs / 1e6) / brl if brl > 0 and not buying_other_currency else None,
        "users": users[:40], "history": history, "pix_conflicts": pix_conflicts,
        "pix_paid": pix_paid, "pix_diagnostics": pix_diagnostics, "disputes": disputes, "unmapped": unmapped, "pix_refunds": pix.refunds_enabled(), "test_mode": stripe.mode() == "test", "audit": audit, "prices": prices, "config": config,
        "currencies": CURRENCIES, "page": page, "more": len(users) > 40, "timestamp": _timestamp,
    })


@router.post("/admin/comercial/configuracao")
async def edit_rules(request: Request):
    form = await request.form()
    knobs = billing.Rules.model_fields
    try:
        candidate = billing.Rules.model_validate({
            key: form.get(key, "false") if field.annotation is bool else form.get(key)
            for key, field in knobs.items()
        })
    except ValidationError:
        raise HTTPException(400, "Invalid request") from None

    def save():
        with billing.transaction() as db:
            actor, _ = _require(db, request, write=True)
            db.execute(text("UPDATE commercial_rules SET payload=:payload WHERE id=1"), {"payload": candidate.model_dump_json()})
            billing.audit(db, actor, "rules.edit", "rules", candidate.model_dump())

    await run_in_threadpool(save)
    return RedirectResponse("/admin/comercial", 303)


@router.post("/admin/comercial/preco")
def edit_price(request: Request, market: str = Form(..., pattern=markets.PATTERN),
               plan: Literal["monthly", "annual", "plus_monthly", "plus_annual"] = Form(...), currency: str = Form(...),
               amount: int = Form(..., ge=1, le=99_999_999), stripe_price: str = Form("", max_length=100),
               enabled: bool = Form(False)):
    if currency not in CURRENCIES or (stripe_price and not re.fullmatch(r"price_[A-Za-z0-9]+", stripe_price)):
        raise HTTPException(400, "Invalid request")
    with billing.transaction() as db:
        actor, _ = _require(db, request, write=True)
        if market in markets.MARKETS and currency != markets.MARKETS[market]:
            raise HTTPException(400, "Invalid request")
        try:
            billing.put_price(db, actor, market, plan, currency, amount, stripe_price or None, enabled)
        except ValueError:
            raise HTTPException(409, "commercial.immutable_price") from None
    if enabled and not stripe_price:
        # Without a Price ID, create the matching Stripe price and map it.
        with get_engine().connect() as db:
            row = db.execute(text("""SELECT id FROM commercial_prices WHERE market=:market AND plan=:plan
                AND enabled=1 AND stripe_price IS NULL"""), {"market": market, "plan": plan}).scalar()
        try:
            if row:
                stripe.sync_catalog(only=row)
        except stripe.BillingError:
            _operational("stripe_catalog_sync_unavailable")
    return RedirectResponse("/admin/comercial", 303)


@router.post("/admin/comercial/contas/{owner}")
def edit_account(request: Request, owner: int, role: Literal["member", "auditor", "admin"] = Form(...),
                 suspended: bool = Form(False)):
    with billing.transaction() as db:
        actor, _ = _require(db, request, write=True)
        if actor == owner and (role != "admin" or suspended):
            raise HTTPException(409, "commercial.self_role")
        target = db.execute(text("SELECT commercial_role,email_verified FROM accounts WHERE id=:owner"),
                            {"owner": owner}).first()
        if target and role != "member" and accounts.verification_required() and not target.email_verified:
            raise HTTPException(409, "privacy.required")
        result = db.execute(text("""UPDATE accounts SET commercial_role=:role,suspended=:suspended WHERE id=:owner"""),
                            {"role": role, "suspended": int(suspended), "owner": owner})
        if not result.rowcount:
            raise HTTPException(404, "Not found")
        if suspended or role != target.commercial_role:
            db.execute(text("DELETE FROM account_tokens WHERE account_id=:owner"), {"owner": owner})
        billing.audit(db, actor, "account.edit", owner, {"role": role, "suspended": suspended})
    return RedirectResponse("/admin/comercial", 303)


@router.post("/admin/comercial/contas/{owner}/creditos")
def grant_credits(request: Request, owner: int, quantity: int = Form(..., ge=1, le=100_000)):
    with billing.transaction() as db:
        actor, _ = _require(db, request, write=True)
        if not billing.rules(db).plus_credits_enabled or billing.tier(billing.active_plan(db, owner)) != "plus":
            raise HTTPException(409, "commercial.credits_plus")
        billing.add_credits(db, owner, quantity)
        billing.audit(db, actor, "credits.grant", owner, {"quantity": quantity})
    return RedirectResponse("/admin/comercial", 303)

@router.post("/admin/comercial/video")
def edit_video(request: Request, url: str = Form("", max_length=2048)):
    url = url.strip()
    with billing.transaction() as db:
        actor, _ = _require(db, request, write=True)
        if url:
            try:
                parts = urlsplit(url)
                valid = (parts.scheme == "https" and parts.hostname and parts.username is None
                         and parts.port in (None, 443) and not parts.fragment
                         and not any(c.isspace() or ord(c) < 32 or c == "\\" for c in url)
                         and parts.path.lower().endswith((".mp4", ".webm")))
            except ValueError:
                valid = False
            if not valid:
                raise HTTPException(400, "intro.invalid")
        billing.set_introduction_video(db, actor, url)
    return RedirectResponse("/admin/comercial", 303)


@router.post("/admin/comercial/pix/{order}/reembolso")
def refund_pix(request: Request, order: str, confirm: bool = Form(False)):
    if not re.fullmatch(r"[0-9a-f]{32}|[0-9a-f]{64}", order):
        raise HTTPException(404, "Not found")
    if not confirm:
        raise HTTPException(400, "support.refund_confirm")
    with get_engine().connect() as db:
        actor, _ = _require(db, request, write=True)
    try:
        pix.admin_refund(actor, order)
    except stripe.BillingConflict:
        raise HTTPException(409, "commercial.refund_unavailable") from None
    except stripe.BillingError:
        _operational("stripe_refund_unavailable")
        raise HTTPException(503, "commercial.payment_unavailable") from None
    return RedirectResponse("/admin/comercial", 303)


@router.post("/admin/comercial/stripe/{subscription}/reconciliar")
def recover_stripe_subscription(request: Request, subscription: str):
    with get_engine().connect() as db:
        actor, _ = _require(db, request, write=True)
    try:
        stripe.recover_unmapped(actor, subscription)
    except stripe.BillingConflict:
        raise HTTPException(409, "commercial.change_conflict") from None
    except stripe.BillingError:
        _operational("stripe_webhook_retry")
        raise HTTPException(503, "commercial.payment_unavailable") from None
    return RedirectResponse("/admin/comercial", 303)
