"""Owner management centre, served only on the separate admin domain.

Every figure is labelled by origin: ``real`` (recorded by an integration or by
the owner), ``estimado`` (derived from recorded events and current prices) or
``projetado`` (future, from active subscriptions). Nothing is invented: where no
integration records a value, the page says so and offers manual entry.
"""

from datetime import date, datetime, timedelta, timezone
import csv
import io
import os
import re
import shutil
from time import time
from xml.sax.saxutils import escape
from urllib.parse import urlencode
import zipfile

from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import text

from plantia import commercial as billing, evaluation, funnel, origin, refunds
from plantia.database import get_engine
from plantia.services import pix, stripe_billing as stripe

router = APIRouter()

CATEGORIES = {
    "railway": "Railway (hospedagem)", "gemini": "Gemini (IA)", "resend": "Resend (e-mail)",
    "stripe": "Taxas Stripe", "dominios": "Domínios", "publicidade": "Publicidade",
    "impostos": "Impostos", "outros": "Outros serviços e despesas",
}
# Fees and taxes reduce net revenue; counting them again as operating expenses
# would deduct them twice.
DEDUCTIONS = {"stripe", "impostos"}
KINDS = {"fixa": "Fixa", "variavel": "Variável"}
GROUPS = {"dia": "Dia", "semana": "Semana", "mes": "Mês", "ano": "Ano"}
SECTIONS = ("visao", "financeiro", "custos", "comercial", "marketing", "suporte", "tecnico")
TZ = timezone(timedelta(hours=-3))  # Brasília, for period boundaries and labels


def _require(db, request, write=False):
    role = billing.role(db, request.state.account_id)
    if role not in (("admin",) if write else ("admin", "auditor")):
        raise HTTPException(403, "Request blocked")
    return role


def brl(cents):
    value = f"{abs(cents) / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("-R$ " if cents < 0 else "R$ ") + value


def _day(ts):
    return datetime.fromtimestamp(ts, TZ).strftime("%d/%m/%Y") if ts else "—"


def _parse_day(value, fallback):
    try:
        return date.fromisoformat(value) if value else fallback
    except ValueError:
        return fallback


def _period(de, ate):
    today = datetime.now(TZ).date()
    start = _parse_day(de, today.replace(day=1))
    end = _parse_day(ate, today)
    if end < start:
        start, end = end, start
    to_ts = lambda d: int(datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp())
    return to_ts(start), to_ts(end + timedelta(days=1)), start.isoformat(), end.isoformat()


def _active(db, now):
    """Current paid access per account (latest snapshot), as the commercial panel counts it."""
    return db.execute(text("""SELECT account_id,plan,provider,amount,currency,period_end,cancel_pending FROM (
        SELECT *,row_number() OVER (PARTITION BY account_id ORDER BY checked_at DESC,period_end DESC) rn
        FROM subscriptions WHERE status IN ('active','trialing') AND period_end>:now) WHERE rn=1"""),
        {"now": now}).mappings().all()


def _monthly(row):
    return row["amount"] / 12 if row["plan"].endswith("annual") else row["amount"]


def payments(db, start, end):
    """Money received in [start, end). Pix orders and card invoices are the amounts
    actually charged; card events recorded before invoices were kept are estimated
    from the subscription's price."""
    rows = [dict(r, method="Pix", origin="real") for r in db.execute(text("""
        SELECT created AS at, account_id, plan, amount, 'BRL' AS currency, state
        FROM pix_orders WHERE state IN ('paid','refunded') AND created>=:s AND created<:e"""),
        {"s": start, "e": end}).mappings()]
    rows += [dict(r, method="Cartão", origin="real", state="paid") for r in db.execute(text("""
        SELECT i.paid_at AS at, i.account_id, coalesce(s.plan, '') AS plan, i.amount, i.currency
        FROM card_invoices i LEFT JOIN subscriptions s ON s.provider='stripe' AND s.external_id=i.subscription
        WHERE i.paid_at>=:s AND i.paid_at<:e AND i.amount>0"""), {"s": start, "e": end}).mappings()]
    rows += [dict(r, method="Cartão", origin="estimado", state="paid") for r in db.execute(text("""
        SELECT e.received_at AS at, e.account_id, s.plan, s.amount, s.currency
        FROM billing_events e JOIN subscriptions s ON s.provider='stripe' AND s.account_id=e.account_id
            AND s.external_id=(SELECT external_id FROM subscriptions WHERE provider='stripe'
                AND account_id=e.account_id ORDER BY checked_at DESC LIMIT 1)
        WHERE e.kind='invoice.paid' AND e.received_at>=:s AND e.received_at<:e AND s.amount>0
            AND NOT EXISTS (SELECT 1 FROM card_invoices i WHERE i.event_id=e.event_id)"""),
        {"s": start, "e": end}).mappings()]
    return sorted(rows, key=lambda r: r["at"], reverse=True)


