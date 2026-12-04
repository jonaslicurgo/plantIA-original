"""Conservative, persistent Stripe Sandbox refund processing."""

import json
import os
import re
from time import time
from urllib.parse import urlencode

from sqlalchemy import text

from plantia import accounts, commercial, support
from plantia.database import get_engine
from plantia.services import stripe_billing as stripe

EVENTS = {"refund.created", "refund.updated", "refund.failed"}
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
    return stripe.mode() == "test" and stripe.ready() and os.getenv("PLANET_REFUNDS_SANDBOX_ENABLED") == "1"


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
    if obj.get("livemode") is not False:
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


def _change(job, status, *, notice=True, delay=0, **fields):
    with commercial.transaction() as db:
        args = {"ticket": job["ticket"], "attempts": job["attempts"], "status": status, "due": int(time()) + delay, **fields}
        assignments = ",".join(f"{key}=:{key}" for key in fields)
        result = db.execute(text("UPDATE refund_cases SET status=:status,due=:due" +
                                 ("," + assignments if assignments else "") +
                                 " WHERE ticket=:ticket AND attempts=:attempts"), args)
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
        if not db.execute(text("""SELECT 1 FROM refund_cases WHERE status IN ('queued','processing')
            AND due<=:now LIMIT 1"""), {"now": now}).scalar():
            return None
    with commercial.transaction() as db:
        row = db.execute(text("""SELECT * FROM refund_cases WHERE status IN ('queued','processing')
            AND due<=:now ORDER BY due,ticket LIMIT 1"""), {"now": now}).mappings().first()
        if not row:
            return None
        db.execute(text("UPDATE refund_cases SET attempts=attempts+1,due=:lease WHERE ticket=:id"),
                   {"id": row["ticket"], "lease": now + 180})
        return {**row, "attempts": row["attempts"] + 1}


def process_one():
    if not _enabled():
        return
    from sqlalchemy.exc import IntegrityError

    job = _claim()
    if not job:
        return
    try:
        if job["attempts"] > 12 or int(time()) - job["requested"] >= 20 * 3600:
            raise Review
        if not job["payment"]:
            payment, charge, amount, currency, subscription, policy = _evaluate(job)
            fields = dict(payment=payment, charge=charge, amount=amount, currency=currency,
                          subscription=subscription, policy=policy)
            if not _change(job, "processing", notice=False, delay=180, **fields):
                return
            job.update(fields)
        if not _enabled():
            return
        if job["refund"]:
            result = _sandbox(stripe.send("/refunds/" + job["refund"]))
        else:
            result = _sandbox(stripe.send("/refunds", {
                "charge": job["charge"], "amount": job["amount"],
                "reason": "duplicate" if job["reason"] == "duplicate" else "requested_by_customer",
                "metadata[planet_refund_ticket]": job["ticket"],
            }, "planet-test-refund-" + job["ticket"]))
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


def _cancel(job):
    resource = "/subscriptions/" + job["subscription"]
    sub = _sandbox(stripe.send(resource))
    if sub.get("id") != job["subscription"] or sub.get("customer") != stripe.account_customer(job["owner"]):
        raise Review
    if sub.get("status") == "canceled":
        return
    if (sub.get("latest_invoice") != job["invoice"] or sub.get("schedule")
            or sub.get("pending_update") or not _enabled()):
        raise Review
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
