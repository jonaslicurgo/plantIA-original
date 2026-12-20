"""Stripe adapter with separate test and explicitly enabled live deployments."""

import hashlib
import hmac
import json
import logging
import os
import re
from threading import Lock
from time import time, time_ns
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from sqlalchemy import text

from plantia.commercial import SubscriptionSnapshot, apply_subscription, current_subscription, entitled, rules, transaction
from plantia.database import get_engine

INVOICE_EVENTS = {"invoice.paid", "invoice.payment_failed"}
EVENTS = INVOICE_EVENTS | {
    "customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted",
    "customer.subscription.paused", "customer.subscription.resumed",
}
BLOCK_CHECKOUT = ("unmapped", "active", "trialing", "past_due", "unpaid", "incomplete", "paused")
LOCKS = tuple(Lock() for _ in range(32))
MAX_PAGES = 20
PREMIUM_INTRO_BASE_AMOUNT = 3990
PREMIUM_INTRO_DISCOUNT = 1000
PREMIUM_INTRO_CYCLES = 3
# Premium Monthly launch offer per market: first three cycles discounted, then the
# regular price. Brazil keeps its original coupon setting; other markets use a
# coupon the catalog synchronisation creates under a fixed identifier.
INTRO = {
    "BR": {"currency": "BRL", "base": PREMIUM_INTRO_BASE_AMOUNT, "discount": PREMIUM_INTRO_DISCOUNT,
           "offer": "br-premium-monthly-2990x3-3990-v1", "setting": "PREMIUM_INTRO_COUPON"},
    "INTL": {"currency": "USD", "base": 999, "discount": 200,
             "offer": "intl-premium-monthly-799x3-999-v1", "setting": "PREMIUM_INTRO_COUPON_INTL",
             "coupon": "planet-intl-premium-intro-v1"},
}


class BillingError(Exception):
    pass


class StripeAPIError(BillingError):
    def __init__(self, status):
        self.status = status
        super().__init__(status)


class BillingConflict(BillingError):
    def __init__(self, reason="checkout_conflict"):
        self.reason = reason
        super().__init__(reason)