def foreign_totals(rows):
    """Card charges in the customer's local currency: shown apart, never added to R$."""
    totals = {}
    for row in rows:
        if row["currency"] != "BRL":
            totals[row["currency"]] = totals.get(row["currency"], 0) + row["amount"]
    return sorted(totals.items())


def expenses(db, start=None, end=None):
    query = "SELECT * FROM owner_expenses WHERE deleted=0"
    params = {}
    if start is not None:
        query += " AND due>=:s AND due<:e"
        params = {"s": start, "e": end}
    return db.execute(text(query + " ORDER BY due DESC, id DESC"), params).mappings().all()


def finance(db, start, end):
    received = payments(db, start, end)
    refund_rows = db.execute(text("""SELECT upper(coalesce(currency,'BRL')) currency, sum(amount) amount FROM refund_cases
        WHERE status='resolved' AND refund IS NOT NULL AND coalesce(approved_at,requested)>=:s
        AND coalesce(approved_at,requested)<:e GROUP BY 1"""), {"s": start, "e": end}).mappings().all()
    refunds_card = sum(r["amount"] for r in refund_rows if r["currency"] == "BRL")
    refunds_pix = sum(r["amount"] for r in received if r["method"] == "Pix" and r["state"] == "refunded")
    dispute_rows = db.execute(text("""SELECT upper(currency) currency, sum(amount) amount FROM payment_disputes
        WHERE status='lost' AND updated>=:s AND updated<:e GROUP BY 1"""), {"s": start, "e": end}).mappings().all()
    disputes = sum(r["amount"] for r in dispute_rows if r["currency"] == "BRL")
    costs = expenses(db, start, end)
    by_cat = {}
    for row in costs:
        by_cat[row["category"]] = by_cat.get(row["category"], 0) + row["amount"]
    brl = [r for r in received if r["currency"] == "BRL"]
    real = sum(r["amount"] for r in brl if r["origin"] == "real")
    estimated = sum(r["amount"] for r in brl if r["origin"] == "estimado")
    gross = real + estimated
    deductions = sum(v for k, v in by_cat.items() if k in DEDUCTIONS)
    net = gross - refunds_card - refunds_pix - disputes - deductions
    operating = sum(v for k, v in by_cat.items() if k not in DEDUCTIONS)
    return {
        "payments": received, "gross": gross, "gross_real": real, "gross_estimated": estimated,
        "foreign": foreign_totals(received),
        # Other currencies are listed apart and never subtracted from R$ totals.
        "foreign_refunds": sorted((r["currency"], r["amount"]) for r in refund_rows if r["currency"] != "BRL"),
        "foreign_disputes": sorted((r["currency"], r["amount"]) for r in dispute_rows if r["currency"] != "BRL"),
        "refunds": refunds_card + refunds_pix, "disputes": disputes, "fees": by_cat.get("stripe", 0),
        "taxes": by_cat.get("impostos", 0), "net": net, "operating": operating, "result": net - operating,
        "expenses": costs, "by_category": by_cat,
        "paid": sum(r["amount"] for r in costs if r["paid_at"]),
        "pending": sum(r["amount"] for r in costs if not r["paid_at"]),
    }


def _bucket(ts, group):
    d = datetime.fromtimestamp(ts, TZ).date()
    if group == "dia":
        return d.strftime("%d/%m")
    if group == "semana":
        monday = d - timedelta(days=d.weekday())
        return "sem " + monday.strftime("%d/%m")
    if group == "ano":
        return str(d.year)
    return d.strftime("%m/%Y")


def series(rows, group, value=lambda r: r["amount"]):
    out = {}
    for row in sorted(rows, key=lambda r: r["at"]):
        key = _bucket(row["at"], group)
        out[key] = out.get(key, 0) + value(row)
    return list(out.items())


def _months_back(n):
    today = datetime.now(TZ).date().replace(day=1)
    first = today
    for _ in range(n - 1):
        first = (first - timedelta(days=1)).replace(day=1)
    return int(datetime(first.year, first.month, 1, tzinfo=TZ).timestamp())


def _first_paid(db):
    """First paid moment per account (card invoice or Pix order): new paying customers."""
    return db.execute(text("""SELECT account_id, min(at) AS at FROM (
        SELECT account_id, received_at AS at FROM billing_events WHERE kind='invoice.paid' AND account_id IS NOT NULL
        UNION ALL SELECT account_id, created AS at FROM pix_orders WHERE state IN ('paid','refunded'))
        GROUP BY account_id""")).mappings().all()


