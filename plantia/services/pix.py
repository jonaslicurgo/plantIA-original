"""One-off Pix access passes.

Sandbox on staging; live only on production with its own explicit switch,
PLANET_PIX_LIVE_ENABLED=1, separate from the card switch."""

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
from plantia.i18n import catalog, format_date
from plantia.services import stripe_billing as stripe

PRICES = {"plus_monthly": 1990, "plus_annual": 14990, "monthly": 3990, "annual": 19990}
SESSION_EVENTS = {"checkout.session.completed", "checkout.session.async_payment_succeeded",
                  "checkout.session.async_payment_failed", "checkout.session.expired"}
EVENTS = SESSION_EVENTS | {"charge.refunded"}
DAY = 86400
RENEWAL_WINDOW = 7 * DAY
LATE_PAYMENT_LOOKBACK = 7 * DAY


def reconciliation_enabled():
    return stripe.ready() and (
        live() or (stripe.mode() == "test" and os.getenv("PLANET_DEPLOYMENT") == "staging"
                   and os.getenv("RAILWAY_ENVIRONMENT_NAME", "").lower() in {"", "staging"})
    )


def enabled():
    return reconciliation_enabled() and (not live() or os.getenv("PLANET_PIX_LIVE_ENABLED") == "1")


def refunds_enabled():
    return reconciliation_enabled() and (not live() or os.getenv("PLANET_REFUNDS_LIVE_ENABLED") == "1")


def live():
    return stripe.mode() == "live"


def diagnostics(db):
    """Why Pix is or is not offered, naming only settings and never their values.

    Mirrors enabled() and stripe.ready(): `issues` is empty exactly when Pix is
    enabled. `plans` lists the BR prices Pix can sell (amount must match PRICES)."""
    selected = stripe.mode()
    deployment = os.getenv("PLANET_DEPLOYMENT", "")
    railway = os.getenv("RAILWAY_ENVIRONMENT_NAME", "").lower()
    issues = []
    if selected == "live":
        if deployment != "production":
            issues.append("PLANET_DEPLOYMENT=production")
        if railway not in {"", "production"}:
            issues.append("RAILWAY_ENVIRONMENT_NAME=production")
        if os.getenv("PLANET_STRIPE_LIVE_ENABLED") != "1":
            issues.append("PLANET_STRIPE_LIVE_ENABLED=1")
        if os.getenv("PLANET_PIX_LIVE_ENABLED") != "1":
            issues.append("PLANET_PIX_LIVE_ENABLED=1")
        key, secret = "PLANET_STRIPE_LIVE_KEY", "PLANET_STRIPE_LIVE_WEBHOOK_SECRET"
    elif selected == "test":
        if deployment != "staging":
            issues.append("PLANET_DEPLOYMENT=staging")
        if railway not in {"", "staging"}:
            issues.append("RAILWAY_ENVIRONMENT_NAME=staging")
        key, secret = "PLANET_STRIPE_TEST_KEY", "PLANET_STRIPE_TEST_WEBHOOK_SECRET"
    else:
        issues.append("PLANET_STRIPE_MODE")
        key = secret = None
    if key and not re.fullmatch(fr"(?:sk|rk)_{selected}_[A-Za-z0-9]+", stripe._setting("KEY")):
        issues.append(key)
    if secret and not stripe._setting("WEBHOOK_SECRET").startswith("whsec_"):
        issues.append(secret)
    rules = commercial.rules(db)
    plans = {}
    for plan, expected in PRICES.items():
        row = db.execute(text("""SELECT * FROM commercial_prices WHERE market='BR' AND plan=:plan AND enabled=1
            ORDER BY id DESC LIMIT 1"""), {"plan": plan}).mappings().first()
        plans[plan] = {"enabled": bool(getattr(rules, plan + "_enabled")), "amount": row["amount"] if row else None,
                       "currency": row["currency"] if row else None, "expected": expected,
                       "offer": bool(row and offer(row) and getattr(rules, plan + "_enabled"))}
    return {"mode": selected, "enabled": not issues, "issues": issues, "plans": plans}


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
        if "renews" not in columns:
            # Early renewal of the same plan; the new period starts when the renewed one ends.
            db.exec_driver_sql("ALTER TABLE pix_orders ADD COLUMN renews TEXT")
        if "access_start" not in columns:
            db.exec_driver_sql("ALTER TABLE pix_orders ADD COLUMN access_start INTEGER")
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


