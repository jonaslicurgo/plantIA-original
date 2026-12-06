"""Conservative, persistent Stripe refund processing and dispute records.

A refund is sent to Stripe only after the automatic checks pass AND an
administrator approves the case. Live processing has its own switch,
PLANET_REFUNDS_LIVE_ENABLED=1; disputes are always recorded, never decided here."""

import json
import os
import re
from time import time, time_ns
from urllib.parse import urlencode

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from plantia import accounts, commercial, support
from plantia.database import get_engine
from plantia.services import stripe_billing as stripe

EVENTS = {"refund.created", "refund.updated", "refund.failed"}
DISPUTE_EVENTS = {"charge.dispute.created", "charge.dispute.updated", "charge.dispute.closed",
                  "charge.dispute.funds_withdrawn", "charge.dispute.funds_reinstated"}
REASONS = {"withdrawal", "duplicate"}


class Review(Exception):
    """The request needs evidence or an approved policy."""


def init():
    with commercial.transaction() as db:
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS refund_cases (
            ticket TEXT PRIMARY KEY REFERENCES support_tickets(id) ON DELETE CASCADE,
            owner INTEGER NOT NULL, invoice TEXT NOT NULL, reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued', requested INTEGER NOT NULL, due INTEGER NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0, payment TEXT UNIQUE, charge TEXT, amount INTEGER,
            currency TEXT, subscription TEXT, refund TEXT UNIQUE, policy TEXT,
            UNIQUE(owner,invoice,reason))""")
        db.exec_driver_sql("CREATE INDEX IF NOT EXISTS refund_due ON refund_cases(status,due)")
        columns = {row[1] for row in db.exec_driver_sql("PRAGMA table_info(refund_cases)")}
        if "approved_by" not in columns:
            db.exec_driver_sql("ALTER TABLE refund_cases ADD COLUMN approved_by INTEGER")
            db.exec_driver_sql("ALTER TABLE refund_cases ADD COLUMN approved_at INTEGER")
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS payment_disputes (
            id TEXT PRIMARY KEY, charge TEXT NOT NULL, payment_intent TEXT, account_id INTEGER,
            amount INTEGER NOT NULL, currency TEXT NOT NULL, reason TEXT NOT NULL, status TEXT NOT NULL,
            created INTEGER NOT NULL, updated INTEGER NOT NULL)""")
        if "observed_at" not in {row[1] for row in db.exec_driver_sql("PRAGMA table_info(payment_disputes)")}:
            db.exec_driver_sql("ALTER TABLE payment_disputes ADD COLUMN observed_at INTEGER NOT NULL DEFAULT 0")
        db.exec_driver_sql("CREATE INDEX IF NOT EXISTS payment_disputes_status ON payment_disputes(status,updated)")
        db.exec_driver_sql("CREATE INDEX IF NOT EXISTS payment_disputes_intent ON payment_disputes(payment_intent)")


def invoice_id(value):
    return bool(re.fullmatch(r"in_[A-Za-z0-9]{1,180}", value))


def existing(db, owner, invoice, reason):
    return db.execute(text("SELECT ticket FROM refund_cases WHERE owner=:owner AND invoice=:invoice AND reason=:reason"),
                      {"owner": owner, "invoice": invoice, "reason": reason}).scalar()


def register(db, ticket, owner, invoice, reason):
    now = int(time())
    db.execute(text("""INSERT INTO refund_cases(ticket,owner,invoice,reason,requested,due)
        VALUES (:ticket,:owner,:invoice,:reason,:now,:now)"""),
        {"ticket": ticket, "owner": owner, "invoice": invoice, "reason": reason, "now": now})
    commercial.audit(db, owner, "refund.request", ticket, {"reason": reason})


def _enabled():
    if not stripe.ready():
        return False
    if stripe.mode() == "live":
        return os.getenv("PLANET_REFUNDS_LIVE_ENABLED") == "1"
    return os.getenv("PLANET_REFUNDS_SANDBOX_ENABLED") == "1"


