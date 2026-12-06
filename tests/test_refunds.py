"""Refund workflow, with no real Stripe calls or financial operations."""

from concurrent.futures import ThreadPoolExecutor
from time import time
import json
import unittest
from unittest.mock import patch

from sqlalchemy import text

import test_regression as fixture
from plantia import accounts, commercial, refunds, support
from plantia.services import stripe_billing as stripe
from test_stripe_modes import LIVE, TEST, signature


class Refunds(unittest.TestCase):
    def test_sandbox_rules_concurrency_and_communication_retry(self):
        accounts.register("refund-finance@example.com", fixture.PASSWORD)
        owner = accounts.account_for(accounts.login("refund-finance@example.com", fixture.PASSWORD))
        with commercial.transaction() as db:
            db.execute(text("UPDATE accounts SET email_verified=1 WHERE id=:owner"), {"owner": owner})
            db.execute(text("INSERT INTO billing_customers VALUES (:owner,'stripe','cus_refundFinance')"), {"owner": owner})
            commercial.apply_subscription(db, commercial.SubscriptionSnapshot(provider="stripe",
                external_id="sub_refundFinance", account_id=owner, plan="plus_monthly", status="active",
                period_end=int(time()) + 86400, cancel_pending=False, currency="BRL", amount=1990, market="BR", checked_at=1))
        def create(_):
            return support.create(owner, "QA", "refund", "", "pt-BR", "teste", None,
                                  invoice="in_refundFixture", refund_reason="withdrawal")
        with ThreadPoolExecutor(max_workers=6) as pool:
            tickets = set(pool.map(create, range(6)))
        self.assertEqual(len(tickets), 1)
        ticket = tickets.pop()
        client = fixture.TestClient(fixture.app, base_url="https://testserver")
        accounts.register("refund-other@example.com", fixture.PASSWORD)
        other = accounts.login("refund-other@example.com", fixture.PASSWORD)
        self.assertEqual(client.get(f"/api/suporte/{ticket}", headers={"Authorization": f"Bearer {other}"}).status_code, 404)
        now = int(time())
        sub = {"id": "sub_refundFinance", "customer": "cus_refundFinance", "livemode": False,
               "status": "active", "latest_invoice": "in_refundFixture", "start_date": now - 30}
        recorded = []
        canceled = []
        def send(path, data=None, idempotency=None, **kwargs):
            if path == "/invoices/in_refundFixture":
                return {"id": "in_refundFixture", "livemode": False, "customer": sub["customer"],
                        "status": "paid", "total": 1990, "currency": "brl", "collection_method": "charge_automatically",
                        "customer_address": {"country": "BR"}, "billing_reason": "subscription_create",
                        "parent": {"subscription_details": {"subscription": sub["id"]}}}
            if path.startswith("/invoice_payments?"):
                return {"data": [{"invoice": "in_refundFixture", "status": "paid", "amount_paid": 1990,
                                  "currency": "brl", "payment": {"payment_intent": "pi_refundFixture"}}]}
            if path.startswith("/payment_intents/"):
                return {"id": "pi_refundFixture", "livemode": False, "customer": sub["customer"], "status": "succeeded",
                        "amount_received": 1990, "currency": "brl", "latest_charge": {
                            "livemode": False, "id": "ch_refundFixture", "customer": sub["customer"],
                            "payment_intent": "pi_refundFixture", "amount_captured": 1990, "amount_refunded": 0,
                            "currency": "brl", "paid": True, "disputed": False, "created": now}}
            if path == "/subscriptions/" + sub["id"]:
                return sub.copy()
            if path == "/refunds":
                recorded.append((data, idempotency))
                if len(recorded) == 1:
                    raise stripe.BillingError("simulated connection loss after provider accepted")
                return {"id": "re_refundFixture", "livemode": False, "status": "pending",
                        "charge": "ch_refundFixture", "amount": 1990, "currency": "brl"}
            if path == "/refunds/re_refundFixture":
                return {"id": "re_refundFixture", "livemode": False, "status": "succeeded",
                        "charge": "ch_refundFixture", "amount": 1990, "currency": "brl"}
            if path.startswith("/subscriptions/") and kwargs["method"] == "DELETE":
                canceled.append(path)
                sub["status"] = "canceled"
                return sub.copy()
            self.fail(path)
        config = {**TEST, "PLANET_REFUNDS_SANDBOX_ENABLED": "1",
                  "PLANET_REFUND_POLICIES": '{"BR":{"currency":"brl","days":7,"approval":"fixture"}}'}
        with patch.dict("os.environ", {**config, **LIVE}), patch.object(stripe, "send", side_effect=send) as client_send:
            refunds.process_one()
            client_send.assert_not_called()
        with patch.dict("os.environ", config), patch.object(stripe, "send", side_effect=send):
            # Automatic checks pass, but nothing is refunded without an administrator.
            refunds.process_one()
            refunds.process_one()
            self.assertEqual(recorded, [])
            with commercial.transaction() as db:
                self.assertEqual(db.execute(text("SELECT status,amount FROM refund_cases WHERE ticket=:t"),
                                            {"t": ticket}).one(), ("awaiting_approval", 1990))
            self.assertTrue(refunds.approve(1, ticket))
            self.assertFalse(refunds.approve(1, ticket))
            self.assertFalse(refunds.reject(1, ticket))
            refunds.process_one()
            self.assertEqual(len(recorded), 1)
            self.assertEqual(canceled, [])
            with commercial.transaction() as db:
                db.execute(text("UPDATE refund_cases SET due=0 WHERE ticket=:ticket"), {"ticket": ticket})
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(lambda _: refunds.process_one(), range(4)))
            self.assertEqual(recorded, [(recorded[0][0], "planet-test-refund-" + ticket)] * 2)
            self.assertEqual(canceled, [])
            body = json.dumps({"id": "evt_refundFixture", "type": "refund.updated", "livemode": False,
                               "data": {"object": {"id": "re_refundFixture", "status": "succeeded"}}}).encode()
            endpoint = "/api/stripe/webhook"
            self.assertEqual(client.post(endpoint, content=body).status_code, 400)
            refunds.process_one()
            self.assertEqual(canceled, [])
            signed = {"Stripe-Signature": signature(body, config["PLANET_STRIPE_TEST_WEBHOOK_SECRET"])}
            for _ in range(2):
                self.assertEqual(client.post(endpoint, content=body, headers=signed).status_code, 200)
                refunds.process_one()
            self.assertEqual(len(canceled), 1)
            self.assertEqual(len(recorded), 2)
        with commercial.transaction() as db:
            row = db.execute(text("SELECT status,amount,refund FROM refund_cases WHERE ticket=:ticket"), {"ticket": ticket}).one()
            self.assertEqual(tuple(row), ("succeeded", 1990, "re_refundFixture"))
            self.assertEqual(db.execute(text("SELECT count(*) FROM support_mail WHERE ticket=:ticket AND kind='refund_succeeded'"),
                                        {"ticket": ticket}).scalar_one(), 1)

    def test_no_unapproved_legal_rule(self):
        with patch.dict("os.environ", {"PLANET_REFUND_POLICIES": '{"BR":{"currency":"brl","days":7}}'}):
            with self.assertRaises(refunds.Review):
                refunds._policy("BR", "brl")

    def test_same_invoice_duplicate_requires_two_distinct_captured_payments(self):
        invoice = {"id": "in_duplicateFixture", "livemode": False, "customer": "cus_dupFixture",
                   "status": "paid", "total": 1990, "currency": "brl", "collection_method": "charge_automatically"}
        rows = [{"invoice": invoice["id"], "status": "paid", "amount_paid": 1990, "currency": "brl",
                 "payment": {"payment_intent": f"pi_fixture{i}"}} for i in (1, 2)]
        args = {"owner": 1, "reason": "duplicate", "invoice": invoice["id"]}
        def charge(intent, *_):
            return {"created": int(intent[-1]), "id": "ch_" + intent[-1], "amount_refunded": 0}
        with patch.object(accounts, "verified", return_value=True), \
             patch.object(stripe, "account_customer", return_value=invoice["customer"]), \
             patch.object(refunds, "_charge", side_effect=charge), \
             patch.object(stripe, "send", side_effect=[invoice, {"data": rows}, invoice, {"data": rows[:1]}]):
            self.assertEqual(refunds._evaluate(args), ("pi_fixture2", "ch_2", 1990, "brl", None, "same_invoice_duplicate"))
            with self.assertRaises(refunds.Review):
                refunds._evaluate(args)