def has_future_access(db, owner):
    return db.execute(text("""SELECT 1 FROM pix_orders WHERE account_id=:owner
        AND state='paid' AND access_start>:now LIMIT 1"""), {"owner": owner, "now": int(time())}).scalar() is not None


def expire_attempt(order):
    if not reconciliation_enabled() or not order["session_id"]:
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


def renewal_source(db, owner, plan=None):
    """The active Pix pass that may be renewed now, if any."""
    sub = commercial.current_subscription(db, owner)
    now = int(time())
    if (not commercial.entitled(sub) or sub["provider"] != "stripe_pix" or sub["period_end"] - now > RENEWAL_WINDOW
            or (plan and sub["plan"] != plan)):
        return None
    if db.execute(text("""SELECT 1 FROM pix_orders WHERE account_id=:owner AND renews=:id
        AND state IN ('pending','paid')"""), {"owner": owner, "id": sub["external_id"]}).scalar():
        return None
    return sub


def latest(db, owner):
    return db.execute(text("""SELECT state, plan, paid_until FROM pix_orders
        WHERE account_id=:owner ORDER BY created DESC, rowid DESC LIMIT 1"""),
                      {"owner": owner}).mappings().first()


def checkout(owner, price_id, locale, *, upgrade=None):
    if not enabled():
        raise stripe.BillingError
    from plantia.services.plan_changes import _locked

    public = stripe.origin()
    with _locked(owner):
        now = int(time())
        with get_engine().connect() as db:
            sub = commercial.current_subscription(db, owner)
            price = db.execute(text("SELECT * FROM commercial_prices WHERE id=:id AND enabled=1"),
                               {"id": price_id}).mappings().first()
            existing = pending(db, owner)
            renews = None if upgrade or not price else (
                existing["renews"] if existing and existing["renews"] and existing["plan"] == price["plan"]
                else (renewal_source(db, owner, price["plan"]) or {}).get("external_id"))
            if (has_future_access(db, owner) or unresolved_conflict(db, owner)
                    or (stripe.blocks_checkout(sub) and not upgrade and not renews)):
                raise stripe.BillingConflict("subscription_blocked")
            card = stripe.card_attempt(db, owner, now)
            if not price or not offer(price) or not getattr(commercial.rules(db), price["plan"] + "_enabled"):
                raise stripe.BillingError
        if card:
            # Stripe must confirm that the existing card session cannot charge.
            stripe.settle_card_attempt(owner, card)
        with get_engine().connect() as db:
            previous = pending(db, owner)
        if previous and previous["session_id"] and (previous["plan"], previous["source_access"], previous["renews"]) != (
                price["plan"], (upgrade or {}).get("source"), renews):
            # Another plan was chosen: Stripe must confirm the old code can no longer be paid.
            expire_attempt(previous)
        with commercial.transaction() as db:
            sub = commercial.current_subscription(db, owner)
            if renews and not (sub and sub["external_id"] == renews and commercial.entitled(sub)):
                raise stripe.BillingConflict("plan_quote_changed")
            if (has_future_access(db, owner) or unresolved_conflict(db, owner)
                    or (not upgrade and not renews and stripe.blocks_checkout(sub))):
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
                if (order["plan"], order["source_access"], order["renews"]) != (price["plan"], source, renews):
                    raise stripe.BillingConflict("checkout_conflict")
                key, created, amount = order["id"], order["created"], order["amount"]
            else:
                key, created = uuid4().hex, now
                if upgrade:
                    key = sha256(f"pix-upgrade:{source}:{price_id}:{upgrade['at']}".encode()).hexdigest()
                    if db.execute(text("SELECT 1 FROM pix_orders WHERE id=:id"), {"id": key}).scalar():
                        raise stripe.BillingConflict("plan_quote_changed")
                db.execute(text("""INSERT INTO pix_orders(id,account_id,plan,amount,locale,created,next_check,source_access,face_amount,renews)
                    VALUES (:id,:owner,:plan,:amount,:locale,:now,:next,:source,:face,:renews)"""),
                           dict(id=key, owner=owner, plan=price["plan"], amount=amount, locale=locale,
                                now=now, next=now + 120, source=source, face=price["amount"], renews=renews))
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
            }, f"planet-{stripe.mode()}-pix-" + key)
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


