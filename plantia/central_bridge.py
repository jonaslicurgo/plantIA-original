"""Ponte opcional entre o aplicativo e a Central de Vendas IA (afiliados, indicação, preferências, painel).

DESLIGADA por padrão: só funciona com PLANET_CENTRAL_URL, PLANET_CENTRAL_SECRET e PLANET_CENTRAL_BUSINESS_ID
definidos. PLANET_CENTRAL_TOKEN (token de operador da Central) é opcional e habilita indicação, recuperação de
carrinho e painel; sem ele só os eventos de afiliados (assinados por HMAC) são enviados.

Garantias:
- nunca bloqueia nem quebra o usuário: toda função pública engole erros; o envio é feito por uma thread própria;
- fila persistente (SQLite, mesmo padrão de verification_outbox.py) com reenvio exponencial e idempotência pelo id do
  evento (a Central também deduplica por id externo);
- ordem preservada por conta (cadastro antes de pagamento antes de reembolso);
- privacidade: nenhum e-mail, nome, IP ou user agent sai do aplicativo, só identificadores opacos (HMAC com o
  segredo). Compromisso consciente: sem hash do e-mail a Central não detecta autoindicação por e-mail.

TODA a montagem de payload fica na seção "CONTRATOS" abaixo: se a Central mudar, ajuste só ali.
Reversão: remover as variáveis PLANET_CENTRAL_* (ponte inerte) e, se quiser, DROP TABLE central_outbox.
"""

from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import os
import threading
from time import time
from urllib import error, request as urlrequest

from sqlalchemy import text

from plantia.database import get_engine

LOGGER = logging.getLogger(__name__)
TIMEOUT = 4          # segundos por chamada
LEASE = 60           # segundos de posse de um item em envio
MAX_ATTEMPTS = 8
BACKOFF = (30, 120, 600, 1800, 3600, 7200, 21600, 43200)
POLL = 15
_wake = threading.Event()
_thread = None
_lock = threading.Lock()


# ------------------------------------------------------------------ configuração
def _env(name):
    return os.getenv(name, "").strip()


def enabled():
    return bool(_env("PLANET_CENTRAL_URL") and _env("PLANET_CENTRAL_SECRET") and _env("PLANET_CENTRAL_BUSINESS_ID"))


def _has_token():
    return bool(_env("PLANET_CENTRAL_TOKEN"))


def _mac(label, value):
    key = _env("PLANET_CENTRAL_SECRET").encode()
    return hmac.new(key, f"{_env('PLANET_CENTRAL_BUSINESS_ID')}:{label}:{value}".encode(), hashlib.sha256).hexdigest()


def account_ref(account_id):
    """Pseudônimo estável da conta (a Central nunca vê o id interno, e-mail ou nome)."""
    return "a_" + _mac("acct", account_id)[:32]