def _policy(country, currency):
    try:
        rule = json.loads(os.getenv("PLANET_REFUND_POLICIES", "{}")).get(country) or {}
        reference, days = rule.get("approval"), rule.get("days")
        if (rule.get("currency") == currency and type(days) is int and 1 <= days <= 90
                and isinstance(reference, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", reference)):
            return days, reference
    except (AttributeError, ValueError):
        pass
    raise Review


def _sandbox(obj):
    """Accept only objects of the configured Stripe mode."""
    if obj.get("livemode") is not (stripe.mode() == "live"):
        raise Review
    return obj


def _subscription(invoice):
    return ((invoice.get("parent") or {}).get("subscription_details") or {}).get("subscription")


def _charge(payment, customer, amount, currency):
    intent = _sandbox(stripe.send("/payment_intents/" + payment + "?expand%5B%5D=latest_charge"))
    charge = _sandbox(intent.get("latest_charge") or {})
    identifier = charge.get("id", "")
    if (intent.get("id") != payment or intent.get("customer") != customer or intent.get("status") != "succeeded"
            or intent.get("amount_received") != amount or intent.get("currency") != currency
            or not re.fullmatch(r"ch_[A-Za-z0-9]+", identifier) or charge.get("customer") != customer
            or charge.get("payment_intent") != payment or charge.get("amount_captured") != amount
            or charge.get("currency") != currency or charge.get("paid") is not True or charge.get("disputed") is not False):
        raise Review
    return charge


def _evaluate(job):
    customer = stripe.account_customer(job["owner"])
    if not customer or not accounts.verified(job["owner"]):
        raise Review
    invoice = _sandbox(stripe.send("/invoices/" + job["invoice"]))
    amount, currency = invoice.get("total"), invoice.get("currency")
    if (invoice.get("id") != job["invoice"] or invoice.get("customer") != customer or invoice.get("status") != "paid"
            or type(amount) is not int or amount <= 0 or not isinstance(currency, str)
            or not re.fullmatch("[a-z]{3}", currency) or invoice.get("collection_method") != "charge_automatically"):
        raise Review
    payments = stripe.send("/invoice_payments?" + urlencode({"invoice": job["invoice"], "status": "paid", "limit": 10}))
    rows = payments.get("data") or []
    if payments.get("has_more") or len(rows) != (2 if job["reason"] == "duplicate" else 1):
        raise Review
    candidates = []
    for row in rows:
        payment = (row.get("payment") or {}).get("payment_intent", "")
        if (row.get("invoice") != job["invoice"] or row.get("status") != "paid"
                or row.get("amount_paid") != amount or row.get("currency") != currency
                or not isinstance(payment, str) or not re.fullmatch(r"pi_[A-Za-z0-9]+", payment)):
            raise Review
        charge = _charge(payment, customer, amount, currency)
        if charge.get("amount_refunded") != 0 or type(charge.get("created")) is not int:
            raise Review
        candidates.append((charge["created"], payment, charge["id"]))
    if (len({row[1] for row in candidates}) != len(candidates)
            or len({row[0] for row in candidates}) != len(candidates)):
        raise Review
    _, payment, charge_id = max(candidates)
    if job["reason"] == "duplicate":
        # Distinct captured payments covering the same invoice. Keep the first payment.
        return payment, charge_id, amount, currency, None, "same_invoice_duplicate"
    country = (invoice.get("customer_address") or {}).get("country")
    days, approval = _policy(country, currency)
    sub_id = _subscription(invoice)
    if (invoice.get("billing_reason") != "subscription_create" or not isinstance(sub_id, str)
            or not re.fullmatch(r"sub_[A-Za-z0-9]+", sub_id)):
        raise Review
    _, sub = stripe._active_stripe_subscription(job["owner"])
    start = sub.get("start_date")
    if (sub["id"] != sub_id or sub.get("latest_invoice") != job["invoice"] or sub.get("schedule")
            or sub.get("pending_update") or type(start) is not int
            or not 0 <= job["requested"] - start <= days * 86400):
        raise Review
    return payment, charge_id, amount, currency, sub_id, approval


def approve(actor, ticket):
    """An administrator authorizes a case that already passed the automatic checks."""
    with commercial.transaction() as db:
        result = db.execute(text("""UPDATE refund_cases SET status='approved', approved_by=:actor,
            approved_at=:now, due=:now, attempts=0
            WHERE ticket=:ticket AND status='awaiting_approval' AND payment IS NOT NULL AND charge IS NOT NULL"""),
                            {"actor": actor, "now": int(time()), "ticket": ticket})
        if result.rowcount:
            commercial.audit(db, actor, "refund.approve", ticket, {})
    return bool(result.rowcount)


def reject(actor, ticket):
    with commercial.transaction() as db:
        result = db.execute(text("""UPDATE refund_cases SET status='rejected', approved_by=:actor, approved_at=:now
            WHERE ticket=:ticket AND status IN ('queued','awaiting_approval','review') AND refund IS NULL"""),
                            {"actor": actor, "now": int(time()), "ticket": ticket})
        if result.rowcount:
            commercial.audit(db, actor, "refund.reject", ticket, {})
            db.execute(text("""UPDATE support_tickets SET client_unread=1,updated=:now,status='resolved',
                resolved=:now WHERE id=:id"""), {"id": ticket, "now": int(time())})
            support.enqueue(db, ticket, "refund_rejected")
    return bool(result.rowcount)


def _change(job, status, *, notice=True, delay=0, **fields):
    with commercial.transaction() as db:
        args = {"ticket": job["ticket"], "attempts": job["attempts"], "expected": job["status"],
                "status": status, "due": int(time()) + delay, **fields}
        assignments = ",".join(f"{key}=:{key}" for key in fields)
        result = db.execute(text("UPDATE refund_cases SET status=:status,due=:due" +
                                 ("," + assignments if assignments else "") +
                                 " WHERE ticket=:ticket AND attempts=:attempts AND status=:expected"), args)
        if result.rowcount:
            job["status"] = status
        if result.rowcount and notice:
            commercial.audit(db, 0, "refund.status", job["ticket"],
                             {"status": status, "reason": job["reason"], "amount": fields.get("amount", job["amount"]),
                              "currency": fields.get("currency", job["currency"]), "policy": fields.get("policy", job["policy"])})
            db.execute(text("""UPDATE support_tickets SET client_unread=1,updated=:now,
                status=CASE WHEN :done THEN 'resolved' ELSE 'pending' END,
                resolved=CASE WHEN :done THEN :now ELSE NULL END WHERE id=:id"""),
                       {"id": job["ticket"], "now": int(time()), "done": status == "succeeded"})
            support.enqueue(db, job["ticket"], "refund_" + status)
    return bool(result.rowcount)


def _claim():
    now = int(time())
    with get_engine().connect() as db:
        if not db.execute(text("""SELECT 1 FROM refund_cases WHERE status IN ('queued','approved','processing')
            AND due<=:now LIMIT 1"""), {"now": now}).scalar():
            return None
    with commercial.transaction() as db:
        row = db.execute(text("""SELECT * FROM refund_cases WHERE status IN ('queued','approved','processing')
            AND due<=:now ORDER BY due,ticket LIMIT 1"""), {"now": now}).mappings().first()
        if not row:
            return None
        db.execute(text("UPDATE refund_cases SET attempts=attempts+1,due=:lease WHERE ticket=:id"),
                   {"id": row["ticket"], "lease": now + 180})
        return {**row, "attempts": row["attempts"] + 1}


def process_one():
    if not _enabled():
        return
    job = _claim()
    if not job:
        return
    if job["approved_by"]:
        from plantia.services.plan_changes import _locked
        try:
            with _locked(job["owner"]):
                _process(job)
        except stripe.BillingConflict:
            # The lease expires and the same approved case will be retried.
            return
    else:
        _process(job)


def _process(job):
    try:
        # Stripe keeps idempotency keys for at least 24 hours; the window starts
        # when the provider may be called, which is after the approval.
        if job["attempts"] > 12 or int(time()) - (job["approved_at"] or job["requested"]) >= 20 * 3600:
            raise Review
        if not job["payment"]:
            payment, charge, amount, currency, subscription, policy = _evaluate(job)
            fields = dict(payment=payment, charge=charge, amount=amount, currency=currency,
                          subscription=subscription, policy=policy)
            # Nothing is refunded without an administrator's decision.
            _change(job, "awaiting_approval", **fields)
            return
        if job["status"] in {"queued", "awaiting_approval"} or not job["approved_by"]:
            return
        if not _enabled():
            return
        if job["refund"]:
            result = _sandbox(stripe.send("/refunds/" + job["refund"]))
        else:
            if job["subscription"]:
                _cancelable_subscription(job)
            charge = _charge(job["payment"], stripe.account_customer(job["owner"]), job["amount"], job["currency"])
            if charge.get("id") != job["charge"]:
                raise Review
            if not _change(job, "processing", notice=False, delay=180):
                return
            if charge.get("amount_refunded") != 0:
                result = _recover_provider_refund(job)
            else:
                if not _enabled():
                    return
                result = _sandbox(stripe.send("/refunds", {
                    "charge": job["charge"], "amount": job["amount"],
                    "reason": "duplicate" if job["reason"] == "duplicate" else "requested_by_customer",
                    "metadata[planet_refund_ticket]": job["ticket"],
                }, f"planet-{stripe.mode()}-refund-" + job["ticket"]))
        refund = result.get("id", "")
        if (not re.fullmatch(r"re_[A-Za-z0-9]+", refund) or result.get("charge") != job["charge"]
                or result.get("amount") != job["amount"] or result.get("currency") != job["currency"]
                or (job["refund"] and job["refund"] != refund)):
            raise Review
        # Persist the refund before any cancellation or status polling.
        if not _change(job, "processing", notice=False, delay=180, refund=refund):
            return
        job["refund"] = refund
        if result.get("status") == "pending":
            _change(job, "processing", notice=False, delay=900)
            return
        if result.get("status") != "succeeded":
            raise Review
        if job["subscription"]:
            _cancel(job)
        _change(job, "succeeded")
    except (Review, IntegrityError, stripe.BillingConflict):
        _change(job, "review")
    except stripe.StripeAPIError as error:
        if error.status in {400, 401, 403, 404, 422}:
            _change(job, "review")
        else:
            _change(job, "processing", notice=False, delay=min(900, 30 * 2 ** min(job["attempts"], 5)))
    except stripe.BillingError:
        _change(job, "processing", notice=False, delay=min(900, 30 * 2 ** min(job["attempts"], 5)))


def _recover_provider_refund(job):
    query = urlencode({"charge": job["charge"], "limit": 100})
    payload = stripe.send("/refunds?" + query)
    if payload.get("has_more") is not False or not isinstance(payload.get("data"), list):
        raise Review
    matches = [item for item in payload["data"]
               if (item.get("metadata") or {}).get("planet_refund_ticket") == job["ticket"]]
    if len(matches) != 1:
        raise Review
    return _sandbox(matches[0])


def _cancelable_subscription(job):
    resource = "/subscriptions/" + job["subscription"]
    sub = _sandbox(stripe.send(resource))
    if sub.get("id") != job["subscription"] or sub.get("customer") != stripe.account_customer(job["owner"]):
        raise Review
    if (sub.get("latest_invoice") != job["invoice"] or sub.get("schedule")
            or sub.get("pending_update") or not _enabled()):
        raise Review
    return resource, sub


def _cancel(job):
    resource, sub = _cancelable_subscription(job)
    if sub.get("status") == "canceled":
        return
    result = _sandbox(stripe.send(resource + "?invoice_now=false&prorate=false", method="DELETE"))
    if result.get("id") != job["subscription"] or result.get("status") != "canceled":
        raise Review


def event(event):
    if not _enabled() or event.get("type") not in EVENTS:
        return
    obj = (event.get("data") or {}).get("object") or {}
    identifier = obj.get("id", "")
    if not isinstance(identifier, str) or not re.fullmatch(r"re_[A-Za-z0-9]+", identifier):
        raise stripe.InvalidEvent
    with commercial.transaction() as db:
        now = int(time())
        db.execute(text("""UPDATE refund_cases SET due=:now WHERE refund=:id AND status='processing'
            AND due>:later"""), {"id": identifier, "now": now, "later": now + 180})


def dispute_event(event):
    """Record a dispute from Stripe's current state. Access and money decisions stay with an administrator."""
    if event.get("type") not in DISPUTE_EVENTS:
        return
    obj = (event.get("data") or {}).get("object") or {}
    identifier = obj.get("id", "")
    if not isinstance(identifier, str) or not re.fullmatch(r"(?:dp|du)_[A-Za-z0-9]+", identifier):
        raise stripe.InvalidEvent
    with get_engine().connect() as db:
        if stripe._seen(db, event["id"]):
            return
    # Fetch the current object: deliveries can repeat or arrive out of order.
    observed = time_ns()
    dispute = stripe.send("/disputes/" + identifier)
    charge_id = dispute.get("charge")
    if (dispute.get("id") != identifier or dispute.get("livemode") is not (stripe.mode() == "live")
            or not isinstance(charge_id, str) or not re.fullmatch(r"(?:ch|py)_[A-Za-z0-9]+", charge_id)
            or type(dispute.get("amount")) is not int or not isinstance(dispute.get("currency"), str)):
        raise stripe.BillingError
    charge = stripe.send("/charges/" + charge_id)
    if charge.get("id") != charge_id or charge.get("livemode") is not (stripe.mode() == "live"):
        raise stripe.BillingError
    intent = charge.get("payment_intent") if isinstance(charge.get("payment_intent"), str) else None
    now = int(time())
    with commercial.transaction() as db:
        if stripe._seen(db, event["id"]):
            return
        owner = db.execute(text("""SELECT account_id FROM billing_customers WHERE provider='stripe' AND external_id=:id"""),
                           {"id": charge.get("customer")}).scalar()
        if owner is None and intent:
            owner = db.execute(text("SELECT account_id FROM pix_orders WHERE payment_intent=:id"), {"id": intent}).scalar()
        status = str(dispute.get("status", "unknown"))[:40]
        previous = db.execute(text("SELECT status,observed_at FROM payment_disputes WHERE id=:id"),
                              {"id": identifier}).first()
        if previous and (previous.observed_at > observed
                         or previous.status in {"won", "lost"} and status not in {"won", "lost"}):
            db.execute(text("INSERT OR IGNORE INTO billing_events VALUES ('stripe',:event,:owner,:kind,:status,:now)"),
                       dict(event=event["id"], owner=owner, kind=event["type"], status="disputed", now=now))
            return
        db.execute(text("""INSERT INTO payment_disputes
            (id,charge,payment_intent,account_id,amount,currency,reason,status,created,updated,observed_at) VALUES
            (:id,:charge,:intent,:owner,:amount,:currency,:reason,:status,:now,:now,:observed)
            ON CONFLICT(id) DO UPDATE SET status=excluded.status, reason=excluded.reason,
            account_id=coalesce(payment_disputes.account_id, excluded.account_id), updated=excluded.updated,
            observed_at=excluded.observed_at"""),
                   dict(id=identifier, charge=charge_id, intent=intent, owner=owner, amount=dispute["amount"],
                        currency=dispute["currency"], reason=str(dispute.get("reason", ""))[:40], status=status, now=now, observed=observed))
        if not previous or previous.status != status:
            commercial.audit(db, 0, "dispute", identifier, {"account_id": owner, "status": status,
                                                            "amount": dispute["amount"], "currency": dispute["currency"]})
        # Never refund a disputed payment: the chargeback already returns the money.
        db.execute(text("""UPDATE refund_cases SET status='review', due=:now
            WHERE charge=:charge AND refund IS NULL AND status IN ('queued','awaiting_approval','approved','processing')"""),
                   {"charge": charge_id, "now": now})
        db.execute(text("INSERT OR IGNORE INTO billing_events VALUES ('stripe',:event,:owner,:kind,:status,:now)"),
                   dict(event=event["id"], owner=owner, kind=event["type"], status="disputed", now=now))