def overview(db):
    now = int(time())
    active = _active(db, now)
    users = db.execute(text("""SELECT count(*) total, coalesce(sum(email_verified),0) verified,
        count(created_at) dated FROM accounts WHERE """ + evaluation.excluding(db, "id"))).mappings().one()
    paying = len(active)
    mrr = sum(_monthly(r) for r in active if r["currency"] == "BRL")
    plans = {}
    for row in active:
        plans[row["plan"]] = plans.get(row["plan"], 0) + 1
    month_start, month_end, *_ = _period(None, None)
    month = finance(db, month_start, month_end)
    last30 = now - 30 * 86400
    first_paid = _first_paid(db)
    new_paying = sum(1 for r in first_paid if r["at"] >= last30)
    new_users = db.execute(text("SELECT count(*) FROM accounts WHERE created_at>=:t AND " + evaluation.excluding(db, "id")),
                           {"t": last30}).scalar()
    cancellations = db.execute(text("""SELECT count(DISTINCT account_id) FROM billing_events
        WHERE kind='customer.subscription.deleted' AND received_at>=:t"""), {"t": last30}).scalar()
    year_start = _months_back(12)
    revenue12 = series([r for r in payments(db, year_start, now + 1) if r["currency"] == "BRL"], "mes")
    paying12 = series([{"at": r["at"], "amount": 1} for r in first_paid if r["at"] >= year_start], "mes")
    return {
        "users": users["total"], "verified": users["verified"], "dated_users": users["dated"],
        "paying": paying, "free": users["total"] - paying, "plans": plans, "mrr": round(mrr),
        "month": month, "new_paying": new_paying, "new_users": new_users,
        "sales_count": len(month["payments"]),
        "conversion": paying / users["total"] if users["total"] else None,
        "churn": cancellations / (paying + cancellations) if paying + cancellations else None,
        "cancellations": cancellations, "revenue12": revenue12, "paying12": paying12,
        "forecast": sum(r["amount"] for r in active if r["provider"] == "stripe" and not r["cancel_pending"]
                        and r["period_end"] <= now + 30 * 86400 and r["currency"] == "BRL"),
        "forecast_foreign": foreign_totals([r for r in active if r["provider"] == "stripe" and not r["cancel_pending"]
                                            and r["period_end"] <= now + 30 * 86400]),
        "mrr_foreign": [(code, round(value)) for code, value in foreign_totals(
            [dict(r, amount=_monthly(r)) for r in active])],
    }


def ai_costs(db, start, end):
    rows = db.execute(text("""SELECT feature, count(*) requests, coalesce(sum(provider_calls),0) calls,
        coalesce(sum(estimated_cost),0) cost, count(DISTINCT account_id) users,
        count(*) FILTER (WHERE state IN ('failed','technical_failure')) errors
        FROM ai_meter WHERE created_at>=:s AND created_at<:e GROUP BY feature ORDER BY requests DESC"""),
        {"s": start, "e": end}).mappings().all()
    rules = billing.rules(db)
    configured = bool(rules.request_micro_brl or rules.input_per_million_micro_brl or rules.output_per_million_micro_brl)
    requests = sum(r["requests"] for r in rows)
    cost_cents = sum(r["cost"] for r in rows) / 10_000  # micro BRL -> centavos
    return {"rows": rows, "configured": configured, "requests": requests, "cost": round(cost_cents),
            "per_request": cost_cents / requests if requests else None,
            "users": db.execute(text("SELECT count(DISTINCT account_id) FROM ai_meter WHERE created_at>=:s AND created_at<:e"),
                                {"s": start, "e": end}).scalar()}


def commercial_view(db, start, end):
    now = int(time())
    kinds = dict(db.execute(text("""SELECT kind, count(*) FROM billing_events
        WHERE received_at>=:s AND received_at<:e GROUP BY kind"""), {"s": start, "e": end}).all())
    first = {r["account_id"] for r in _first_paid(db) if start <= r["at"] < end}
    pix_new = db.execute(text("""SELECT count(*) FROM pix_orders WHERE state IN ('paid','refunded')
        AND created>=:s AND created<:e AND renews IS NULL"""), {"s": start, "e": end}).scalar()
    pix_renew = db.execute(text("""SELECT count(*) FROM pix_orders WHERE state IN ('paid','refunded')
        AND created>=:s AND created<:e AND renews IS NOT NULL"""), {"s": start, "e": end}).scalar()
    card_paid = kinds.get("invoice.paid", 0)
    card_new = kinds.get("customer.subscription.created", 0)
    return {
        "active": _active(db, now),
        "new": len(first), "card_new": card_new, "pix_new": pix_new,
        "renewals": max(card_paid - card_new, 0) + pix_renew,
        "cancellations": kinds.get("customer.subscription.deleted", 0),
        "cancel_pending": db.execute(text("""SELECT count(*) FROM subscriptions WHERE status IN ('active','trialing')
            AND period_end>:now AND cancel_pending=1"""), {"now": now}).scalar(),
        "failed": kinds.get("invoice.payment_failed", 0),
        "overdue": db.execute(text("""SELECT count(*) FROM subscriptions WHERE status IN ('past_due','unpaid','incomplete')
            OR (status IN ('active','trialing') AND period_end<=:now)"""), {"now": now}).scalar(),
        "pix_expired": db.execute(text("""SELECT count(*) FROM pix_orders WHERE state='expired'
            AND created>=:s AND created<:e"""), {"s": start, "e": end}).scalar(),
        "prices": db.execute(text("""SELECT market,plan,currency,amount,stripe_price IS NOT NULL mapped
            FROM commercial_prices WHERE enabled=1 ORDER BY market,amount""")).mappings().all(),
        "coupon": bool(stripe.premium_intro_coupon()),
        "coupon_intl": bool(stripe.premium_intro_coupon("INTL")),
        "history": db.execute(text("""SELECT account_id,kind,status,received_at FROM billing_events
            ORDER BY received_at DESC LIMIT 40""")).mappings().all(),
    }


