"""Stripe plan changes on an existing subscription."""

from contextlib import contextmanager
import hashlib
import hmac
import json
import re
from time import time
from uuid import uuid4

from sqlalchemy import text

from plantia import commercial
from plantia.database import get_engine
from plantia.services import stripe_billing as stripe

TTL = 300
MANAGED = "planet_plan_change"


@contextmanager
def _locked(owner):
    key = uuid4().hex
    now = int(time())
    with stripe.LOCKS[owner % len(stripe.LOCKS)]:
        with commercial.transaction() as db:
            acquired = db.execute(text("""INSERT INTO commercial_change_lock VALUES (:owner,:key,:expiry)
                ON CONFLICT(owner) DO UPDATE SET key=excluded.key, expires=excluded.expires
                WHERE commercial_change_lock.expires<=:now"""),
                {"owner": owner, "key": key, "expiry": now + 120, "now": now}).rowcount
            if not acquired:
                raise stripe.BillingConflict("plan_change_in_progress")
        try:
            yield
        finally:
            with commercial.transaction() as db:
                db.execute(text("DELETE FROM commercial_change_lock WHERE owner=:owner AND key=:key"),
                           {"owner": owner, "key": key})


def _guard():
    if not stripe.ready():
        raise stripe.BillingError


def _schedule(resource, expected):
    if not isinstance(resource, str) or not re.fullmatch(r"sub_sched_[A-Za-z0-9]+", resource):
        raise stripe.BillingConflict("schedule_unavailable")
    path = "/subscription_schedules/" + resource
    result = stripe.send(path)
    if (result.get("id") != resource or result.get("subscription") != expected["id"]
            or result.get("customer") != expected["customer"] or result.get("status") != "active"
            or result.get("livemode") is not (stripe.mode() == "live")):
        raise stripe.BillingConflict("schedule_unavailable")
    return path, result


def _effective_date(schedule):
    phases = schedule.get("phases") or []
    if (schedule.get("metadata") or {}).get(MANAGED) == "1" and len(phases) == 2:
        start = phases[1].get("start_date")
        if type(start) is int and start > int(time()):
            return start
    return None


def scheduled(owner):
    _guard()
    _, current = stripe._active_stripe_subscription(owner)
    if not current.get("schedule"):
        return None
    _, schedule = _schedule(current["schedule"], current)
    return _effective_date(schedule)


def pending(owner):
    """The card plan change waiting for the next billing date, if any."""
    _guard()
    _, current = stripe._active_stripe_subscription(owner)
    if not current.get("schedule"):
        return None
    _, schedule = _schedule(current["schedule"], current)
    effective = _effective_date(schedule)
    if not effective:
        return None
    items = schedule["phases"][1].get("items") or []
    price = items[0].get("price") if items else None
    if isinstance(price, dict):
        price = price.get("id")
    with get_engine().connect() as db:
        plan = db.execute(text("SELECT plan FROM commercial_prices WHERE stripe_price=:price"),
                          {"price": price}).scalar() if price else None
    return {"plan": plan, "effective": effective}


def _context(owner, target_id):
    _guard()
    resource, current = stripe._active_stripe_subscription(owner)
    if current.get("cancel_at") or current.get("cancel_at_period_end") or current.get("pending_update"):
        raise stripe.BillingConflict("subscription_has_pending_action")
    items = (current.get("items") or {}).get("data", [])
    if len(items) != 1 or items[0].get("quantity") != 1:
        raise stripe.BillingConflict("subscription_items_unsupported")
    item = items[0]
    item_id = item.get("id", "")
    old_price = (item.get("price") or {}).get("id")
    start, end = item.get("current_period_start"), item.get("current_period_end")
    if not re.fullmatch(r"si_[A-Za-z0-9]+", item_id) or not all(type(x) is int for x in (start, end)):
        raise stripe.BillingError
    with get_engine().connect() as db:
        old = db.execute(text("SELECT * FROM commercial_prices WHERE stripe_price=:price"),
                         {"price": old_price}).mappings().first()
        target = db.execute(text("SELECT * FROM commercial_prices WHERE id=:id AND enabled=1"),
                            {"id": target_id}).mappings().first()
        if (not old or not target or old["plan"] == target["plan"] or old["market"] != target["market"]
                or old["currency"] != target["currency"] or not target["stripe_price"]
                or not stripe.new_checkout_price(target) or not getattr(commercial.rules(db), target["plan"] + "_enabled")):
            raise stripe.BillingConflict("plan_unavailable")
    provider_price = stripe.send("/prices/" + target["stripe_price"])
    if not provider_price.get("active") or not stripe._same_price(provider_price, target):
        raise stripe.BillingError
    old_annual, new_annual = old["plan"].endswith("annual"), target["plan"].endswith("annual")
    defer = commercial.defer_plan_change(old["plan"], target["plan"])
    return resource, current, item, target, defer, old_annual != new_annual, start, end