class InvalidEvent(BillingError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


CLIENT = build_opener(NoRedirect())


def mode():
    return os.getenv("PLANET_STRIPE_MODE", "test")


def _setting(name):
    if mode() == "live":
        return os.getenv("PLANET_STRIPE_LIVE_" + name, "").strip()
    return (os.getenv("PLANET_STRIPE_TEST_" + name, "").strip()
            or os.getenv("PLANET_STRIPE_" + name, "").strip())


def ready():
    selected = mode()
    deployment = os.getenv("PLANET_DEPLOYMENT", "")
    railway = os.getenv("RAILWAY_ENVIRONMENT_NAME", "").lower()
    if selected == "live":
        if (deployment != "production" or railway not in {"", "production"}
                or os.getenv("PLANET_STRIPE_LIVE_ENABLED") != "1"):
            return False
    elif selected != "test" or deployment == "production" or railway == "production":
        return False
    return bool(re.fullmatch(fr"(?:sk|rk)_{selected}_[A-Za-z0-9]+", _setting("KEY"))
                and _setting("WEBHOOK_SECRET").startswith("whsec_"))


def bind_database(db):
    """Keep provider IDs and price mappings isolated by database, including legacy data."""
    db.execute(text("""CREATE TABLE IF NOT EXISTS stripe_database_mode (
        id INTEGER PRIMARY KEY CHECK(id=1), mode TEXT NOT NULL CHECK(mode IN ('test','live')))"""))
    bound = db.execute(text("SELECT mode FROM stripe_database_mode WHERE id=1")).scalar()
    selected = mode()
    if selected not in {"test", "live"}:
        raise RuntimeError("Invalid Stripe mode")
    if bound and bound != selected:
        raise RuntimeError("Stripe database belongs to a different mode")
    if bound:
        return
    if selected == "live" and not ready():
        return
    legacy_data = db.execute(text("""SELECT 1 FROM commercial_prices WHERE stripe_price IS NOT NULL
        UNION ALL SELECT 1 FROM billing_customers WHERE provider='stripe'
        UNION ALL SELECT 1 FROM subscriptions WHERE provider='stripe'
        UNION ALL SELECT 1 FROM billing_events WHERE provider='stripe'
        UNION ALL SELECT 1 FROM checkout_pending LIMIT 1""")).first()
    if selected == "live" and legacy_data:
        raise RuntimeError("Unclassified Stripe records require review before enabling live mode")
    if legacy_data or ready():
        db.execute(text("INSERT INTO stripe_database_mode VALUES (1,:mode)"), {"mode": selected})


def send(path, data=None, idempotency=None, *, method=None, api_version="2025-03-31.basil"):
    if not ready():
        raise BillingError
    headers = {"Authorization": "Bearer " + _setting("KEY"),
               "Stripe-Version": api_version}
    payload = None
    if data is not None:
        payload = urlencode(data).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if idempotency:
        headers["Idempotency-Key"] = idempotency
    try:
        with CLIENT.open(Request("https://api.stripe.com/v1" + path, headers=headers, data=payload, method=method), timeout=8) as res:
            result = json.loads(res.read(1024 * 1024))
    except HTTPError as exc:
        with exc:
            try:
                error = json.loads(exc.read(4096)).get("error", {})
                code = error.get("code")
            except (AttributeError, OSError, ValueError):
                code = None
        diagnostic = code if code in (
            "resource_missing", "parameter_invalid_integer", "parameter_unknown",
            "coupon_expired", "idempotency_key_in_use", "checkout_session_not_open",
            "api_key_expired", "rate_limit", "permission_denied",
        ) else "other"
        operation = path.split("/", 2)[1]
        logging.getLogger(__name__).warning("PLANET-IA Stripe request failed operation=%s status=%s code=%s",
                                            operation, exc.code, diagnostic)
        raise StripeAPIError(exc.code) from None
    except (URLError, OSError, ValueError):
        logging.getLogger(__name__).warning("PLANET-IA Stripe transport or response error")
        raise BillingError from None
    if not isinstance(result, dict) or ("livemode" in result and result["livemode"] is not (mode() == "live")):
        raise BillingError
    return result


def origin():
    url = os.getenv("PLANET_PUBLIC_ORIGIN", "").rstrip("/")
    parsed = urlsplit(url)
    if (parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"})) or (
        not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment
    ):
        raise BillingError
    return url


def redirect_url(result, host):
    url = result.get("url", "")
    parsed = urlsplit(url) if isinstance(url, str) else None
    if not parsed or parsed.scheme != "https" or parsed.netloc != host:
        raise BillingError
    return url


def account_customer(owner):
    with get_engine().connect() as db:
        return db.execute(text("SELECT external_id FROM billing_customers WHERE account_id=:owner AND provider='stripe'"),
                          {"owner": owner}).scalar()


def customer(owner):
    existing = account_customer(owner)
    if existing:
        return existing
    with get_engine().connect() as db:
        namespace = db.execute(text("SELECT namespace FROM commercial_installation WHERE id=1")).scalar_one()
    params = {"metadata[planet_account]": owner}
    if test_clocks_enabled():
        # Sandbox homologation: one clock per customer, advanced in the Stripe
        # Dashboard to reach renewals and the end of the promotion.
        clock = send("/test_helpers/test_clocks", {"frozen_time": int(time()), "name": f"PLANET-IA {owner}"},
                     f"planet-test-clock-{namespace}-{owner}")
        if not re.fullmatch(r"clock_[A-Za-z0-9]+", clock.get("id", "")):
            raise BillingError
        params["test_clock"] = clock["id"]
    result = send("/customers", params, f"planet-{mode()}-customer-{namespace}-{owner}")
    identifier = result.get("id", "")
    if not re.fullmatch(r"cus_[A-Za-z0-9]+", identifier):
        raise BillingError
    with transaction() as db:
        db.execute(text("INSERT OR IGNORE INTO billing_customers VALUES (:owner,'stripe',:id)"),
                   {"owner": owner, "id": identifier})
    result = account_customer(owner)
    if not result:
        raise BillingError
    return result


def _same_price(provider_price, local_price):
    recurring = provider_price.get("recurring") or {}
    return (
        provider_price.get("unit_amount") == local_price["amount"]
        and provider_price.get("currency") == local_price["currency"].lower()
        and recurring.get("interval") == ("year" if local_price["plan"] in {"annual", "plus_annual"} else "month")
        and recurring.get("interval_count") == 1
        and provider_price.get("livemode", False) is (mode() == "live")
    )


def premium_intro(price):
    offer = INTRO.get(price["market"])
    return bool(offer and (price["plan"], price["currency"], price["amount"]) == (
        "monthly", offer["currency"], offer["base"]))


def intro_discount(price):
    return INTRO[price["market"]]["discount"] if premium_intro(price) else 0


def new_checkout_price(price):
    # Legacy Premium prices remain valid for webhook reconciliation only.
    return price["plan"] != "monthly" or price["market"] not in INTRO or premium_intro(price)


def portal_configuration():
    value = _setting("PORTAL_CONFIGURATION")
    return value if re.fullmatch(r"bpc_[A-Za-z0-9]+", value) else None


def premium_intro_coupon(market="BR"):
    offer = INTRO.get(market)
    if not offer:
        return None
    coupon_id = _setting(offer["setting"])
    if not coupon_id and offer.get("coupon"):
        # Created by sync_catalog; only offered once it was created and verified.
        with get_engine().connect() as db:
            coupon_id = db.execute(text("""SELECT value FROM stripe_catalog WHERE key=:key"""),
                                   {"key": "coupon:" + market}).scalar() or ""
    return coupon_id if re.fullmatch(r"[A-Za-z0-9_-]{1,80}", coupon_id) else None


def _check_intro_coupon(coupon_id, product, market="BR"):
    offer = INTRO[market]
    coupon = send("/coupons/" + coupon_id + "?expand%5B%5D=applies_to")
    required = {
        "id": coupon_id, "livemode": mode() == "live", "valid": True,
        "amount_off": offer["discount"], "currency": offer["currency"].lower(), "duration": "repeating",
        "duration_in_months": PREMIUM_INTRO_CYCLES, "max_redemptions": None, "redeem_by": None,
    }
    invalid = [field for field, expected in required.items() if coupon.get(field) != expected]
    for field in ("livemode", "valid"):
        if type(coupon.get(field)) is not bool and field not in invalid:
            invalid.append(field)
    if not product or (coupon.get("applies_to") or {}).get("products") != [product]:
        invalid.append("applies_to")
    if invalid:
        logging.getLogger(__name__).warning("PLANET-IA Stripe promotion validation failed fields=%s", ",".join(invalid))
        raise BillingError


def pending_checkout(db, owner, now):
    return db.execute(text("SELECT * FROM checkout_pending WHERE account_id=:owner AND expires>:now"),
                      {"owner": owner, "now": now}).mappings().first()


def card_attempt(db, owner, now):
    if not card_reconciliation_enabled():
        return pending_checkout(db, owner, now)
    return db.execute(text("SELECT * FROM checkout_pending WHERE account_id=:owner"),
                      {"owner": owner}).mappings().first()


def clear_attempt(db, owner, key):
    db.execute(text("DELETE FROM checkout_pending WHERE account_id=:owner AND request_key=:key"),
               {"owner": owner, "key": key})


def _reserve_checkout(db, owner, price_id, now):
    key, expires = f"planet-{mode()}-checkout-{uuid4().hex}", now + 3600
    db.execute(text("""INSERT INTO checkout_pending(account_id,price_id,request_key,expires,url,session_id)
        VALUES (:owner,:price,:key,:expires,NULL,NULL)
        ON CONFLICT(account_id) DO UPDATE SET price_id=excluded.price_id,
        request_key=excluded.request_key, expires=excluded.expires, url=NULL, session_id=NULL, next_check=0"""),
               {"owner": owner, "price": price_id, "key": key, "expires": expires})
    return key, expires


def _release_unused(owner, key):
    with transaction() as db:
        db.execute(text("""DELETE FROM checkout_pending
            WHERE account_id=:owner AND request_key=:key AND url IS NULL"""),
                   {"owner": owner, "key": key})


def _session_id(value):
    prefix = "live" if mode() == "live" else "test"
    if isinstance(value, str) and re.fullmatch(rf"cs_{prefix}_[A-Za-z0-9_]+", value):
        return value
    return None


def _pending_session(owner, pending):
    if not pending["url"]:
        raise BillingConflict("checkout_creation_pending")
    url = redirect_url(pending, "checkout.stripe.com")
    path_id = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    session_id = _session_id(pending["session_id"]) or _session_id(path_id)
    identifier = account_customer(owner)
    if not identifier:
        raise BillingConflict("checkout_session_unrecognized")
    if not session_id:
        session_id = _find_session(identifier, lambda item: item.get("url") == url)
    if not session_id:
        raise BillingConflict("checkout_session_unrecognized")
    resource = "/checkout/sessions/" + session_id
    session = send(resource)
    if session.get("id") != session_id or session.get("customer") != identifier:
        raise BillingConflict("checkout_customer_mismatch")
    return resource, session


def _list_sessions(identifier, **filters):
    """All Checkout Sessions of a customer, following Stripe pagination."""
    query = {"customer": identifier, "limit": 100, **filters}
    for _ in range(MAX_PAGES):
        page = send("/checkout/sessions?" + urlencode(query))
        data = page.get("data")
        if not isinstance(data, list):
            raise BillingError
        yield from data
        if not page.get("has_more"):
            return
        last = data[-1].get("id") if data else None
        if not isinstance(last, str):
            raise BillingError
        query["starting_after"] = last
    # Refuse to decide on a partial history.
    raise BillingConflict("checkout_creation_pending")


def _find_session(identifier, predicate, **filters):
    for item in _list_sessions(identifier, **filters):
        if predicate(item):
            session = _session_id(item.get("id"))
            if not session:
                raise BillingError
            return session
    return None


def _expire_checkout(owner, pending):
    resource, session = _pending_session(owner, pending)
    session_id, identifier = session["id"], session["customer"]
    if session.get("status") == "open":
        session = send(resource + "/expire", {})
    if (session.get("id") != session_id or session.get("customer") != identifier
            or session.get("status") != "expired"):
        raise BillingConflict("checkout_session_not_expired")


def settle_card_attempt(owner, attempt):
    """Replace only a session Stripe confirms can no longer take payment."""
    if not attempt["url"] and card_reconciliation_enabled() and attempt["expires"] <= int(time()):
        identifier = account_customer(owner)
        if not identifier:
            return
        for session in _list_sessions(identifier, **{"created[gte]": attempt["expires"] - 3610}):
            if session.get("mode") != "subscription":
                continue
            status = session.get("status")
            if status == "complete":
                sync_completed_card(session, identifier)
            elif status != "expired":
                raise BillingConflict("checkout_creation_pending")
        return
    if card_reconciliation_enabled():
        _, session = _pending_session(owner, attempt)
        if session.get("status") == "complete":
            return sync_completed_card(session, session["customer"])
    _expire_checkout(owner, attempt)


def sync_completed_card(session, customer_id):
    identifier = session.get("subscription")
    if not isinstance(identifier, str) or not re.fullmatch(r"sub_[A-Za-z0-9]+", identifier):
        raise BillingConflict("checkout_session_not_expired")
    status = sync_subscription(identifier, expected_customer=customer_id)
    if status not in {"canceled", "incomplete_expired"}:
        raise BillingConflict("subscription_blocked")


def refresh_card():
    if not card_reconciliation_enabled() or not ready():
        return
    now = int(time())
    with transaction() as db:
        attempt = db.execute(text("""SELECT * FROM checkout_pending WHERE (expires<=:now OR session_id IS NOT NULL) AND next_check<=:now
            ORDER BY next_check, expires LIMIT 1"""), {"now": now}).mappings().first()
        if attempt:
            db.execute(text("UPDATE checkout_pending SET next_check=:next WHERE request_key=:key"),
                       {"next": now + 300, "key": attempt["request_key"]})
    if attempt:
        owner = attempt["account_id"]
        with LOCKS[owner % len(LOCKS)]:
            try:
                if attempt["expires"] > now:
                    _, session = _pending_session(owner, attempt)
                    if session.get("status") == "open":
                        return
                settle_card_attempt(owner, attempt)
            except BillingConflict:
                return
            with transaction() as db:
                clear_attempt(db, owner, attempt["request_key"])


def refresh_subscription():
    if not card_reconciliation_enabled() or not ready():
        return
    now = int(time())
    with get_engine().connect() as db:
        row = db.execute(text("""SELECT external_id FROM subscriptions
            WHERE provider='stripe' AND status IN ('active','trialing','past_due','incomplete','unmapped','unpaid','paused')
            AND checked_at<:cutoff ORDER BY checked_at LIMIT 1"""),
            {"cutoff": (now - 900) * 1_000_000_000}).first()
    if row:
        sync_subscription(row.external_id)


def blocks_checkout(subscription):
    return bool(subscription and (
        entitled(subscription) or (subscription["provider"] != "stripe_pix"
                                   and subscription["status"] in BLOCK_CHECKOUT)
    ))


def staging_card_only():
    return mode() == "test" and os.getenv("PLANET_DEPLOYMENT") == "staging"


def test_clocks_enabled():
    """Staging Sandbox only, with an explicit switch; never in live mode."""
    return staging_card_only() and os.getenv("PLANET_STRIPE_TEST_CLOCKS") == "1"


def card_reconciliation_enabled():
    # Billing recovery and the Sandbox-only Checkout presentation are separate.
    return staging_card_only() or (mode() == "live" and ready())


def reconcile_existing_live_customer(identifier):
    """Cover older live purchases whose reservation was already removed."""
    payload = send("/subscriptions?" + urlencode({"customer": identifier, "status": "all", "limit": 100}))
    subscriptions = payload.get("data")
    if not isinstance(subscriptions, list) or payload.get("has_more") is not False:
        raise BillingError
    for subscription in subscriptions:
        if subscription.get("status") in BLOCK_CHECKOUT:
            sub_id = subscription.get("id", "")
            if not isinstance(sub_id, str) or not re.fullmatch(r"sub_[A-Za-z0-9]+", sub_id):
                raise BillingError
            status = sync_subscription(sub_id, expected_customer=identifier)
            if status not in {"canceled", "incomplete_expired"}:
                raise BillingConflict("subscription_blocked")


def reusable_card_session(session):
    # Recurring plans are sold by card only, in every mode. Pix uses its own
    # one-off Checkout, so a session offering other methods is never reused.
    return (session.get("payment_method_types") == ["card"]
            and (session.get("metadata") or {}).get("planet_link_display") == "never")


def checkout(owner, price_id, accept_intro=False):
    from plantia.services import pix

    public = origin()
    with LOCKS[owner % len(LOCKS)]:
        now = int(time())
        with transaction() as db:
            sub = current_subscription(db, owner)
            if blocks_checkout(sub) or pix.has_future_access(db, owner):
                raise BillingConflict("subscription_blocked")
            price = db.execute(text("SELECT * FROM commercial_prices WHERE id=:id AND enabled=1"),
                               {"id": price_id}).mappings().first()
            if not price or not price["stripe_price"] or not getattr(rules(db), price["plan"] + "_enabled"):
                raise BillingError
            if not new_checkout_price(price):
                raise BillingConflict("legacy_price")
            intro = premium_intro(price)
            coupon_id = premium_intro_coupon(price["market"]) if intro else None
            if intro and not accept_intro:
                raise BillingConflict("intro_consent_required")
            if intro and not coupon_id:
                raise BillingError
            pix_pending = pix.pending(db, owner)
            if pix.unresolved_conflict(db, owner):
                raise BillingConflict("checkout_conflict")
        if pix_pending:
            pix.expire_attempt(pix_pending)
        with transaction() as db:
            if (blocks_checkout(current_subscription(db, owner)) or pix.has_future_access(db, owner)
                    or pix.pending(db, owner) or pix.unresolved_conflict(db, owner)):
                raise BillingConflict("subscription_blocked")
            pending = card_attempt(db, owner, now)
            replace_pending = pending and (pending["price_id"] != price_id or pending["expires"] <= now)
            if pending:
                request_key, expires = pending["request_key"], pending["expires"]
            else:
                request_key, expires = _reserve_checkout(db, owner, price_id, now)
        if pending and not replace_pending and pending["url"]:
            _, session = _pending_session(owner, pending)
            status = session.get("status")
            if status == "open" and reusable_card_session(session):
                return redirect_url(pending, "checkout.stripe.com")
            if status == "complete" and card_reconciliation_enabled():
                sync_completed_card(session, session["customer"])
                replace_pending = True
            elif status not in {"open", "expired"}:
                raise BillingConflict("checkout_session_not_expired")
            replace_pending = True
        try:
            configured = send("/prices/" + price["stripe_price"])
            if not configured.get("active") or not _same_price(configured, price):
                logging.getLogger(__name__).warning("PLANET-IA Stripe price validation failed plan=%s", price["plan"])
                raise BillingError
            if intro:
                _check_intro_coupon(coupon_id, configured.get("product"), price["market"])
        except BillingError:
            # Only a reservation created by this attempt is eligible for release.
            if not pending:
                _release_unused(owner, request_key)
            raise
        if replace_pending:
            settle_card_attempt(owner, pending)
            now = int(time())
            with transaction() as db:
                sub = current_subscription(db, owner)
                current = card_attempt(db, owner, now)
                if blocks_checkout(sub) or pix.has_future_access(db, owner):
                    raise BillingConflict("subscription_blocked")
                if not current or current["request_key"] != request_key:
                    raise BillingConflict("checkout_changed")
                request_key, expires = _reserve_checkout(db, owner, price_id, now)
            logging.getLogger(__name__).info("PLANET-IA Stripe Checkout replaced expired session")
        fresh = not pending or replace_pending
        try:
            existing_customer = account_customer(owner) if fresh and mode() == "live" else None
            identifier = customer(owner)
            if existing_customer:
                reconcile_existing_live_customer(identifier)
        except BillingError:
            if fresh:
                _release_unused(owner, request_key)
            raise
        params = {
            "mode": "subscription", "customer": identifier, "expires_at": expires,
            "billing_address_collection": "required", "line_items[0][price]": price["stripe_price"],
            "line_items[0][quantity]": 1, "success_url": public + "/assinatura",
            "cancel_url": public + "/assinatura",
        }
        if card_reconciliation_enabled():
            params["metadata[planet_card_attempt]"] = request_key
        # Card only: wallets, Boleto or Pix in a subscription would leave it
        # incomplete outside the flows the application reconciles.
        params["payment_method_types[0]"] = "card"
        if intro:
            params["discounts[0][coupon]"] = coupon_id
            params["subscription_data[metadata][planet_offer]"] = INTRO[price["market"]]["offer"]
        if price["market"] == "INTL":
            # USD prices; Stripe may present the customer's local currency.
            params["adaptive_pricing[enabled]"] = "true"
        params["metadata[planet_market]"] = price["market"]
        params["wallet_options[link][display]"] = "never"
        params["metadata[planet_link_display]"] = "never"
        # The first Basil version does not expose the Checkout wallet option.
        checkout_options = {"api_version": "2025-04-30.basil"}
        try:
            result = send("/checkout/sessions", params, request_key, **checkout_options)
        except StripeAPIError as error:
            if fresh and error.status in {400, 401, 403, 404}:
                _release_unused(owner, request_key)
            raise
        url = redirect_url(result, "checkout.stripe.com")
        with transaction() as db:
            db.execute(text("UPDATE checkout_pending SET url=:url, session_id=:id WHERE account_id=:owner AND request_key=:key"),
                       {"url": url, "id": _session_id(result.get("id")), "owner": owner, "key": request_key})
        from plantia import central_bridge  # opcional; nunca levanta exceção
        central_bridge.on_checkout_started(owner, _session_id(result.get("id")) or request_key, price["plan"])
        return url


def manage_checkout(owner, *, cancel=False):
    with LOCKS[owner % len(LOCKS)]:
        with get_engine().connect() as db:
            sub = current_subscription(db, owner)
            if blocks_checkout(sub):
                raise BillingConflict("subscription_blocked")
            pending = card_attempt(db, owner, int(time()))
        if not pending:
            return "/assinatura"
        if cancel or pending["expires"] <= int(time()):
            settle_card_attempt(owner, pending)
        else:
            _, session = _pending_session(owner, pending)
            if session.get("status") == "open":
                if reusable_card_session(session):
                    return redirect_url(pending, "checkout.stripe.com")
                _expire_checkout(owner, pending)
            elif session.get("status") == "complete" and card_reconciliation_enabled():
                sync_completed_card(session, session["customer"])
            elif session.get("status") != "expired":
                raise BillingConflict("checkout_session_not_expired")
        with transaction() as db:
            db.execute(text("DELETE FROM checkout_pending WHERE account_id=:owner AND request_key=:key"),
                       {"owner": owner, "key": pending["request_key"]})
        return "/assinatura"


def resume_checkout(owner):
    return manage_checkout(owner)


def cancel_checkout(owner):
    return manage_checkout(owner, cancel=True)


def _active_stripe_subscription(owner):
    customer_id = account_customer(owner)
    with get_engine().connect() as db:
        local = current_subscription(db, owner)
    if not customer_id or not entitled(local) or local["provider"] != "stripe":
        raise BillingConflict("subscription_not_manageable")
    identifier = local["external_id"]
    if not re.fullmatch(r"sub_[A-Za-z0-9]+", identifier):
        raise BillingError
    resource = "/subscriptions/" + identifier
    current = send(resource)
    if (current.get("id") != identifier or current.get("customer") != customer_id
            or current.get("livemode") is not (mode() == "live")
            or current.get("status") not in {"active", "trialing"}):
        raise BillingConflict("subscription_not_manageable")
    return resource, current


def set_renewal(owner, cancel_at_period_end):
    if not ready():
        raise BillingError
    from plantia.services.plan_changes import _locked

    with _locked(owner):
        resource, current = _active_stripe_subscription(owner)
        if current.get("schedule"):
            raise BillingConflict("subscription_has_schedule")
        if bool(current.get("cancel_at_period_end")) == cancel_at_period_end:
            if current.get("cancel_at") and not cancel_at_period_end:
                raise BillingConflict("subscription_has_schedule")
            return "/assinatura"
        changed = send(resource, {"cancel_at_period_end": str(cancel_at_period_end).lower()},
                       f"planet-{mode()}-renewal-{uuid4().hex}")
        if (changed.get("id") != current["id"] or changed.get("customer") != current["customer"]
                or changed.get("livemode") is not (mode() == "live")
                or changed.get("cancel_at_period_end") is not cancel_at_period_end):
            raise BillingError
    # Show the new state at once; the signed webhook converges to the same snapshot.
    refresh_after_change(current["id"], current["customer"])
    return "/assinatura"


def refresh_after_change(identifier, customer_id):
    try:
        sync_subscription(identifier, expected_customer=customer_id)
    except BillingError:
        logging.getLogger(__name__).warning("PLANET-IA Stripe snapshot deferred to webhook")


def portal(owner):
    identifier = account_customer(owner)
    configuration_id = portal_configuration()
    if not identifier or not configuration_id:
        raise BillingError
    configuration = send("/billing_portal/configurations/" + configuration_id)
    updates = (configuration.get("features") or {}).get("subscription_update") or {}
    if (configuration.get("id") != configuration_id or configuration.get("active") is not True
            or configuration.get("livemode") is not (mode() == "live") or updates.get("enabled") is not False):
        raise BillingError
    result = send("/billing_portal/sessions", {
        "customer": identifier, "configuration": configuration_id, "return_url": origin() + "/assinatura",
    })
    return redirect_url(result, "billing.stripe.com")


def verify(body, header):
    if not ready():
        raise BillingError
    fields = [part.strip().split("=", 1) for part in header.split(",") if "=" in part]
    stamps = [value for key, value in fields if key == "t"]
    if len(stamps) != 1 or not re.fullmatch(r"[0-9]{1,12}", stamps[0]):
        raise InvalidEvent
    if abs(int(stamps[0]) - int(time())) > 300:
        raise InvalidEvent
    digest = hmac.new(_setting("WEBHOOK_SECRET").encode(),
                      stamps[0].encode() + b"." + body, hashlib.sha256).hexdigest()
    if not any(key == "v1" and re.fullmatch("[a-f0-9]{64}", sig) and hmac.compare_digest(sig, digest)
               for key, sig in fields):
        raise InvalidEvent
    try:
        event = json.loads(body)
    except (UnicodeError, ValueError) as exc:
        raise InvalidEvent from exc
    if not isinstance(event, dict) or event.get("livemode") is not (mode() == "live"):
        raise InvalidEvent
    if not isinstance(event.get("id"), str) or not re.fullmatch(r"evt_[A-Za-z0-9]+", event["id"]):
        raise InvalidEvent
    return event


def webhook(event):
    kind = event.get("type")
    if not isinstance(kind, str) or kind not in EVENTS:
        return
    try:
        obj = event["data"]["object"]
        if kind in INVOICE_EVENTS:
            identifier = ((obj.get("parent") or {}).get("subscription_details") or {}).get("subscription")
            identifier = identifier or obj.get("subscription")
            if identifier is None:
                return  # A standalone invoice does not change subscription access.
        else:
            identifier = obj["id"]
        if not isinstance(identifier, str) or not re.fullmatch(r"sub_[A-Za-z0-9]+", identifier):
            raise InvalidEvent
    except (AttributeError, KeyError, TypeError) as exc:
        raise InvalidEvent from exc
    sync_subscription(identifier, event_id=event["id"], kind=kind)
    if kind == "invoice.paid":
        record_invoice(obj, identifier, event)


def record_invoice(invoice, subscription, event):
    """Keep the amount and currency Stripe actually charged (promotion, proration
    and local-currency invoices included). One row per invoice: duplicated or late
    deliveries of the same invoice never count twice."""
    identifier, amount, currency = invoice.get("id"), invoice.get("amount_paid"), invoice.get("currency")
    if (not isinstance(identifier, str) or not re.fullmatch(r"in_[A-Za-z0-9]+", identifier)
            or type(amount) is not int or amount < 0
            or not isinstance(currency, str) or not re.fullmatch(r"[a-z]{3}", currency)):
        logging.getLogger(__name__).warning("PLANET-IA Stripe invoice without usable amount")
        return
    paid_at = (invoice.get("status_transitions") or {}).get("paid_at")
    if type(paid_at) is not int:
        paid_at = event.get("created") if type(event.get("created")) is int else int(time())
    with transaction() as db:
        owner = db.execute(text("""SELECT account_id FROM billing_customers
            WHERE provider='stripe' AND external_id=:id"""), {"id": invoice.get("customer")}).scalar()
        if owner is None:
            return
        db.execute(text("""INSERT OR IGNORE INTO card_invoices(invoice_id,account_id,subscription,event_id,amount,currency,paid_at)
            VALUES (:id,:owner,:sub,:event,:amount,:currency,:paid)"""),
                   dict(id=identifier, owner=owner, sub=subscription, event=event["id"], amount=amount,
                        currency=currency.upper(), paid=paid_at))


def sync_subscription(identifier, *, event_id=None, kind=None, expected_customer=None):
    if event_id:
        with get_engine().connect() as db:
            if _seen(db, event_id):
                return
    checked = time_ns()
    # Fetch the current snapshot rather than trusting the delivery order.
    sub = send("/subscriptions/" + identifier)
    if sub.get("id") != identifier or sub.get("livemode") is not (mode() == "live"):
        raise BillingError
    if expected_customer and sub.get("customer") != expected_customer:
        raise InvalidEvent
    with transaction() as db:
        if event_id and _seen(db, event_id):
            return
        owner = db.execute(text("""SELECT account_id FROM billing_customers
                      WHERE provider='stripe' AND external_id=:id"""), {"id": sub.get("customer")}).scalar()
        if owner is None:
            # A customer created outside this installation (Dashboard, another
            # app). Never grant access; record it once for review and acknowledge
            # the delivery so Stripe does not retry and disable the endpoint.
            logging.getLogger(__name__).warning("PLANET-IA Stripe subscription without customer mapping")
            if event_id:
                from plantia.commercial import audit
                audit(db, 0, "stripe.unmapped", identifier, {"kind": kind})
                db.execute(text("""INSERT OR IGNORE INTO billing_events
                    VALUES ('stripe',:event,NULL,:kind,'unmapped',:now)"""),
                           dict(event=event_id, kind=kind, now=int(time())))
            return "unmapped"
        items = (sub.get("items") or {}).get("data", [])
        price = None
        if len(items) == 1 and isinstance(items[0], dict):
            item_price = items[0].get("price") or {}
            mapping = db.execute(text("SELECT * FROM commercial_prices WHERE stripe_price=:price"),
                                 {"price": item_price.get("id")}).mappings().first()
            if mapping and items[0].get("quantity") == 1 and _same_price(item_price, mapping):
                price = mapping
        existing = db.execute(text("""SELECT * FROM subscriptions WHERE provider='stripe' AND external_id=:id"""),
                              {"id": identifier}).mappings().first()
        if existing and existing["account_id"] != owner:
            raise InvalidEvent
        status = sub.get("status")
        if status not in (*BLOCK_CHECKOUT, "canceled", "incomplete_expired"):
            raise BillingError
        period = items[0].get("current_period_end", sub.get("current_period_end", 0)) if len(items) == 1 else 0
        if not isinstance(period, int):
            raise BillingError
        if price is None:
            # Unknown price never grants paid access, including after a portal change.
            status, period = "unmapped", 0
            price = existing or dict(plan="monthly", market="", currency="", amount=0)
        apply_subscription(db, SubscriptionSnapshot(
            provider="stripe", external_id=identifier, account_id=owner, plan=price["plan"], status=status,
            period_end=period, cancel_pending=bool(sub.get("cancel_at_period_end") or sub.get("cancel_at")),
            currency=price["currency"], amount=price["amount"], market=price["market"], checked_at=checked,
        ))
        if event_id:
            db.execute(text("INSERT OR IGNORE INTO billing_events VALUES ('stripe',:event,:owner,:kind,:status,:now)"),
                       dict(event=event_id, owner=owner, kind=kind, status=status, now=int(time())))
        if status in {"active", "trialing"} and price["plan"]:
            overlap = db.execute(text("""SELECT external_id FROM subscriptions
                WHERE account_id=:owner AND provider='stripe_pix' AND status='active' AND period_end>:now"""),
                                 {"owner": owner, "now": int(time())}).scalar()
            if overlap:
                moved = db.execute(text("""UPDATE pix_orders SET state='conflict'
                    WHERE id=:id AND state='paid'"""), {"id": overlap})
                if moved.rowcount:
                    from plantia.commercial import audit
                    audit(db, 0, "pix.conflict", overlap, {"account_id": owner})
        if not card_reconciliation_enabled() and kind not in INVOICE_EVENTS and status in BLOCK_CHECKOUT:
            db.execute(text("DELETE FROM checkout_pending WHERE account_id=:owner"), {"owner": owner})
    return status


def recover_unmapped(actor, identifier):
    if not ready():
        raise BillingError
    if not isinstance(identifier, str) or not re.fullmatch(r"sub_[A-Za-z0-9]+", identifier):
        raise BillingConflict("subscription_not_manageable")
    with get_engine().connect() as db:
        recorded = db.execute(text("""SELECT 1 FROM commercial_audit WHERE target=:id
            AND action='stripe.unmapped' LIMIT 1"""), {"id": identifier}).scalar()
    if not recorded:
        raise BillingConflict("subscription_not_manageable")
    status = sync_subscription(identifier)
    if status == "unmapped":
        raise BillingConflict("subscription_not_manageable")
    with transaction() as db:
        from plantia.commercial import audit
        if not db.execute(text("""SELECT 1 FROM commercial_audit WHERE target=:id
            AND action='stripe.recovered' LIMIT 1"""), {"id": identifier}).scalar():
            audit(db, actor, "stripe.recovered", identifier, {"status": status})
    return status


def _seen(db, event_id):
    return db.execute(text("SELECT 1 FROM billing_events WHERE provider='stripe' AND event_id=:event"),
                      {"event": event_id}).scalar()


PRODUCT_NAMES = {"plus_monthly": "PLANET-IA Plus Monthly", "plus_annual": "PLANET-IA Plus Annual",
                 "monthly": "PLANET-IA Premium Monthly", "annual": "PLANET-IA Premium Annual"}
_next_sync = 0


def catalog_sync_enabled():
    # Always on in the staging Sandbox; production needs the explicit switch.
    return os.getenv("PLANET_STRIPE_CATALOG_SYNC") == "1" or staging_card_only()


def _product_for(db, row):
    """Keep every price of a market and plan on one product, so the promotion coupon
    (restricted to that product) keeps applying after an admin price change."""
    previous = db.execute(text("""SELECT stripe_price FROM commercial_prices
        WHERE market=:market AND plan=:plan AND currency=:currency AND stripe_price IS NOT NULL
        ORDER BY id DESC LIMIT 1"""), dict(row)).scalar()
    if not previous:
        return None
    product = send("/prices/" + previous).get("product")
    return product if isinstance(product, str) and re.fullmatch(r"prod_[A-Za-z0-9]+", product) else None


def _create_price(db, namespace, row):
    params = {
        "currency": row["currency"].lower(), "unit_amount": row["amount"],
        "recurring[interval]": "year" if row["plan"] in {"annual", "plus_annual"} else "month",
        "recurring[interval_count]": 1, "nickname": f"{row['market']} {row['plan']} {row['currency']}",
        "metadata[planet_market]": row["market"], "metadata[planet_plan]": row["plan"],
    }
    product = _product_for(db, row)
    if product:
        params["product"] = product
    else:
        params["product_data[name]"] = PRODUCT_NAMES[row["plan"]] + (" (Brasil)" if row["market"] == "BR" else " (International)")
    price = send("/prices", params, f"planet-{mode()}-catalog-{namespace}-{row['id']}")
    if (not re.fullmatch(r"price_[A-Za-z0-9]+", price.get("id") or "") or price.get("active") is not True
            or not _same_price(price, row)):
        raise BillingError
    return price["id"]


def _ensure_intro_coupon(market):
    offer = INTRO.get(market) or {}
    if not offer.get("coupon") or _setting(offer["setting"]):
        return
    with get_engine().connect() as db:
        row = next((r for r in db.execute(text("""SELECT * FROM commercial_prices WHERE market=:market
            AND plan='monthly' AND enabled=1 AND stripe_price IS NOT NULL"""), {"market": market}).mappings()
                    if premium_intro(r)), None)
        namespace = db.execute(text("SELECT namespace FROM commercial_installation WHERE id=1")).scalar_one()
    if not row:
        return
    product = send("/prices/" + row["stripe_price"]).get("product")
    try:
        _check_intro_coupon(offer["coupon"], product, market)
    except StripeAPIError as error:
        if error.status != 404:
            raise
        send("/coupons", {
            "id": offer["coupon"], "name": "PLANET-IA Premium launch offer", "duration": "repeating",
            "duration_in_months": PREMIUM_INTRO_CYCLES, "amount_off": offer["discount"],
            "currency": offer["currency"].lower(), "applies_to[products][0]": product,
        }, f"planet-{mode()}-coupon-{namespace}-{offer['coupon']}")
        _check_intro_coupon(offer["coupon"], product, market)
    with transaction() as db:
        db.execute(text("""INSERT INTO stripe_catalog VALUES (:key,:value)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value"""),
                   {"key": "coupon:" + market, "value": offer["coupon"]})


def sync_catalog(only=None, market=None):
    """Create, verify and map the Stripe price of each enabled catalog row that has none
    (a new market or a price edited in the admin panel), then the market's promotion
    coupon. Idempotent: mapped rows and existing subscriptions are never touched."""
    if not ready():
        return []
    from plantia.commercial import audit
    with get_engine().connect() as db:
        namespace = db.execute(text("SELECT namespace FROM commercial_installation WHERE id=1")).scalar_one()
        rows = db.execute(text("""SELECT * FROM commercial_prices WHERE enabled=1 AND stripe_price IS NULL
            AND (:only IS NULL OR id=:only) AND (:market IS NULL OR market=:market) ORDER BY id"""),
            {"only": only, "market": market}).mappings().all()
        mapped = []
        for row in rows:
            if row["plan"] not in PRODUCT_NAMES:
                continue
            price_id = _create_price(db, namespace, row)
            mapped.append((row, price_id))
    for row, price_id in mapped:
        with transaction() as db:
            db.execute(text("UPDATE commercial_prices SET stripe_price=:price WHERE id=:id AND stripe_price IS NULL"),
                       {"price": price_id, "id": row["id"]})
            audit(db, 0, "price.stripe_sync", f"{row['market']}:{row['plan']}",
                  {"currency": row["currency"], "amount": row["amount"], "stripe_price": price_id})
        logging.getLogger(__name__).info("PLANET-IA Stripe catalog price mapped market=%s plan=%s currency=%s amount=%s",
                                         row["market"], row["plan"], row["currency"], row["amount"])
    for market in INTRO:
        _ensure_intro_coupon(market)
    return [price_id for _, price_id in mapped]


def sync_catalog_tick():
    global _next_sync
    if not catalog_sync_enabled() or not ready() or time() < _next_sync:
        return
    _next_sync = time() + 300
    # Automatic only for the international market; other rows are synced on an admin edit.
    sync_catalog(market="INTL")
    _next_sync = time() + 3600