def marketing_view(db, start, end, fin):
    ads = [r for r in fin["expenses"] if r["category"] == "publicidade"]
    campaigns = {}
    for row in ads:
        name = row["campaign"] or "Sem campanha"
        campaigns[name] = campaigns.get(name, 0) + row["amount"]
    spend = sum(campaigns.values())
    new = sum(1 for r in _first_paid(db) if start <= r["at"] < end)
    return {"campaigns": sorted(campaigns.items(), key=lambda x: -x[1]), "spend": spend, "new": new,
            "cac": spend / new if new and spend else None,
            "roi": (fin["gross"] - spend) / spend if spend else None, "ads": ads,
            "origin_enabled": origin.enabled(),
            "origin": origin.report(db, start, end, {r["account_id"] for r in _active(db, int(time()))})}


def support_view(db):
    statuses = dict(db.execute(text("SELECT status, count(*) FROM support_tickets GROUP BY status")).all())
    latest = db.execute(text("""SELECT id,category,status,created,updated,first_reply FROM support_tickets
        ORDER BY updated DESC LIMIT 25""")).mappings().all()
    return {"open": statuses.get("", 0) + statuses.get("open", 0), "pending": statuses.get("pending", 0),
            "resolved": statuses.get("resolved", 0), "latest": latest}


def _mask(email):
    name, _, domain = (email or "").partition("@")
    return (name[:2] + "***@" + domain) if domain else "***"


# Why an identification or other AI request did not complete, in plain words.
FAILURE_REASONS = {
    "botany.inconclusive": ("Foto sem identificação segura", "A IA respondeu, mas não reconheceu a planta com confiança "
                            "(foto escura, desfocada, distante ou sem planta). Comportamento esperado; não desconta da franquia."),
    "request_or_result_rejected": ("Pedido ou resultado recusado", "Registro anterior ao detalhamento. Na identificação, "
                                   "quase sempre é foto sem identificação segura."),
    "provider_or_processing_failure": ("Falha técnica", "Registro anterior ao detalhamento: a IA não respondeu ou a resposta "
                                       "não pôde ser processada. Se a IA respondeu, a consulta foi devolvida à franquia."),
    "abandoned_reservation": ("Consulta interrompida", "A conexão caiu antes do fim; a reserva foi liberada automaticamente."),
    "GeminiUnavailable": ("IA indisponível", "A chave da IA não estava disponível ou o provedor não respondeu."),
    "ValueError": ("Resposta inválida da IA", "A IA respondeu em formato inesperado; a consulta não foi cobrada."),
    "ValidationError": ("Resposta incompleta da IA", "A resposta veio sem campos obrigatórios; a consulta não foi cobrada."),
    "ServerError": ("Provedor de IA instável", "O Google Gemini respondeu com erro interno ou sobrecarga após novas tentativas."),
    "ClientError": ("Pedido recusado pelo provedor", "O Google Gemini recusou o pedido (cota, chave ou imagem não aceita)."),
}


def failure_reason(code):
    code = code or ""
    title, detail = FAILURE_REASONS.get(code.split(":")[0], ("Falha técnica", "Erro não classificado."))
    if code.startswith("ClientError:429"):
        title, detail = "Limite do provedor de IA", "O Google Gemini limitou a quantidade de pedidos naquele momento."
    elif code.startswith(("ServerError:503", "ServerError:500")):
        title = "Provedor de IA sobrecarregado"
    return title, detail


def ai_failures(db, since):
    rows = db.execute(text("""SELECT id, feature, created_at, state, error_code, provider_calls, model,
        input_tokens + output_tokens tokens FROM ai_meter WHERE created_at>=:t
        AND state IN ('failed','technical_failure') ORDER BY id DESC LIMIT 50"""), {"t": since}).mappings().all()
    return [dict(r, reason=failure_reason(r["error_code"] or ("request_or_result_rejected" if r["state"] == "failed"
                                                               else "provider_or_processing_failure"))) for r in rows]