def _iso(epoch=None):
    return datetime.fromtimestamp(epoch if epoch else time(), timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _is_referral(code):
    return code.startswith("u-")


# ------------------------------------------------------------------ CONTRATOS (único lugar que conhece a Central)
def _affiliate_event(event_type, external_id, account, *, at=None, plan=None, amount=None, currency=None,
                     sub=None, ref=None, attribution=None):
    body = {"eventType": event_type, "externalEventId": external_id, "accountRef": account, "occurredAt": _iso(at)}
    for key, value in (("planKey", plan), ("amountMinor", amount), ("currency", currency),
                       ("subscriptionRef", sub), ("refExternalEventId", ref), ("attribution", attribution)):
        if value is not None:
            body[key] = value
    return {"path": "affiliates/events", "auth": "hmac", "body": body}


def _click(code, device):
    body = {"code": code}
    if device:
        body["deviceId"] = device
    return {"path": "affiliates/click", "auth": "hmac", "body": body}


def _referral_register(code, account):
    # A Central exige um e-mail válido: enviamos um pseudônimo sem domínio real (nunca o e-mail do usuário).
    return {"path": "referrals/register", "auth": "bearer",
            "body": {"code": code, "refereeUserRef": account, "refereeEmail": f"{account}@pseudonimo.invalid"}}


def _referral_paid(account):
    return {"path": "referrals/event", "auth": "bearer", "body": {"refereeUserRef": account, "event": "first_paid"}}


def _checkout_started(account, session, plan):
    body = {"externalRef": f"co:{account}", "userRef": account, "startedAt": _iso()}
    if plan:
        body["planLabel"] = plan[:80]
    return {"path": "commprefs/checkouts", "auth": "bearer", "body": body}


def _checkout_paid(account):
    return {"path": "commprefs/checkouts/paid", "auth": "bearer", "body": {"externalRef": f"co:{account}"}}


ZERO_DECIMAL = {"JPY", "KRW", "VND", "CLP", "PYG", "UGX", "XAF", "XOF", "ISK", "HUF", "TWD"}


def _major(amount, currency):
    """Centavos -> unidades da moeda (moedas sem casas decimais ficam como estão)."""
    return float(amount) if str(currency).upper() in ZERO_DECIMAL else round(int(amount) / 100, 2)


def _metric(kind, external_id, *, source="", content="", campaign="", at=None, value=1, currency=None):
    body = {"fonte": "app", "idExterno": external_id, "quando": _iso(at), "tipo": kind, "valor": value, "origem": "real"}
    if currency:
        body["detalhe"] = {"moeda": currency}
    if source:
        body["canal"] = source[:60]
    if content:
        body["conteudo"] = content[:200]
    if campaign:
        body.setdefault("detalhe", {})["campanha"] = campaign[:64]
    return {"path": "dashboard/events", "auth": "bearer", "body": body}


def _url(path):
    base = _env("PLANET_CENTRAL_URL").rstrip("/")
    root = f"{base}/api/b/{_env('PLANET_CENTRAL_BUSINESS_ID')}"
    module, rest = path.split("/", 1)
    # Prefixo de cada módulo da Central; ajuste aqui se mudar.
    return f"{root}/{ {'affiliates': 'affiliates', 'dashboard': 'dashboard', 'referrals': 'referrals', 'commprefs': 'comm'}[module] }/{rest}"


# ------------------------------------------------------------------ fila persistente
def init():
    if not enabled():
        return
    with get_engine().begin() as db:
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS central_outbox (
            id TEXT PRIMARY KEY, grp TEXT NOT NULL, path TEXT NOT NULL, auth TEXT NOT NULL, body TEXT NOT NULL,
            created INTEGER NOT NULL, due INTEGER NOT NULL, attempt INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'pending', last_error TEXT)""")
        db.exec_driver_sql("CREATE INDEX IF NOT EXISTS central_outbox_due ON central_outbox(status,due)")
    _start()


def _enqueue(job_id, group, job):
    """Grava e acorda a thread. Nunca levanta exceção. Mesmo id = mesmo evento (INSERT OR IGNORE)."""
    try:
        if job["auth"] == "bearer" and not _has_token():
            return False
        now = int(time())
        with get_engine().begin() as db:
            db.execute(text("""INSERT OR IGNORE INTO central_outbox(id,grp,path,auth,body,created,due)
                VALUES (:id,:grp,:path,:auth,:body,:now,:now)"""),
                       {"id": job_id, "grp": group, "path": job["path"], "auth": job["auth"],
                        "body": json.dumps(job["body"], separators=(",", ":"), sort_keys=True), "now": now})
        _start()
        _wake.set()
        return True
    except Exception as exc:  # noqa: BLE001 - a Central nunca pode afetar o usuário
        LOGGER.warning("PLANET-IA central_bridge enqueue failed: %s", type(exc).__name__)
        return False


def _claim():
    now = int(time())
    with get_engine().begin() as db:
        db.exec_driver_sql("BEGIN IMMEDIATE")
        # Preserva a ordem por conta: ignora itens com um item anterior do mesmo grupo ainda pendente.
        row = db.execute(text("""SELECT * FROM central_outbox q WHERE q.status='pending' AND q.due<=:now
            AND NOT EXISTS (SELECT 1 FROM central_outbox p WHERE p.grp=q.grp AND p.status='pending'
                            AND (p.created<q.created OR (p.created=q.created AND p.rowid<q.rowid)))
            ORDER BY q.created,q.rowid LIMIT 1"""), {"now": now}).mappings().first()
        if not row:
            return None
        db.execute(text("UPDATE central_outbox SET due=:lease, attempt=attempt+1 WHERE id=:id"),
                   {"id": row["id"], "lease": now + LEASE})
        return {**row, "attempt": row["attempt"] + 1}


def _post(job):
    raw = job["body"].encode()
    headers = {"Content-Type": "application/json", "User-Agent": "planet-app-bridge/1"}
    if job["auth"] == "hmac":
        stamp = str(int(time()))
        headers["X-Timestamp"] = stamp
        headers["X-Signature"] = hmac.new(_env("PLANET_CENTRAL_SECRET").encode(),
                                          stamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    else:
        headers["Authorization"] = "Bearer " + _env("PLANET_CENTRAL_TOKEN")
    req = urlrequest.Request(_url(job["path"]), data=raw, headers=headers, method="POST")
    with urlrequest.urlopen(req, timeout=TIMEOUT) as response:  # noqa: S310 - URL vem de configuração do operador
        payload = response.read(65536)
    try:
        return json.loads(payload)
    except ValueError:
        return {}


def _finish(job, status, error_name=None, retry=False):
    now = int(time())
    with get_engine().begin() as db:
        if status == "done":
            db.execute(text("UPDATE central_outbox SET status='done', last_error=NULL WHERE id=:id"), {"id": job["id"]})
        elif retry and job["attempt"] < MAX_ATTEMPTS:
            db.execute(text("UPDATE central_outbox SET due=:due, last_error=:err WHERE id=:id"),
                       {"id": job["id"], "due": now + BACKOFF[min(job["attempt"] - 1, len(BACKOFF) - 1)],
                        "err": error_name})
        else:
            db.execute(text("UPDATE central_outbox SET status='dead', last_error=:err WHERE id=:id"),
                       {"id": job["id"], "err": error_name})
            LOGGER.warning("PLANET-IA central_bridge outcome=dead path=%s error=%s", job["path"], error_name)


def process_one():
    """Envia o próximo item elegível. True se havia item (feito ou reagendado)."""
    job = _claim()
    if job is None:
        return False
    try:
        _post(job)
        _finish(job, "done")
    except error.HTTPError as exc:
        _finish(job, "dead", f"http_{exc.code}", retry=exc.code in (408, 429) or exc.code >= 500)
    except Exception as exc:  # noqa: BLE001 - rede, DNS, tempo esgotado...
        _finish(job, "pending", type(exc).__name__, retry=True)
    return True


def drain(limit=100):
    done = 0
    while done < limit and process_one():
        done += 1
    return done


def stats():
    with get_engine().connect() as db:
        return {r[0]: r[1] for r in db.exec_driver_sql("SELECT status,count(*) FROM central_outbox GROUP BY status")}


REVENUE_EVERY = 600  # Pix confirmado por consulta (sem evento do processador) entra em até 10 min


def sweep_revenue():
    """Receita de cartão e Pix ainda não enfileirada. Nunca levanta exceção."""
    try:
        if enabled():
            with get_engine().connect() as db:
                _revenue_sweep(db)
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("PLANET-IA central_bridge revenue sweep error=%s", type(exc).__name__)


def _loop():
    last_sweep = 0
    while True:
        try:
            if not enabled():
                _wake.wait(POLL)
                _wake.clear()
                continue
            if time() - last_sweep >= REVENUE_EVERY:
                last_sweep = time()
                sweep_revenue()
            if not drain():
                _wake.wait(POLL)
                _wake.clear()
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("PLANET-IA central_bridge worker error=%s", type(exc).__name__)
            _wake.wait(POLL)


def _start():
    global _thread
    if os.getenv("PLANET_CENTRAL_NO_THREAD") == "1":
        return
    with _lock:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_loop, name="central-bridge", daemon=True)
            _thread.start()


# ------------------------------------------------------------------ ganchos (chamados pelo aplicativo)
def _safe(function):
    def wrapper(*args, **kwargs):
        if not enabled():
            return None
        try:
            return function(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("PLANET-IA central_bridge hook=%s error=%s", function.__name__, type(exc).__name__)
            return None
    wrapper.__name__ = function.__name__
    return wrapper


@_safe
def on_click(found, ip, user_agent):
    """Visita com ?ref= de afiliado. Sem IP/UA: só um pseudônimo de dispositivo para deduplicar por hora."""
    code = (found or {}).get("ref")
    if not code or _is_referral(code):
        return
    device = _mac("dev", f"{ip}|{user_agent}")[:32] if (ip or user_agent) else ""
    stamp = int(time() // 3600)
    _enqueue(f"click:{code}:{device or 'x'}:{stamp}", f"click:{code}", _click(code, device))


@_safe
def on_signup(account_id, found):
    """Cadastro concluído. `found` = campos de origem já validados por origin.parse (utm_*, ref)."""
    found = found or {}
    account = account_ref(account_id)
    group = account
    code = found.get("ref", "")
    attribution = {"code": code, "source": "link"} if code and not _is_referral(code) else None
    if attribution and _env("PLANET_CENTRAL_SEND_EMAIL") == "1":
        # Opt-in: a Central normaliza o e-mail só para checar autoindicação e NÃO o grava (cdd910b).
        with get_engine().connect() as db:
            email = db.execute(text("SELECT email FROM accounts WHERE id=:id"), {"id": account_id}).scalar()
        if email:
            attribution["email"] = email
    _enqueue(f"signup:{account}", group, _affiliate_event("signup", f"signup:{account}", account, attribution=attribution))
    if code and _is_referral(code):
        _enqueue(f"refreg:{account}", group, _referral_register(code, account))
    _enqueue(f"m-signup:{account}", group, _metric("cadastro", f"signup:{account}", source=found.get("utm_source", ""),
                                                   content=found.get("utm_content", ""), campaign=found.get("utm_campaign", "")))


@_safe
def on_checkout_started(account_id, session_id, plan):
    account = account_ref(account_id)
    _enqueue(f"co:{account}:{session_id}", account, _checkout_started(account, session_id, plan))
    _enqueue(f"m-co:{account}:{session_id}", account, _metric("checkout_iniciado", f"co:{account}:{session_id}"))


def _origin_of(db, account_id):
    row = db.execute(text("SELECT source,campaign,content FROM account_origin WHERE account_id=:id"),
                     {"id": account_id}).mappings().first()
    return dict(row) if row else {"source": "", "campaign": "", "content": ""}


def _plan(db, subscription):
    if not subscription:
        return None
    return db.execute(text("SELECT plan FROM subscriptions WHERE provider='stripe' AND external_id=:id"),
                      {"id": subscription}).scalar()


def _invoice_for(db, account_id):
    return db.execute(text("""SELECT invoice_id,subscription FROM card_invoices WHERE account_id=:id
        ORDER BY paid_at DESC LIMIT 1"""), {"id": account_id}).first()


def _revenue(db, kind, ident, account_id, amount, currency, at):
    """Receita (ou reembolso) em reais, uma vez por pagamento. Outras moedas não entram na soma em reais da Central:
    ficam fora até haver conversão de câmbio auditável (nunca se soma moeda diferente)."""
    if str(currency).upper() != "BRL" or not amount or amount <= 0:
        return
    origin = _origin_of(db, account_id)
    _enqueue(f"m-{kind}:{ident}", account_ref(account_id),
             _metric(kind, f"{kind}:{ident}", source=origin["source"], content=origin["content"], campaign=origin["campaign"],
                     at=at, value=_major(amount, currency), currency="BRL"))


def _revenue_sweep(db):
    """Cartão (faturas pagas) e Pix (pedidos pagos): idempotente pelo id do job (INSERT OR IGNORE)."""
    for r in db.execute(text("""SELECT invoice_id, account_id, amount, currency, paid_at FROM card_invoices
                                 WHERE amount>0 AND account_id IS NOT NULL ORDER BY paid_at DESC LIMIT 200""")).mappings():
        _revenue(db, "receita", f"inv:{r['invoice_id']}", r["account_id"], r["amount"], r["currency"], r["paid_at"])
    try:
        rows = db.execute(text("""SELECT id, account_id, amount, created FROM pix_orders
                                   WHERE state='paid' AND amount>0 ORDER BY created DESC LIMIT 200""")).mappings().all()
    except Exception:  # noqa: BLE001 - sem Pix nesta instalação
        rows = []
    for r in rows:
        _revenue(db, "receita", f"pix:{r['id']}", r["account_id"], r["amount"], "BRL", r["created"])


@_safe
def on_stripe_event(event):
    """Chamado depois que o aplicativo processou COM SUCESSO um evento do processador de pagamentos.

    Lê apenas o payload já verificado e as tabelas do próprio aplicativo (nada de chamadas ao processador)."""
    kind = event.get("type")
    obj = ((event.get("data") or {}).get("object")) or {}
    event_id = str(event.get("id", ""))
    at = event.get("created") if isinstance(event.get("created"), int) else None
    with get_engine().connect() as db:
        _revenue_sweep(db)
        if kind == "invoice.paid":
            row = db.execute(text("SELECT account_id,subscription,amount,currency,paid_at FROM card_invoices WHERE invoice_id=:id"),
                             {"id": obj.get("id")}).mappings().first()
            if not row or row["account_id"] is None:
                return
            account, plan = account_ref(row["account_id"]), _plan(db, row["subscription"])
            first = obj.get("billing_reason") == "subscription_create"
            origin = _origin_of(db, row["account_id"])
            invoice = f"inv:{obj['id']}"
            if first:
                _enqueue(f"sub:{row['subscription']}:start", account,
                         _affiliate_event("subscription_started", f"sub:{row['subscription']}:start", account, at=row["paid_at"],
                                          plan=plan, sub=row["subscription"], amount=row["amount"], currency=row["currency"]))
            _enqueue(invoice, account, _affiliate_event("invoice_paid", invoice, account, at=row["paid_at"], plan=plan,
                                                        sub=row["subscription"], amount=row["amount"], currency=row["currency"]))
            if first:
                _enqueue(f"refpaid:{account}", account, _referral_paid(account))
                _enqueue(f"co-paid:{account}:{invoice}", account, _checkout_paid(account))
                _enqueue(f"m-sub:{account}", account, _metric("assinatura", f"sub:{account}", source=origin["source"],
                                                              content=origin["content"], campaign=origin["campaign"], at=row["paid_at"]))
        elif ((kind == "customer.subscription.updated" and obj.get("cancel_at_period_end") is True)
              or kind == "customer.subscription.deleted"):
            owner = db.execute(text("SELECT account_id FROM billing_customers WHERE provider='stripe' AND external_id=:id"),
                               {"id": obj.get("customer")}).scalar()
            if owner is None:
                return
            account = account_ref(owner)
            suffix = "deleted" if kind.endswith("deleted") else "cancel_requested"
            ident = f"sub:{obj.get('id')}:{suffix}"
            _enqueue(ident, account, _affiliate_event("subscription_canceled", ident, account, at=at, sub=obj.get("id"),
                                                      plan=_plan(db, obj.get("id"))))
            _enqueue(f"m-{ident}", account, _metric("cancelamento", ident, at=at))
        elif kind == "charge.refunded":
            owner = db.execute(text("SELECT account_id FROM billing_customers WHERE provider='stripe' AND external_id=:id"),
                               {"id": obj.get("customer")}).scalar()
            # Só reembolso total desfaz a comissão (parcial fica para análise humana).
            if owner is None or obj.get("refunded") is not True:
                return
            invoice = obj.get("invoice") if isinstance(obj.get("invoice"), str) else None
            if not invoice:
                last = _invoice_for(db, owner)
                invoice = last[0] if last else None
            if not invoice:
                return
            account = account_ref(owner)
            _revenue(db, "reembolso", f"inv:{invoice}", owner, obj.get("amount_refunded"),
                     str(obj.get("currency", "")).upper(), at)
            _enqueue(f"refund:{event_id}", account, _affiliate_event("refund_issued", f"refund:{event_id}", account, at=at,
                                                                    ref=f"inv:{invoice}", amount=obj.get("amount_refunded"),
                                                                    currency=str(obj.get("currency", "")).upper() or None))
        elif kind in ("charge.dispute.created", "charge.dispute.closed"):
            row = db.execute(text("SELECT account_id,status FROM payment_disputes WHERE id=:id"),
                             {"id": obj.get("id")}).mappings().first()
            if not row or row["account_id"] is None:
                return
            last = _invoice_for(db, row["account_id"])
            if not last:
                return
            account = account_ref(row["account_id"])
            if kind.endswith("created"):
                event_type = "chargeback_opened"
            elif row["status"] == "lost":
                event_type = "chargeback_lost"
            else:
                return
            _enqueue(f"{event_type}:{obj.get('id')}", account,
                     _affiliate_event(event_type, f"{event_type}:{obj.get('id')}", account, at=at, ref=f"inv:{last[0]}"))