def _sign(payload):
    return hmac.new(stripe._setting("KEY").encode(), b"plan-change:" + payload.encode(), hashlib.sha256).hexdigest()


def _preview(context, at):
    _, current, item, target, defer, reanchor, _, end = context
    if defer:
        return {"due": 0, "credit": 0, "discount": 0, "estimate": target["amount"], "next_bill": end}
    params = {
        "subscription": current["id"], "subscription_details[items][0][id]": item["id"],
        "subscription_details[items][0][price]": target["stripe_price"],
        "subscription_details[proration_behavior]": "always_invoice",
        "subscription_details[proration_date]": at,
    }
    if reanchor:
        params["subscription_details[billing_cycle_anchor]"] = "now"
    bill = stripe.send("/invoices/create_preview", params)
    lines = (bill.get("lines") or {}).get("data", [])
    if (bill.get("currency") != target["currency"].lower() or type(bill.get("amount_due")) is not int
            or (bill.get("lines") or {}).get("has_more")):
        raise stripe.BillingError
    credit = sum(-line["amount"] for line in lines if line.get("amount", 0) < 0 and
                 ((line.get("parent") or {}).get("subscription_item_details") or {}).get("proration"))
    discounts = sum(discount.get("amount", 0) for discount in bill.get("total_discount_amounts") or [])
    # The interval switch anchors the new paid period at confirmation.
    next_bill = end
    if reanchor:
        from datetime import datetime, timezone
        date = datetime.fromtimestamp(at, timezone.utc)
        try:
            next_bill = int(date.replace(year=date.year + 1).timestamp())
        except ValueError:
            next_bill = int(date.replace(year=date.year + 1, day=28).timestamp())
    return {"due": bill["amount_due"], "credit": credit, "discount": discounts,
            "estimate": target["amount"], "next_bill": next_bill}


def quote(owner, target_id):
    context = _context(owner, target_id)
    _, current, item, target, defer, _, _, end = context
    if current.get("schedule"):
        raise stripe.BillingConflict("subscription_has_schedule")
    at = int(time())
    amounts = _preview(context, at)
    snapshot = [owner, current["id"], item["price"]["id"], target_id, target["stripe_price"], end, at,
                defer, amounts]
    payload = json.dumps(snapshot, separators=(",", ":"), sort_keys=True)
    return {**amounts, "currency": target["currency"], "plan": target["plan"], "deferred": defer,
            "effective": end if defer else at, "token": payload + "." + _sign(payload)}


def _apply_schedule(context, key):
    _, current, item, target, _, _, start, end = context
    # Replaying a confirmation uses Stripe's original creation result. If another
    # schedule appeared in the meantime Stripe or the ownership check rejects it.
    created = stripe.send("/subscription_schedules", {"from_subscription": current["id"]}, key + "-create")
    if current.get("schedule") and current["schedule"] != created.get("id"):
        raise stripe.BillingConflict("subscription_has_schedule")
    path, schedule = _schedule(created.get("id"), current)
    if _effective_date(schedule):
        return
    phase = (schedule.get("phases") or [{}])[0]
    try:
        _configure_schedule(path, phase, item, target, start, end, key)
    except stripe.BillingConflict:
        stripe.send(path + "/release", {}, key + "-rollback")
        raise


