"""One-off Pix access passes. This adapter is restricted to Stripe Sandbox."""

from calendar import monthrange
from datetime import datetime, timezone
from hashlib import sha256
import logging
import os
import re
from time import time, time_ns
from urllib.parse import urlencode
from uuid import uuid4

from sqlalchemy import text

from plantia import accounts, commercial
from plantia.database import get_engine
from plantia.i18n import catalog
from plantia.services import stripe_billing as stripe

PRICES = {"plus_monthly": 1990, "plus_annual": 14990, "monthly": 3990, "annual": 19990}
SESSION_EVENTS = {"checkout.session.completed", "checkout.session.async_payment_succeeded",
                  "checkout.session.async_payment_failed", "checkout.session.expired"}
EVENTS = SESSION_EVENTS | {"charge.refunded"}
DAY = 86400


def enabled():
    return (
        stripe.mode() == "test" and stripe.ready()
        and os.getenv("PLANET_DEPLOYMENT") == "staging"
        and os.getenv("RAILWAY_ENVIRONMENT_NAME", "").lower() in {"", "staging"}
    )


def init():
    with commercial.transaction() as db:
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS pix_orders (
            id TEXT PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            plan TEXT NOT NULL, amount INTEGER NOT NULL, locale TEXT NOT NULL, created INTEGER NOT NULL,
            state TEXT NOT NULL DEFAULT 'pending', session_id TEXT UNIQUE, customer TEXT,
            payment_intent TEXT UNIQUE, paid_until INTEGER, next_check INTEGER NOT NULL)""")
        db.exec_driver_sql("""CREATE UNIQUE INDEX IF NOT EXISTS pix_pending_account
            ON pix_orders(account_id) WHERE state='pending'""")
        db.exec_driver_sql("CREATE INDEX IF NOT EXISTS pix_next_check ON pix_orders(state, next_check)")
        db.exec_driver_sql("CREATE INDEX IF NOT EXISTS pix_account_history ON pix_orders(account_id, created DESC)")
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS pix_mail (
            order_id TEXT NOT NULL REFERENCES pix_orders(id) ON DELETE CASCADE, kind TEXT NOT NULL,
            due INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, sent INTEGER,
            PRIMARY KEY(order_id, kind))""")
        db.exec_driver_sql("CREATE INDEX IF NOT EXISTS pix_mail_due ON pix_mail(due) WHERE sent IS NULL")
        columns = {row[1] for row in db.exec_driver_sql("PRAGMA table_info(pix_orders)")}
        if "source_access" not in columns:
            db.exec_driver_sql("ALTER TABLE pix_orders ADD COLUMN source_access TEXT")
        if "face_amount" not in columns:
            db.exec_driver_sql("ALTER TABLE pix_orders ADD COLUMN face_amount INTEGER")
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS pix_changes (
            account_id INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
            source_access TEXT NOT NULL, target_plan TEXT NOT NULL, effective INTEGER NOT NULL)""")



def offer(price):
    return (price["market"], price["currency"], price["amount"]) == ("BR", "BRL", PRICES.get(price["plan"]))


def pending(db, owner):
    return db.execute(text("SELECT * FROM pix_orders WHERE account_id=:owner AND state='pending'"),
                      {"owner": owner}).mappings().first()


def unresolved_conflict(db, owner):
    return db.execute(text("SELECT 1 FROM pix_orders WHERE account_id=:owner AND state='conflict' LIMIT 1"),
                      {"owner": owner}).scalar() is not None


def expire_attempt(order):
    if not enabled() or not order["session_id"]:
        raise stripe.BillingConflict("checkout_creation_pending")
    session = get_session(order["session_id"])
    if session.get("customer") != order["customer"]:
        raise stripe.InvalidEvent
    if session.get("status") == "open":
        # An issued Pix code can outlive the Checkout page.
        intent = session.get("payment_intent") or {}
        if intent and (not isinstance(intent, dict) or intent.get("status") != "canceled"):
            raise stripe.BillingConflict("checkout_conflict")
        stripe.send("/checkout/sessions/" + order["session_id"] + "/expire", {})
        session = get_session(order["session_id"])
    reconcile(session)
    with get_engine().connect() as db:
        state = db.execute(text("SELECT state FROM pix_orders WHERE id=:id"), {"id": order["id"]}).scalar()
    if state != "expired":
        raise stripe.BillingConflict("checkout_conflict")


def cancel(owner):
    with stripe.LOCKS[owner % len(stripe.LOCKS)]:
        with get_engine().connect() as db:
            order = pending(db, owner)
        if order:
            expire_attempt(order)
    return "/assinatura"


def latest(db, owner):
    return db.execute(text("""SELECT state, plan, paid_until FROM pix_orders
        WHERE account_id=:owner ORDER BY created DESC, rowid DESC LIMIT 1"""),
                      {"owner": owner}).mappings().first()


def checkout(owner, price_id, locale, *, upgrade=None):
    if not enabled():
        raise stripe.BillingError
    public = stripe.origin()
    with stripe.LOCKS[owner % len(stripe.LOCKS)]:
        now = int(time())
        with get_engine().connect() as db:
            sub = commercial.current_subscription(db, owner)
            if (stripe.blocks_checkout(sub) and not upgrade) or unresolved_conflict(db, owner):
                raise stripe.BillingConflict("subscription_blocked")
            card = stripe.card_attempt(db, owner, now)
            price = db.execute(text("SELECT * FROM commercial_prices WHERE id=:id AND enabled=1"),
                               {"id": price_id}).mappings().first()
            if not price or not offer(price) or not getattr(commercial.rules(db), price["plan"] + "_enabled"):
                raise stripe.BillingError
        if card:
            # Stripe must confirm that the existing card session cannot charge.
            stripe.settle_card_attempt(owner, card)
        with commercial.transaction() as db:
            sub = commercial.current_subscription(db, owner)
            if unresolved_conflict(db, owner) or (not upgrade and stripe.blocks_checkout(sub)):
                raise stripe.BillingConflict("subscription_blocked")
            source, amount = None, price["amount"]
            if upgrade:
                from plantia.services import pix_changes
                terms = pix_changes.terms(db, owner, price_id, upgrade["at"])
                if terms != upgrade or terms["deferred"] or not commercial.entitled(sub):
                    raise stripe.BillingConflict("plan_quote_changed")
                source, amount = terms["source"], terms["due"]
            current = stripe.card_attempt(db, owner, int(time()))
            if current:
                if not card or current["request_key"] != card["request_key"]:
                    raise stripe.BillingConflict("checkout_changed")
                stripe.clear_attempt(db, owner, card["request_key"])
            order = pending(db, owner)
            if order:
                locale = order["locale"]
                if (order["plan"], order["source_access"]) != (price["plan"], source):
                    raise stripe.BillingConflict("checkout_conflict")
                key, created, amount = order["id"], order["created"], order["amount"]
            else:
                key, created = uuid4().hex, now
                if upgrade:
                    key = sha256(f"pix-upgrade:{source}:{price_id}:{upgrade['at']}".encode()).hexdigest()
                    if db.execute(text("SELECT 1 FROM pix_orders WHERE id=:id"), {"id": key}).scalar():
                        raise stripe.BillingConflict("plan_quote_changed")
                db.execute(text("""INSERT INTO pix_orders(id,account_id,plan,amount,locale,created,next_check,source_access,face_amount)
                    VALUES (:id,:owner,:plan,:amount,:locale,:now,:next,:source,:face)"""),
                           dict(id=key, owner=owner, plan=price["plan"], amount=amount, locale=locale,
                                now=now, next=now + 120, source=source, face=price["amount"]))
        if order and order["session_id"]:
            session = get_session(order["session_id"])
            reconcile(session)
            return stripe.redirect_url(session, "checkout.stripe.com") if session["status"] == "open" else "/assinatura"
        if created + 1800 <= now:
            raise stripe.BillingConflict("checkout_conflict")
        try:
            identifier = stripe.customer(owner)
            if not order or not order["customer"]:
                # A completed card session may be waiting for its webhook.
                query = urlencode({"customer": identifier, "status": "all", "limit": 100})
                subscriptions = stripe.send("/subscriptions?" + query)
                if not isinstance(subscriptions.get("data"), list) or subscriptions.get("has_more"):
                    raise stripe.BillingConflict("subscription_blocked")
                if any(sub.get("status") in stripe.BLOCK_CHECKOUT for sub in subscriptions["data"]):
                    raise stripe.BillingConflict("subscription_blocked")
        except stripe.BillingError:
            with commercial.transaction() as db:
                db.execute(text("""DELETE FROM pix_orders WHERE id=:id AND session_id IS NULL
                    AND customer IS NULL AND state='pending'"""), {"id": key})
            raise
        with commercial.transaction() as db:
            db.execute(text("UPDATE pix_orders SET customer=:customer WHERE id=:id"),
                       dict(customer=identifier, id=key))
        try:
            session = stripe.send("/checkout/sessions", {
                "mode": "payment", "customer": identifier, "payment_method_types[0]": "pix",
                "payment_method_options[pix][expires_after_seconds]": 3600,
                "expires_at": created + 3600, "billing_address_collection": "required",
                "line_items[0][price_data][currency]": "brl",
                "line_items[0][price_data][unit_amount]": amount,
                "line_items[0][price_data][product_data][name]": "PLANET-IA · " + catalog(locale)["commercial.plan." + price["plan"]],
                "line_items[0][quantity]": 1, "metadata[planet_pix]": key,
                "payment_intent_data[metadata][planet_pix]": key,
                "success_url": public + "/assinatura", "cancel_url": public + "/assinatura",
            }, "planet-test-pix-" + key)
        except stripe.StripeAPIError as error:
            if not order and error.status in {400, 401, 403, 404}:
                with commercial.transaction() as db:
                    db.execute(text("DELETE FROM pix_orders WHERE id=:id AND session_id IS NULL AND state='pending'"),
                               {"id": key})
            raise
        session_id = stripe._session_id(session.get("id"))
        if not session_id:
            raise stripe.BillingError
        with commercial.transaction() as db:
            db.execute(text("UPDATE pix_orders SET session_id=:session WHERE id=:id"),
                       dict(session=session_id, id=key))
        return stripe.redirect_url(session, "checkout.stripe.com")


def get_session(session_id):
    if not stripe._session_id(session_id):
        raise stripe.InvalidEvent
    query = urlencode({"expand[]": "payment_intent.latest_charge"})
    session = stripe.send("/checkout/sessions/" + session_id + "?" + query)
    if session.get("id") != session_id:
        raise stripe.BillingError
    return session


def access_end(start, plan):
    if not plan.endswith("annual"):
        return start + 30 * DAY
    date = datetime.fromtimestamp(start, timezone.utc)
    year = date.year + 1
    return int(date.replace(year=year, day=min(date.day, monthrange(year, date.month)[1])).timestamp())


def unrefunded_source(session):
    intent = session.get("payment_intent")
    charge = intent.get("latest_charge") if isinstance(intent, dict) else None
    return bool(session.get("payment_status") == "paid" and isinstance(charge, dict)
                and intent.get("status") == "succeeded" and charge.get("paid") is True
                and charge.get("amount_refunded") == 0)


def reconcile(session, kind=None, event_id=None):
    key = (session.get("metadata") or {}).get("planet_pix")
    if not key:
        return
    # A paid upgrade cannot consume credit from an already refunded source charge.
    source_has_refund = False
    if session.get("payment_status") == "paid":
        with get_engine().connect() as db:
            source_session = db.execute(text("""SELECT src.session_id FROM pix_orders o
                JOIN pix_orders src ON src.id=o.source_access
                WHERE o.id=:id AND o.state='pending' AND src.state='paid'"""), {"id": key}).scalar()
        if source_session:
            previous = get_session(source_session)
            source_has_refund = not unrefunded_source(previous)
            reconcile(previous)
    now = int(time())
    with commercial.transaction() as db:
        order = db.execute(text("SELECT * FROM pix_orders WHERE id=:id"), {"id": key}).mappings().first()
        if not order:
            return
        session_id = stripe._session_id(session.get("id"))
        if (not session_id or (order["session_id"] and order["session_id"] != session_id)
                or not order["customer"] or session.get("customer") != order["customer"]
                or session.get("livemode") is not False or session.get("mode") != "payment"
                or session.get("currency") != "brl" or session.get("amount_total") != order["amount"]):
            raise stripe.InvalidEvent
        if event_id and stripe._seen(db, event_id):
            return
        intent = session.get("payment_intent") or {}
        if not isinstance(intent, dict):
            raise stripe.BillingError
        charge = intent.get("latest_charge") or {}
        if not isinstance(charge, dict):
            raise stripe.BillingError
        paid = (
            session.get("payment_status") == "paid" and intent.get("status") == "succeeded"
            and intent.get("amount_received") == order["amount"] and intent.get("currency") == "brl"
            and (intent.get("metadata") or {}).get("planet_pix") == key
            and charge.get("payment_intent") == intent.get("id") and charge.get("paid") is True
            and (charge.get("payment_method_details") or {}).get("type") == "pix"
        )
        state, end = order["state"], order["paid_until"]
        if paid and charge.get("amount_refunded", 0) >= order["amount"]:
            state = "refunded"
            if end:
                save_pass(db, order, "canceled", min(now, end))
                if order["source_access"] and not stripe.blocks_checkout(commercial.current_subscription(db, order["account_id"])):
                    db.execute(text("""UPDATE subscriptions SET status='active'
                        WHERE provider='stripe_pix' AND external_id=:source AND account_id=:owner
                        AND status='canceled' AND period_end>:now AND EXISTS
                            (SELECT 1 FROM pix_orders WHERE id=:source AND state='paid')"""),
                               {"source": order["source_access"], "owner": order["account_id"], "now": now})
            dependent = db.execute(text("""SELECT id FROM pix_orders WHERE source_access=:id AND state='paid'
                AND paid_until>:now"""), {"id": key, "now": now}).scalar()
            if dependent:
                db.execute(text("UPDATE pix_orders SET state='conflict' WHERE id=:id"), {"id": dependent})
                commercial.audit(db, 0, "pix.conflict", dependent, {"account_id": order["account_id"]})
        elif paid and state == "expired":
            state = "conflict"
        elif paid and state == "pending":
            sub = commercial.current_subscription(db, order["account_id"])
            source = order["source_access"]
            source_ok = bool(source and not source_has_refund and sub and sub["external_id"] == source and sub["provider"] == "stripe_pix"
                             and sub["status"] == "active" and db.execute(text("""SELECT 1 FROM pix_orders
                                 WHERE id=:id AND account_id=:owner AND state='paid'"""),
                                 {"id": source, "owner": order["account_id"]}).scalar())
            if (source and not source_ok) or (not source and stripe.blocks_checkout(sub)):
                state = "conflict"
                logging.getLogger(__name__).warning("PLANET-IA Sandbox Pix access conflict")
            else:
                state, end = "paid", access_end(now, order["plan"])
                if source:
                    db.execute(text("""UPDATE subscriptions SET status='canceled'
                        WHERE provider='stripe_pix' AND external_id=:source AND account_id=:owner"""),
                               {"source": source, "owner": order["account_id"]})
                db.execute(text("DELETE FROM pix_changes WHERE account_id=:owner"), {"owner": order["account_id"]})
                save_pass(db, order, "active", end)
                db.execute(text("""INSERT INTO pix_mail(order_id,kind,due)
                    VALUES (:id,'paid',:now),(:id,'reminder',:reminder)"""),
                           dict(id=key, now=now, reminder=end - 7 * DAY))
        elif state == "pending" and (
            (session.get("status") == "expired" and not intent)
            or (session.get("status") in {"complete", "expired"} and intent.get("status") == "canceled")
            or (session.get("status") in {"complete", "expired"}
                and intent.get("status") == "requires_payment_method" and intent.get("last_payment_error"))
        ):
            state = "expired"
        if state == "conflict" and order["state"] != state:
            commercial.audit(db, 0, "pix.conflict", key, {"account_id": order["account_id"], "amount": order["amount"]})
        db.execute(text("""UPDATE pix_orders SET session_id=:session, state=:state, paid_until=:end,
            payment_intent=coalesce(:intent,payment_intent), next_check=:next WHERE id=:id"""),
                   dict(session=session_id, state=state, end=end, intent=intent.get("id"),
                        next=now + (3600 if state == "paid" else 300), id=key))
        if not event_id and state != order["state"] and state in {"paid", "refunded"}:
            event_id, kind = f"pix_sync_{key}_{state}", "pix.reconciled"
        if event_id:
            db.execute(text("""INSERT INTO billing_events VALUES ('stripe',:event,:owner,:kind,:status,:now)"""),
                       dict(event=event_id, owner=order["account_id"], kind=kind,
                            status={"paid": "active", "refunded": "canceled", "conflict": "pending"}.get(state, state),
                            now=now))


def save_pass(db, order, status, end):
    commercial.apply_subscription(db, commercial.SubscriptionSnapshot(
        provider="stripe_pix", external_id=order["id"], account_id=order["account_id"], plan=order["plan"],
        status=status, period_end=end, cancel_pending=False, currency="BRL", amount=order["face_amount"] or order["amount"], market="BR",
        checked_at=time_ns(),
    ))


def webhook(event):
    if not enabled():
        return
    kind = event["type"]
    obj = (event.get("data") or {}).get("object")
    if not isinstance(obj, dict):
        raise stripe.InvalidEvent
    if kind == "charge.refunded":
        intent = obj.get("payment_intent")
        if not isinstance(intent, str) or not re.fullmatch(r"pi_[A-Za-z0-9]+", intent):
            return
        with get_engine().connect() as db:
            session_id = db.execute(text("SELECT session_id FROM pix_orders WHERE payment_intent=:id"),
                                    {"id": intent}).scalar()
        if not session_id:
            return  # The first reconciliation checks the charge for prior refunds.
    else:
        if obj.get("mode") != "payment" or not (obj.get("metadata") or {}).get("planet_pix"):
            return
        session_id = obj.get("id")
    reconcile(get_session(session_id), kind, event["id"])


def refresh_pending():
    now = int(time())
    with commercial.transaction() as db:
        order = db.execute(text("""SELECT * FROM pix_orders WHERE next_check<=:now
            AND (state IN ('pending','conflict') OR (state='paid' AND paid_until>:now))
            ORDER BY next_check LIMIT 1"""), {"now": now}).mappings().first()
        if order:
            db.execute(text("UPDATE pix_orders SET next_check=:next WHERE id=:id"),
                       dict(next=now + 300, id=order["id"]))
    if not order:
        return
    if order["session_id"]:
        reconcile(get_session(order["session_id"]))
        return
    if order["created"] + 3600 > now:
        return
    if order["customer"]:
        query = urlencode({"customer": order["customer"], "created[gte]": order["created"] - 10,
                           "limit": 100})
        sessions = stripe.send("/checkout/sessions?" + query)
        for session in sessions.get("data", []):
            if (session.get("metadata") or {}).get("planet_pix") == order["id"]:
                reconcile(get_session(session.get("id")))
                return
        if sessions.get("has_more"):
            return
    with commercial.transaction() as db:
        db.execute(text("""UPDATE pix_orders SET state='expired'
            WHERE id=:id AND state='pending' AND session_id IS NULL"""), {"id": order["id"]})


def notify_one():
    if not accounts.email_delivery_configured():
        return
    now = int(time())
    with commercial.transaction() as db:
        job = db.execute(text("""SELECT m.kind,o.id,o.locale,a.email,o.paid_until,o.plan
            FROM pix_mail m JOIN pix_orders o ON m.order_id=o.id JOIN accounts a ON a.id=o.account_id
            JOIN subscriptions s ON s.provider='stripe_pix' AND s.external_id=o.id
            WHERE o.state='paid' AND s.status='active' AND o.paid_until>:now
            AND m.due<=:now AND m.sent IS NULL AND m.attempts<8 ORDER BY m.due LIMIT 1"""), {"now": now}).mappings().first()
        if not job:
            return
        args = dict(id=job["id"], kind=job["kind"], now=now, next=now + 1800)
        db.execute(text("""UPDATE pix_mail SET attempts=attempts+1,due=:next
            WHERE order_id=:id AND kind=:kind"""), args)
    strings = catalog(job["locale"])
    message = strings["pix.email_" + job["kind"]].format(
        plan=strings["commercial.plan." + job["plan"]],
        date=datetime.fromtimestamp(job["paid_until"], timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    )
    accounts.send_email(job["email"], "PLANET-IA · Pix", message + "\n\n" + stripe.origin() + "/assinatura",
                        "planet-pix-" + job["id"] + "-" + job["kind"])
    with commercial.transaction() as db:
        db.execute(text("UPDATE pix_mail SET sent=:now WHERE order_id=:id AND kind=:kind"), args)


def tick():
    if enabled():
        try:
            refresh_pending()
        except stripe.BillingError:
            logging.getLogger(__name__).warning("PLANET-IA Sandbox Pix reconciliation retry")
        notify_one()