def flags(db):
    """Operational switches with their state and the reason, naming settings but never their values."""
    mode = stripe.mode()
    live = mode == "live"
    rows = [("Modo da Stripe", "cobranças reais" if live else "testes (sandbox)",
             "Produção cobra de verdade." if live else "Ambiente de testes: nenhum cartão é cobrado.")]
    card = os.getenv("PLANET_STRIPE_LIVE_ENABLED") == "1"
    rows.append(("Cobrança por cartão (live)", "ligada" if card else "desligada",
                 "Assinaturas por cartão liberadas." if card else
                 ("Desligada de propósito: o staging nunca pode cobrar." if not live else
                  "Falta PLANET_STRIPE_LIVE_ENABLED=1.")))
    diag = pix.diagnostics(db)
    rows.append(("Pix", "disponível" if pix.enabled() else "desligado",
                 "Clientes podem pagar por Pix." if pix.enabled() else
                 ("Desligado de propósito até a validação no sandbox e a sua autorização. "
                  if live else "") + ("Falta: " + ", ".join(diag["issues"]) + "." if diag["issues"] else "")))
    rows.append(("Reembolsos de Pix pelo painel", "ligados" if pix.refunds_enabled() else "desligados",
                 "O botão de reembolso de Pix funciona no painel comercial." if pix.refunds_enabled() else
                 "Só faz sentido com Pix ligado; exige PLANET_REFUNDS_LIVE_ENABLED=1. "
                 "Enquanto isso, reembolsos são feitos no painel da Stripe."))
    auto = refunds._enabled()
    rows.append(("Reembolso automático de arrependimento", "ligado" if auto else "desligado",
                 "Pedidos aprovados são devolvidos automaticamente pela Stripe." if auto else
                 "Pedidos de reembolso chegam ao suporte e você decide; a devolução é feita no painel da Stripe. "
                 + ("Para automatizar: PLANET_REFUNDS_LIVE_ENABLED=1." if live else
                    "No staging: PLANET_REFUNDS_SANDBOX_ENABLED=1.")))
    email = all(os.getenv(k, "").strip() for k in ("PLANET_PUBLIC_ORIGIN", "PLANET_RESEND_API_KEY", "PLANET_RESEND_FROM"))
    rows.append(("E-mail (Resend)", "configurado" if email else "NÃO configurado",
                 "Confirmação, recuperação de senha e códigos do painel." if email else
                 "Sem e-mail não há confirmação de conta, recuperação de senha nem acesso ao painel."))
    google = bool(os.getenv("PLANET_GOOGLE_CLIENT_ID") and os.getenv("PLANET_GOOGLE_CLIENT_SECRET"))
    rows.append(("Login Google", "configurado" if google else "não configurado",
                 "Botão \"Entrar com Google\" disponível." if google else "Falta o ID ou o segredo do cliente Google."))
    verify = os.getenv("PLANET_REQUIRE_VERIFIED_EMAIL") == "1"
    rows.append(("Confirmação de e-mail obrigatória", "sim" if verify else "não",
                 "Exigida antes de pagar e para acessar o painel." if verify else "Recomendado ligar em produção."))
    gemini = bool(os.getenv("GEMINI_API_KEY"))
    rows.append(("IA (Gemini)", "configurada" if gemini else "NÃO configurada",
                 "Identificação de plantas ativa." if gemini else "Sem a chave, a identificação fica indisponível."))
    return rows


def technical_view(db):
    data = os.getenv("PLANET_DATA_DIR", "")
    database = os.path.join(data, "plantia.db") if data else ""
    try:
        disk = shutil.disk_usage(data) if data else None
    except OSError:
        disk = None
    now = int(time())
    return {
        "database_mb": os.path.getsize(database) / 1e6 if database and os.path.exists(database) else None,
        "disk": disk,
        "version": (os.getenv("RAILWAY_GIT_COMMIT_SHA") or "")[:7] or "indisponível",
        "environment": os.getenv("RAILWAY_ENVIRONMENT_NAME") or os.getenv("PLANET_DEPLOYMENT") or "local",
        "flags": flags(db),
        "ai_failures": ai_failures(db, now - 7 * 86400),
        "errors": db.execute(text("""SELECT action,target,details,created_at FROM commercial_audit
            WHERE action='error' OR action LIKE '%conflict%' ORDER BY id DESC LIMIT 20""")).mappings().all(),
        "audit": db.execute(text("""SELECT actor,action,target,created_at FROM commercial_audit
            WHERE action<>'error' ORDER BY id DESC LIMIT 40""")).mappings().all(),
        "staff": [dict(r, email=_mask(r["email"])) for r in db.execute(text("""SELECT id,email,commercial_role,
            email_verified,suspended FROM accounts WHERE commercial_role IN ('admin','auditor') ORDER BY id""")).mappings()],
    }


