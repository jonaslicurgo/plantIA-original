"""Prepaid plan changes, with no automatic billing for future switches."""

import hashlib
import hmac
import json
from time import time

from sqlalchemy import text

from plantia import commercial
from plantia.database import get_engine
from plantia.services import pix, stripe_billing as stripe

TTL = 300


def eligible(subscription):
    return bool(pix.enabled() and commercial.entitled(subscription)
                and subscription["provider"] == "stripe_pix")


def scheduled(db, owner):
    if not pix.enabled():
        return None
    return db.execute(text("""SELECT c.target_plan,c.effective
        FROM pix_changes c JOIN subscriptions s ON s.provider='stripe_pix'
            AND s.external_id=c.source_access AND s.account_id=c.account_id
        WHERE c.account_id=:owner AND s.status='active' AND s.period_end=c.effective
        AND NOT EXISTS (SELECT 1 FROM subscriptions newer WHERE newer.account_id=c.account_id
            AND newer.status IN ('active','trialing') AND newer.external_id<>c.source_access
            AND newer.period_end>:now)"""), {"owner": owner, "now": int(time())}).mappings().first()


def terms(db, owner, target_id, at):
    current = commercial.current_subscription(db, owner)
    if not eligible(current) or pix.unresolved_conflict(db, owner):
        raise stripe.BillingConflict("plan_unavailable")
    source = db.execute(text("""SELECT id FROM pix_orders WHERE id=:id AND account_id=:owner
        AND state='paid' AND session_id IS NOT NULL"""),
                        {"id": current["external_id"], "owner": owner}).scalar()
    target = db.execute(text("SELECT * FROM commercial_prices WHERE id=:id AND enabled=1"),
                        {"id": target_id}).mappings().first()
    if (not source or not target or not pix.offer(target) or target["plan"] == current["plan"]
            or not getattr(commercial.rules(db), target["plan"] + "_enabled")):
        raise stripe.BillingConflict("plan_unavailable")
    end = current["period_end"]
    start = db.execute(text("SELECT access_start FROM pix_orders WHERE id=:id"), {"id": source}).scalar()
    if start is None:
        checked = current["checked_at"] // 1_000_000_000
        # Historic Pix snapshots record when access was written, possibly a second
        # after calculating its expiration. Recover the original start from both.
        start = next((candidate for candidate in range(max(1, checked - 2), checked + 1)
                      if pix.access_end(candidate, current["plan"]) == end), None)
    if start is None or not start <= at < end:
        raise stripe.BillingConflict("plan_quote_changed")
    deferred = commercial.defer_plan_change(current["plan"], target["plan"])
    if db.execute(text("""SELECT 1 FROM pix_orders WHERE account_id=:owner AND renews=:source
        AND state='paid' AND access_start>:now LIMIT 1"""),
                  {"owner": owner, "source": source, "now": int(time())}).scalar():
        # Do not overlap or undo a separately purchased future period.
        raise stripe.BillingConflict("subscription_has_schedule")
    credit = 0 if deferred else min(target["amount"], current["amount"] * (end - at) // (end - start))
    due = 0 if deferred else target["amount"] - credit
    if not deferred and (due < 50 or pix.disputed_credit(db, source)):
        raise stripe.BillingConflict("plan_unavailable")
    pending = pix.pending(db, owner)
    if pending and (deferred or pending["source_access"] != source or pending["plan"] != target["plan"]):
        raise stripe.BillingConflict("checkout_conflict")
    if pending:
        due = pending["amount"]
        credit = target["amount"] - due
    return dict(owner=owner, source=source, price=target_id, plan=target["plan"], at=at, end=end,
                deferred=deferred, due=due, credit=credit, amount=target["amount"])


def _sign(payload):
    return hmac.new(stripe._setting("KEY").encode(), ("pix-plan:" + payload).encode(), hashlib.sha256).hexdigest()


def quote(owner, target_id):
    now = int(time())
    with get_engine().connect() as db:
        data = terms(db, owner, target_id, now)
    payload = json.dumps(data, separators=(",", ":"))
    return {**data, "currency": "BRL", "effective": data["end"] if data["deferred"] else now,
            "token": "pix:" + payload + "." + _sign(payload)}


def confirm(owner, token, locale):
    if not pix.enabled():
        raise stripe.BillingError
    try:
        payload, signature = token.removeprefix("pix:").rsplit(".", 1)
        if not hmac.compare_digest(_sign(payload), signature):
            raise ValueError
        data = json.loads(payload)
        if data["owner"] != owner or not 0 <= int(time()) - data["at"] < TTL:
            raise ValueError
    except (KeyError, TypeError, ValueError) as exc:
        raise stripe.BillingConflict("plan_quote_expired") from exc
    if not data["deferred"]:
        with get_engine().connect() as db:
            if terms(db, owner, data["price"], data["at"]) != data:
                raise stripe.BillingConflict("plan_quote_changed")
            session_id = db.execute(text("SELECT session_id FROM pix_orders WHERE id=:id AND account_id=:owner"),
                                    {"id": data["source"], "owner": owner}).scalar_one()
        source = pix.get_session(session_id)
        pix.reconcile(source)
        if not pix.unrefunded_source(source):
            raise stripe.BillingConflict("plan_quote_changed")
        return pix.checkout(owner, data["price"], locale, upgrade=data)
    with commercial.transaction() as db:
        if terms(db, owner, data["price"], data["at"]) != data:
            raise stripe.BillingConflict("plan_quote_changed")
        db.execute(text("""INSERT INTO pix_changes(account_id,source_access,target_plan,effective)
            VALUES (:owner,:source,:plan,:end) ON CONFLICT(account_id) DO UPDATE
            SET source_access=excluded.source_access,target_plan=excluded.target_plan,effective=excluded.effective"""), data)
    return None


def undo(owner):
    if not pix.enabled():
        raise stripe.BillingError
    with commercial.transaction() as db:
        db.execute(text("DELETE FROM pix_changes WHERE account_id=:owner"), {"owner": owner})
