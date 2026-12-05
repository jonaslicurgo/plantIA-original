"""Live-path contract tests. Every Stripe response is simulated."""

import json
import os
from time import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from test_stripe_modes import LIVE, signature
from plantia import commercial
from plantia.services import pix, stripe_billing as stripe


class LiveCardRecovery(unittest.TestCase):
    def setUp(self):
        email = f"{self._testMethodName.lower()}@example.com"
        fixture.accounts.register(email, fixture.PASSWORD)
        token = fixture.accounts.login(email, fixture.PASSWORD)
        self.owner = fixture.accounts.account_for(token)
        self.headers = {"Authorization": f"Bearer {token}"}
        self.api = TestClient(fixture.app, base_url="https://testserver")
        suffix = str(self.owner)
        self.customer = "cus_liveFixture" + suffix
        self.session = {"id": "cs_live_fixture" + suffix, "customer": self.customer, "status": "complete",
                        "mode": "subscription", "subscription": "sub_liveFixture" + suffix}
        self.url = "https://checkout.stripe.com/c/pay/" + self.session["id"]
        self.price = {"id": "price_liveFixture" + suffix, "active": True, "livemode": True, "currency": "brl",
                      "unit_amount": 1990, "recurring": {"interval": "month", "interval_count": 1}}
        self.remote = {"id": self.session["subscription"], "customer": self.customer, "livemode": True,
                       "status": "active", "items": {"data": [{"price": self.price, "quantity": 1,
                                                              "current_period_end": int(time()) + 3600}]}}
        self.creates = []
        self.listed = []
        self.fail = False
        self.unknown_create = False
        with commercial.transaction() as db:
            self.previous = db.execute(text("SELECT id FROM commercial_prices WHERE market='BR' AND plan='plus_monthly' AND enabled=1")).scalar_one()
            commercial.put_price(db, self.owner, "BR", "plus_monthly", "BRL", 1990, self.price["id"])
            self.mapping = db.execute(text("SELECT id FROM commercial_prices WHERE stripe_price=:id"),
                                      {"id": self.price["id"]}).scalar_one()
            db.execute(text("INSERT INTO billing_customers VALUES (:owner,'stripe',:customer)"),
                       {"owner": self.owner, "customer": self.customer})
        self.addCleanup(self.restore)
        env = patch.dict(os.environ, LIVE)
        env.start()
        self.addCleanup(env.stop)
        provider = patch.object(stripe, "send", side_effect=self.provider)
        provider.start()
        self.addCleanup(provider.stop)

    def restore(self):
        with commercial.transaction() as db:
            db.execute(text("DELETE FROM checkout_pending WHERE account_id=:owner"), {"owner": self.owner})
            db.execute(text("DELETE FROM commercial_prices WHERE id=:id"), {"id": self.mapping})
            db.execute(text("UPDATE commercial_prices SET enabled=1 WHERE id=:id"), {"id": self.previous})

    def provider(self, path, data=None, idempotency=None, **options):
        if path == "/prices/" + self.price["id"]:
            return self.price
        if path == "/checkout/sessions/" + self.session["id"]:
            return self.session.copy()
        if path.startswith("/checkout/sessions?"):
            return {"data": [self.session], "has_more": False}
        if path == "/subscriptions/" + self.remote["id"]:
            if self.fail:
                raise stripe.StripeAPIError(503)
            return self.remote.copy()
        if path.startswith("/subscriptions?"):
            return {"data": self.listed, "has_more": False}
        if path == "/checkout/sessions":
            self.creates.append((data, idempotency))
            if self.unknown_create:
                raise stripe.StripeAPIError(503)
            return {"id": "cs_live_replacement" + str(self.owner),
                    "url": "https://checkout.stripe.com/c/pay/live-replacement"}
        raise AssertionError(path)

    def reserve(self, known=True):
        with commercial.transaction() as db:
            stripe._reserve_checkout(db, self.owner, self.mapping, int(time()) - 3700)
            if known:
                db.execute(text("UPDATE checkout_pending SET url=:url, session_id=:id WHERE account_id=:owner"),
                           {"url": self.url, "id": self.session["id"], "owner": self.owner})

    def checkout(self):
        return self.api.post("/assinatura/checkout", data={"price": self.mapping},
                             headers=self.headers, follow_redirects=False)

    def plan(self):
        return self.api.get("/api/assinatura", headers=self.headers).json()["usage"]

    def webhook(self, kind, event_id):
        obj = {"id": self.remote["id"]} if kind.startswith("customer.") else {
            "parent": {"subscription_details": {"subscription": self.remote["id"]}},
        }
        payload = json.dumps({"id": event_id, "type": kind, "livemode": True, "data": {"object": obj}}).encode()
        return self.api.post("/api/stripe/webhook/live", content=payload,
                             headers={"Stripe-Signature": signature(payload, LIVE["PLANET_STRIPE_LIVE_WEBHOOK_SECRET"])})

    def test_expired_reservation_with_delayed_webhook_reconciles_once(self):
        self.reserve()
        self.assertFalse(pix.enabled())
        self.assertEqual(self.plan()["plan"], "free")
        self.assertEqual(self.checkout().status_code, 409)
        self.assertEqual(self.plan()["remaining"], 50)
        self.assertEqual(self.checkout().status_code, 409)
        event = "evt_liveReplay" + str(self.owner)
        self.assertEqual(self.webhook("invoice.paid", event).status_code, 200)
        self.assertEqual(self.webhook("invoice.paid", event).status_code, 200)
        self.assertEqual(self.webhook("invoice.payment_failed", event + "Late").status_code, 200)
        self.assertEqual(self.plan()["plan"], "plus_monthly")
        with commercial.transaction() as db:
            self.assertEqual(db.execute(text("SELECT count(*) FROM billing_events WHERE event_id=:id"),
                                        {"id": event}).scalar_one(), 1)
        self.assertEqual(self.creates, [])

    def test_unknown_checkout_response_and_provider_failure_recover(self):
        self.reserve(known=False)
        self.fail = True
        self.assertEqual(self.checkout().status_code, 503)
        self.assertEqual(self.plan()["plan"], "free")
        self.fail = False
        stripe.refresh_card()
        self.assertEqual(self.plan()["plan"], "plus_monthly")
        self.assertEqual(self.checkout().status_code, 409)
        self.assertEqual(self.creates, [])

    def test_confirmed_expiration_allows_replacement_and_retries_same_key(self):
        self.reserve()
        self.session["status"] = "expired"
        self.unknown_create = True
        self.assertEqual(self.checkout().status_code, 503)
        self.unknown_create = False
        self.assertEqual(self.checkout().status_code, 303)
        self.assertEqual(len(self.creates), 2)
        self.assertEqual(self.creates[0], self.creates[1])

    def test_old_live_customer_without_reservation_is_checked(self):
        self.listed = [self.remote]
        self.assertEqual(self.checkout().status_code, 409)
        self.assertEqual(self.plan()["plan"], "plus_monthly")
        self.assertEqual(self.creates, [])