def _render(request, section, context):
    from plantia.api.routes import templates
    public = os.getenv("PLANET_PUBLIC_ORIGIN", "").strip().rstrip("/") or "/"
    return templates.TemplateResponse(request, "owner.html", {
        "section": section, "brl": brl, "day": _day, "hour": lambda ts: datetime.fromtimestamp(ts, TZ).strftime("%H:%M") if ts else "",
        "iso": lambda ts: datetime.fromtimestamp(ts, TZ).date().isoformat(), "categories": CATEGORIES, "kinds": KINDS,
        "groups": GROUPS, "public_origin": public, **context})


@router.get("/admin")
def admin_home():
    return RedirectResponse("/admin/central", 303)


@router.get("/admin/central")
def central(request: Request):
    with get_engine().connect() as db:
        role = _require(db, request)
        data = overview(db)
        ai = ai_costs(db, *_period(None, None)[:2])
        support = support_view(db)
    return _render(request, "visao", {"role": role, "o": data, "ai": ai, "support": support})


def _filters(de, ate, agrupar):
    start, end, de, ate = _period(de, ate)
    return start, end, {"de": de, "ate": ate, "agrupar": agrupar if agrupar in GROUPS else "dia"}


@router.get("/admin/central/financeiro")
def financial(request: Request, de: str = "", ate: str = "", agrupar: str = "dia", editar: int = 0):
    start, end, filters = _filters(de, ate, agrupar)
    with get_engine().connect() as db:
        role = _require(db, request)
        fin = finance(db, start, end)
        editing = db.execute(text("SELECT * FROM owner_expenses WHERE id=:id AND deleted=0"),
                             {"id": editar}).mappings().first() if editar else None
    return _render(request, "financeiro", {"role": role, "f": fin, "filters": filters, "editing": editing,
                                           "chart": series([r for r in fin["payments"] if r["currency"] == "BRL"], filters["agrupar"])})


@router.get("/admin/central/custos")
def costs(request: Request, de: str = "", ate: str = ""):
    start, end, filters = _filters(de, ate, "mes")
    with get_engine().connect() as db:
        role = _require(db, request)
        fin = finance(db, start, end)
        ai = ai_costs(db, start, end)
        paying = len(_active(db, int(time())))
    total = sum(fin["by_category"].values()) + ai["cost"]
    return _render(request, "custos", {"role": role, "f": fin, "ai": ai, "filters": filters, "total": total,
                                       "per_client": total / paying if paying else None, "paying": paying})


@router.get("/admin/central/comercial")
def commercial_page(request: Request, de: str = "", ate: str = ""):
    start, end, filters = _filters(de, ate, "mes")
    with get_engine().connect() as db:
        role = _require(db, request)
        data = commercial_view(db, start, end)
        users = db.execute(text("SELECT count(*) FROM accounts WHERE " + evaluation.excluding(db, "id"))).scalar()
    return _render(request, "comercial", {"role": role, "c": data, "filters": filters, "users": users})


@router.get("/admin/central/marketing")
def marketing(request: Request, de: str = "", ate: str = ""):
    start, end, filters = _filters(de, ate, "mes")
    with get_engine().connect() as db:
        role = _require(db, request)
        fin = finance(db, start, end)
        data = marketing_view(db, start, end, fin)
    return _render(request, "marketing", {"role": role, "m": data, "f": fin, "filters": filters})


@router.get("/admin/central/suporte")
def support_page(request: Request):
    with get_engine().connect() as db:
        role = _require(db, request)
        data = support_view(db)
    return _render(request, "suporte", {"role": role, "s": data})


@router.get("/admin/central/tecnico")
def technical(request: Request):
    with get_engine().connect() as db:
        role = _require(db, request)
        data = technical_view(db)
    return _render(request, "tecnico", {"role": role, "t": data})


def _cents(value):
    cleaned = value.strip().replace("R$", "").replace(" ", "")
    if "," in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    if not re.fullmatch(r"\d{1,9}(\.\d{1,2})?", cleaned):
        raise HTTPException(400, "Valor inválido. Use, por exemplo, 49,90.")
    return round(float(cleaned) * 100)


def _expense_fields(kind, category, description, amount, due, paid, campaign):
    if kind not in KINDS or category not in CATEGORIES:
        raise HTTPException(400, "Escolha o tipo e a categoria.")
    description = description.strip()
    if not 1 <= len(description) <= 200:
        raise HTTPException(400, "Descreva a despesa (até 200 caracteres).")
    day = _parse_day(due, None)
    if day is None:
        raise HTTPException(400, "Informe a data de vencimento.")
    due_ts = int(datetime(day.year, day.month, day.day, 12, tzinfo=TZ).timestamp())
    return {"kind": kind, "category": category, "description": description, "amount": _cents(amount),
            "due": due_ts, "paid": paid, "campaign": campaign.strip()[:80] or None}