def disputed_credit(db, order_id):
    return db.execute(text("""SELECT 1 FROM payment_disputes d JOIN pix_orders o
        ON o.payment_intent=d.payment_intent WHERE o.id=:id
        AND d.status NOT IN ('won','warning_closed') LIMIT 1"""), {"id": order_id}).scalar() is not None


def unrefunded_source(session):
    intent = session.get("payment_intent")
    charge = intent.get("latest_charge") if isinstance(intent, dict) else None
    return bool(session.get("payment_status") == "paid" and isinstance(charge, dict)
                and intent.get("status") == "succeeded" and charge.get("paid") is True
                and charge.get("amount_refunded") == 0 and charge.get("disputed") is False)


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
                WHERE o.id=:id AND o.state IN ('pending','expired') AND src.state='paid'"""), {"id": key}).scalar()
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
                or session.get("livemode") is not live() or session.get("mode") != "payment"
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
        elif paid and state in {"pending", "expired"}:
            # A payment confirmed after the local reservation expired is recovered
            # like an on-time one when no other access overlaps it.
            sub = commercial.current_subscription(db, order["account_id"])
            source, renews, start = order["source_access"], order["renews"], now
            if renews and sub and sub["external_id"] == renews and sub["provider"] == "stripe_pix" and commercial.entitled(sub):
                # Same plan bought early: no overlap, the new period follows the current one.
                start, sub = max(now, sub["period_end"]), None
            source_ok = bool(source and not source_has_refund and not disputed_credit(db, source) and sub and sub["external_id"] == source and sub["provider"] == "stripe_pix"
                             and sub["status"] == "active" and db.execute(text("""SELECT 1 FROM pix_orders
                                 WHERE id=:id AND account_id=:owner AND state='paid'"""),
                                 {"id": source, "owner": order["account_id"]}).scalar())
            if (has_future_access(db, order["account_id"]) or (source and not source_ok)
                    or (not source and stripe.blocks_checkout(sub))):
                state = "conflict"
                logging.getLogger(__name__).warning("PLANET-IA Pix access conflict")
            else:
                state, end = "paid", access_end(start, order["plan"])
                if source:
                    db.execute(text("""UPDATE subscriptions SET status='canceled'
                        WHERE provider='stripe_pix' AND external_id=:source AND account_id=:owner"""),
                               {"source": source, "owner": order["account_id"]})
                db.execute(text("DELETE FROM pix_changes WHERE account_id=:owner"), {"owner": order["account_id"]})
                save_pass(db, order, "active", end)
                db.execute(text("UPDATE pix_orders SET access_start=:start WHERE id=:id"), {"start": start, "id": key})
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
                        next=now + (3600 if state in {"paid", "expired"} else 300), id=key))
        if not event_id and state != order["state"] and state in {"paid", "refunded"}:
            event_id, kind = f"pix_sync_{key}_{state}", "pix.reconciled"
        if event_id:
            db.execute(text("""INSERT OR IGNORE INTO billing_events VALUES ('stripe',:event,:owner,:kind,:status,:now)"""),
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
    if not reconciliation_enabled():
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
            AND (state IN ('pending','conflict') OR (state='paid' AND paid_until>:now)
                 OR (state='expired' AND customer IS NOT NULL AND created>=:recent))
            ORDER BY next_check LIMIT 1"""), {"now": now, "recent": now - LATE_PAYMENT_LOOKBACK}).mappings().first()
        if order:
            db.execute(text("UPDATE pix_orders SET next_check=:next WHERE id=:id"),
                       dict(next=now + (3600 if order["state"] == "expired" else 300), id=order["id"]))
    if not order:
        return
    if order["session_id"]:
        reconcile(get_session(order["session_id"]))
        return
    if order["created"] + 3600 > now:
        return
    if order["customer"]:
        session = stripe._find_session(order["customer"],
                                       lambda item: (item.get("metadata") or {}).get("planet_pix") == order["id"],
                                       **{"created[gte]": order["created"] - 10})
        if session:
            reconcile(get_session(session))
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
            AND NOT (m.kind='reminder' AND EXISTS (SELECT 1 FROM pix_orders r WHERE r.renews=o.id AND r.state='paid'))
            AND m.due<=:now AND m.sent IS NULL AND m.attempts<8 ORDER BY m.due LIMIT 1"""), {"now": now}).mappings().first()
        if not job:
            return
        args = dict(id=job["id"], kind=job["kind"], now=now, next=now + 1800)
        db.execute(text("""UPDATE pix_mail SET attempts=attempts+1,due=:next
            WHERE order_id=:id AND kind=:kind"""), args)
    strings = catalog(job["locale"])
    message = strings["pix.email_" + job["kind"]].format(
        plan=strings["commercial.plan." + job["plan"]],
        date=format_date(datetime.fromtimestamp(job["paid_until"], timezone.utc), job["locale"], True) + " UTC",
    )
    accounts.send_email(job["email"], "PLANET-IA · Pix", message + "\n\n" + stripe.origin() + "/assinatura",
                        "planet-pix-" + job["id"] + "-" + job["kind"])
    with commercial.transaction() as db:
        db.execute(text("UPDATE pix_mail SET sent=:now WHERE order_id=:id AND kind=:kind"), args)


def tick():
    if reconciliation_enabled():
        try:
            refresh_pending()
        except stripe.BillingError:
            logging.getLogger(__name__).warning("PLANET-IA Pix reconciliation retry")
        notify_one()


def admin_refund(actor, order_id):
    """Full refund of one Pix payment, only after an administrator confirms it.

    Used for conflicts (two overlapping accesses) and approved withdrawals. The
    access is closed by reconcile() once Stripe reports the refunded charge."""
    if not refunds_enabled():
        raise stripe.BillingError
    with get_engine().connect() as db:
        order = db.execute(text("SELECT * FROM pix_orders WHERE id=:id"), {"id": order_id}).mappings().first()
    if not order or order["state"] not in {"paid", "conflict"} or not order["session_id"]:
        raise stripe.BillingConflict("refund_unavailable")
    from plantia.services.plan_changes import _locked

    with _locked(order["account_id"]):
        session = get_session(order["session_id"])
        reconcile(session)
        intent = session.get("payment_intent")
        charge = intent.get("latest_charge") if isinstance(intent, dict) else None
        if (not unrefunded_source(session) or not isinstance(charge, dict) or charge.get("disputed") is not False
                or intent.get("id") != order["payment_intent"] or intent.get("amount_received") != order["amount"]):
            # Disputed, partially refunded or otherwise unexpected: decide in the Dashboard.
            raise stripe.BillingConflict("refund_unavailable")
        with commercial.transaction() as db:
            if disputed_credit(db, order_id):
                raise stripe.BillingConflict("refund_unavailable")
            commercial.audit(db, actor, "pix.refund", order_id, {"account_id": order["account_id"],
                                                                 "amount": order["amount"], "state": order["state"]})
        if not refunds_enabled():
            raise stripe.BillingError
        refund = stripe.send("/refunds", {
            "payment_intent": order["payment_intent"], "amount": order["amount"],
            "reason": "requested_by_customer", "metadata[planet_pix]": order_id,
        }, f"planet-{stripe.mode()}-pix-refund-{order_id}")
        if (not re.fullmatch(r"re_[A-Za-z0-9]+", refund.get("id", ""))
                or refund.get("amount") != order["amount"] or refund.get("status") not in {"pending", "succeeded"}):
            raise stripe.BillingError
        reconcile(get_session(order["session_id"]))
    return refund["status"]