def _configure_schedule(path, phase, item, target, start, end, key):
    params = {
        "end_behavior": "release", "proration_behavior": "none", f"metadata[{MANAGED}]": "1",
        "phases[0][start_date]": phase.get("start_date", start), "phases[0][end_date]": end,
        "phases[0][items][0][price]": item["price"]["id"], "phases[0][items][0][quantity]": 1,
        "phases[0][proration_behavior]": "none",
        "phases[1][start_date]": end, "phases[1][iterations]": 1,
        "phases[1][billing_cycle_anchor]": "phase_start",
        "phases[1][proration_behavior]": "none", "phases[1][items][0][price]": target["stripe_price"],
        "phases[1][items][0][quantity]": 1,
    }
    # Carry the current discount only across the remainder of the existing phase.
    discounts = phase.get("discounts") or []
    for index, discount in enumerate(discounts):
        identifier = discount.get("discount") if isinstance(discount, dict) else discount
        if not identifier:
            raise stripe.BillingConflict("schedule_discount_unsupported")
        params[f"phases[0][discounts][{index}][discount]"] = identifier
    # Preserve provider-supplied tax defaults; refuse uncommon phase overrides
    # instead of silently replacing them with account defaults.
    if phase.get("add_invoice_items") or phase.get("default_tax_rates") or any(
            line.get("tax_rates") or line.get("discounts") for line in phase.get("items", [])):
        raise stripe.BillingConflict("schedule_phase_unsupported")
    for index in (0, 1):
        if phase.get("collection_method"):
            params[f"phases[{index}][collection_method]"] = phase["collection_method"]
        if (phase.get("automatic_tax") or {}).get("enabled"):
            params[f"phases[{index}][automatic_tax][enabled]"] = "true"
        if phase.get("default_payment_method"):
            params[f"phases[{index}][default_payment_method]"] = phase["default_payment_method"]
    params["phases[1][discounts]"] = ""
    try:
        stripe.send(path, params, key + "-configure")
    except stripe.StripeAPIError as error:
        if error.status in {400, 401, 403, 404}:
            stripe.send(path + "/release", {}, key + "-rollback")
        raise


def confirm(owner, token):
    _guard()
    try:
        payload, signature = token.rsplit(".", 1)
        if not re.fullmatch(r"[0-9a-f]{64}", signature) or not hmac.compare_digest(_sign(payload), signature):
            raise ValueError
        account, subscription, source, target_id, price, end, at, defer, amounts = json.loads(payload)
        if account != owner or not 0 <= int(time()) - at < TTL:
            raise ValueError
    except (ValueError, TypeError):
        raise stripe.BillingConflict("plan_quote_expired") from None
    with _locked(owner):
        context = _context(owner, target_id)
        resource, current, item, target, deferred, reanchor, _, period_end = context
        if (current["id"], item["price"]["id"], target["stripe_price"], period_end, deferred) != (
            subscription, source, price, end, defer
        ) or _preview(context, at) != amounts:
            raise stripe.BillingConflict("plan_quote_changed")
        key = f"planet-{stripe.mode()}-plan-" + signature
        if deferred:
            _apply_schedule(context, key)
            stripe.refresh_after_change(current["id"], current["customer"])
            return "scheduled"
        if current.get("schedule"):
            raise stripe.BillingConflict("subscription_has_schedule")
        params = {
            "items[0][id]": item["id"], "items[0][price]": price, "items[0][quantity]": 1,
            "proration_behavior": "always_invoice", "proration_date": at,
            "payment_behavior": "pending_if_incomplete",
        }
        if reanchor:
            params["billing_cycle_anchor"] = "now"
        result = stripe.send(resource, params, key)
        if (result.get("id") != subscription or result.get("customer") != current["customer"]
                or result.get("livemode") is not (stripe.mode() == "live")):
            raise stripe.BillingError
        stripe.refresh_after_change(subscription, current["customer"])
        return "payment_pending" if result.get("pending_update") else "updated"


def undo(owner):
    _guard()
    with _locked(owner):
        _, current = stripe._active_stripe_subscription(owner)
        if current.get("schedule"):
            path, schedule = _schedule(current["schedule"], current)
            if not _effective_date(schedule):
                raise stripe.BillingConflict("schedule_unavailable")
            stripe.send(path + "/release", {}, f"planet-{stripe.mode()}-release-" + schedule["id"])
            stripe.refresh_after_change(current["id"], current["customer"])