def _back(de, ate, notice):
    query = f"?aviso={notice}" + (f"&de={de}&ate={ate}" if de and ate else "")
    return RedirectResponse("/admin/central/financeiro" + query + "#despesas", 303)


@router.post("/admin/central/despesas")
def add_expense(request: Request, kind: str = Form(...), category: str = Form(...),
                description: str = Form(..., max_length=200), amount: str = Form(..., max_length=20),
                due: str = Form(...), paid: bool = Form(False), campaign: str = Form("", max_length=80),
                de: str = Form(""), ate: str = Form("")):
    data = _expense_fields(kind, category, description, amount, due, paid, campaign)
    now = int(time())
    with billing.transaction() as db:
        _require(db, request, write=True)
        identifier = db.execute(text("""INSERT INTO owner_expenses(kind,category,description,amount,due,paid_at,
            campaign,created_by,created_at,updated_at) VALUES (:kind,:category,:description,:amount,:due,:paid_at,
            :campaign,:actor,:now,:now)"""), {**data, "paid_at": now if paid else None,
                                              "actor": request.state.account_id, "now": now}).lastrowid
        billing.audit(db, request.state.account_id, "expense.create", str(identifier),
                      {"category": category, "amount": data["amount"]})
    return _back(de, ate, "despesa_salva")


@router.post("/admin/central/despesas/{identifier}")
def change_expense(request: Request, identifier: int, action: str = Form(...),
                   kind: str = Form(""), category: str = Form(""), description: str = Form("", max_length=200),
                   amount: str = Form("", max_length=20), due: str = Form(""), paid: bool = Form(False),
                   campaign: str = Form("", max_length=80), de: str = Form(""), ate: str = Form("")):
    now = int(time())
    with billing.transaction() as db:
        _require(db, request, write=True)
        row = db.execute(text("SELECT * FROM owner_expenses WHERE id=:id AND deleted=0"), {"id": identifier}).mappings().first()
        if not row:
            raise HTTPException(404, "Not found")
        details = {"category": row["category"], "amount": row["amount"]}
        if action == "pagar":
            db.execute(text("UPDATE owner_expenses SET paid_at=:now,updated_at=:now WHERE id=:id"), {"now": now, "id": identifier})
            billing.audit(db, request.state.account_id, "expense.paid", str(identifier), details)
        elif action == "excluir":
            db.execute(text("UPDATE owner_expenses SET deleted=1,updated_at=:now WHERE id=:id"), {"now": now, "id": identifier})
            billing.audit(db, request.state.account_id, "expense.delete", str(identifier), details)
        elif action == "salvar":
            data = _expense_fields(kind, category, description, amount, due, paid, campaign)
            db.execute(text("""UPDATE owner_expenses SET kind=:kind,category=:category,description=:description,
                amount=:amount,due=:due,campaign=:campaign,updated_at=:now,
                paid_at=CASE WHEN :paid THEN coalesce(paid_at,:now) ELSE NULL END WHERE id=:id"""),
                       {**data, "now": now, "id": identifier})
            billing.audit(db, request.state.account_id, "expense.update", str(identifier), details)
        else:
            raise HTTPException(400, "Request blocked")
    return _back(de, ate, {"pagar": "despesa_paga", "excluir": "despesa_excluida"}.get(action, "despesa_salva"))


def _xlsx(sheets):
    """A minimal Excel workbook (inline strings, numbers) without extra dependencies."""
    def column(index):
        name = ""
        index += 1
        while index:
            index, rest = divmod(index - 1, 26)
            name = chr(65 + rest) + name
        return name

    def sheet_xml(rows):
        lines = []
        for r, row in enumerate(rows, 1):
            cells = []
            for c, value in enumerate(row):
                ref = f"{column(c)}{r}"
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    cells.append(f'<c r="{ref}"><v>{value}</v></c>')
                else:
                    cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(value))}</t></is></c>')
            lines.append(f'<row r="{r}">{"".join(cells)}</row>')
        return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/'
                f'spreadsheetml/2006/main"><sheetData>{"".join(lines)}</sheetData></worksheet>')

    names = list(sheets)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                      for i in range(1, len(names) + 1)) + "</Types>")
        archive.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        archive.writestr("xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
            + "".join(f'<sheet name="{escape(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(names, 1))
            + "</sheets></workbook>")
        archive.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                      f'Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(names) + 1)) + "</Relationships>")
        for i, name in enumerate(names, 1):
            archive.writestr(f"xl/worksheets/sheet{i}.xml", sheet_xml(sheets[name]))
    return buffer.getvalue()


def _funnel(db, de, ate, utm_campaign, utm_content):
    de, ate = funnel.period(de, ate)
    campaign, content = origin.clean(utm_campaign) or "", origin.clean(utm_content) or ""
    return ({"de": de, "ate": ate, "utm_campaign": campaign, "utm_content": content},
            funnel.report(db, de, ate, campaign, content))


@router.get("/admin/central/funil")
def funnel_page(request: Request, de: str = "", ate: str = "", utm_campaign: str = "", utm_content: str = ""):
    with get_engine().connect() as db:
        role = _require(db, request, write=True)  # administrators only
        filters, data = _funnel(db, de, ate, utm_campaign, utm_content)
        options = funnel.filters(db)
    query = urlencode({k: v for k, v in filters.items() if v})
    return _render(request, "funil", {"role": role, "filters": filters, "funnel": data, "options": options,
                                      "csv_url": "/admin/central/funil.csv?" + query})


FUNNEL_COLUMNS = (("visits", "visitas_com_utm"), ("trials", "testes_sem_cadastro"), ("claimed", "testes_viraram_conta"),
                  ("signups", "cadastros"), ("identified", "primeiras_identificacoes"),
                  ("checkouts", "checkouts_iniciados"), ("purchases", "compras"))
FUNNEL_RATE_COLUMNS = ("taxa_teste_por_visita", "taxa_cadastro_por_visita", "taxa_teste_que_virou_conta",
                       "taxa_identificacao_por_cadastro", "taxa_checkout_por_identificacao",
                       "taxa_compra_por_checkout")


@router.get("/admin/central/funil.csv")
def funnel_csv(request: Request, de: str = "", ate: str = "", utm_campaign: str = "", utm_content: str = ""):
    with get_engine().connect() as db:
        _require(db, request, write=True)
        filters, data = _funnel(db, de, ate, utm_campaign, utm_content)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["data", "mercado", "utm_campaign", "utm_content", *[title for _, title in FUNNEL_COLUMNS],
                     *FUNNEL_RATE_COLUMNS])
    for row in data["detail"]:
        writer.writerow([row["day"], row["market"], filters["utm_campaign"], filters["utm_content"],
                         *[row[step] for step, _ in FUNNEL_COLUMNS],
                         *["" if row["rates"][name] is None else f'{row["rates"][name]:.4f}'
                           for name, _, _ in funnel.RATES]])
    name = f'planet-ia-funil-{filters["de"]}-a-{filters["ate"]}.csv'
    return Response("\ufeff" + buffer.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@router.get("/admin/central/financeiro/exportar.xlsx")
def export(request: Request, de: str = "", ate: str = ""):
    start, end, filters = _filters(de, ate, "dia")
    with get_engine().connect() as db:
        _require(db, request)
        fin = finance(db, start, end)
    money = lambda cents: round(cents / 100, 2)
    summary = [["PLANET-IA · Financeiro", f'{filters["de"]} a {filters["ate"]}'],
               ["Faturamento bruto (R$)", money(fin["gross"])],
               ["  Valores reais (Pix e faturas de cartão)", money(fin["gross_real"])],
               ["  Cartão (estimado, eventos antigos)", money(fin["gross_estimated"])],
               *[[f"Cartão em moeda local ({code}), fora do total em R$", money(value)] for code, value in fin["foreign"]],
               ["Reembolsos", money(fin["refunds"])], ["Contestações perdidas", money(fin["disputes"])],
               ["Taxas Stripe (registradas)", money(fin["fees"])], ["Impostos (registrados)", money(fin["taxes"])],
               ["Faturamento líquido", money(fin["net"])], ["Despesas operacionais", money(fin["operating"])],
               ["Resultado operacional", money(fin["result"])]]
    received = [["Data", "Forma", "Plano", "Valor", "Moeda", "Origem do valor", "Situação", "Conta"]] + [
        [_day(r["at"]), r["method"], r["plan"], money(r["amount"]), r["currency"], r["origin"],
         "reembolsado" if r["state"] == "refunded" else "pago", r["account_id"]] for r in fin["payments"]]
    costs = [["Vencimento", "Tipo", "Categoria", "Descrição", "Campanha", "Valor (R$)", "Situação", "Pago em"]] + [
        [_day(r["due"]), KINDS.get(r["kind"], r["kind"]), CATEGORIES.get(r["category"], r["category"]), r["description"],
         r["campaign"] or "", money(r["amount"]), "paga" if r["paid_at"] else "pendente", _day(r["paid_at"])]
        for r in fin["expenses"]]
    body = _xlsx({"Resumo": summary, "Pagamentos": received, "Despesas": costs})
    name = f'planet-ia-financeiro-{filters["de"]}-a-{filters["ate"]}.xlsx'
    return Response(body, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})
