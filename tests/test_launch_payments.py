"""Launch regressions for card, Pix, refunds, disputes, SQLite and translations.

Every Stripe response here is simulated: no request leaves the process and no
real or Sandbox charge is created.
"""

from concurrent.futures import ThreadPoolExecutor
import glob
import json
import os
import re
from threading import Event
from time import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from test_stripe_modes import LIVE, TEST, signature
from plantia import commercial, refunds, support
from plantia.database import get_engine
from plantia.services import pix, pix_changes, stripe_billing as stripe
from scripts.run_production import validate

LOCALES = os.path.join(os.path.dirname(fixture.__file__), "..", "plantia", "locales")


def account(prefix):
    email = f"{prefix}-{time_ns()}@example.com"
    fixture.accounts.register(email, fixture.PASSWORD)
    token = fixture.accounts.login(email, fixture.PASSWORD)
    return fixture.accounts.account_for(token), {"Authorization": f"Bearer {token}"}


def time_ns():
    from time import time_ns as clock
    return clock()


class LiveCard(unittest.TestCase):
    """Live card Checkout: card only, no Link, unknown customers never loop."""

    def setUp(self):
        self.owner, self.headers = account("live-card")
        self.api = TestClient(fixture.app, base_url="https://testserver")
        suffix = str(self.owner)
        self.price = {"id": "price_launch" + suffix, "active": True, "livemode": True, "currency": "brl",
                      "unit_amount": 1990, "recurring": {"interval": "month", "interval_count": 1}}
        self.created = []
        with commercial.transaction() as db:
            db.execute(text("DELETE FROM rate_windows"))
            self.previous = db.execute(text("""SELECT id FROM commercial_prices
                WHERE market='BR' AND plan='plus_monthly' AND enabled=1""")).scalar_one()
            commercial.put_price(db, self.owner, "BR", "plus_monthly", "BRL", 1990, self.price["id"])
            self.mapping = db.execute(text("SELECT id FROM commercial_prices WHERE stripe_price=:id"),
                                      {"id": self.price["id"]}).scalar_one()
            db.execute(text("INSERT INTO billing_customers VALUES (:owner,'stripe',:id)"),
                       {"owner": self.owner, "id": "cus_launch" + suffix})
        self.addCleanup(self.restore)
        env = patch.dict(os.environ, LIVE)
        env.start()
        self.addCleanup(env.stop)

    def restore(self):
        with commercial.transaction() as db:
            db.execute(text("DELETE FROM checkout_pending WHERE account_id=:owner"), {"owner": self.owner})
            db.execute(text("DELETE FROM commercial_prices WHERE id=:id"), {"id": self.mapping})
            db.execute(text("UPDATE commercial_prices SET enabled=1 WHERE id=:id"), {"id": self.previous})

    def provider(self, path, data=None, idempotency=None, **options):
        if path == "/prices/" + self.price["id"]:
            return self.price
        if path.startswith("/subscriptions?"):
            return {"data": [], "has_more": False}
        if path == "/checkout/sessions":
            self.created.append((data, idempotency, options))
            return {"id": "cs_live_launch" + str(self.owner),
                    "url": "https://checkout.stripe.com/c/pay/cs_live_launch"}
        raise AssertionError(path)

    def test_live_checkout_is_card_only_without_link(self):
        with patch.object(stripe, "send", side_effect=self.provider):
            response = self.api.post("/assinatura/checkout", data={"price": self.mapping},
                                     headers=self.headers, follow_redirects=False)
        self.assertEqual(response.status_code, 303, response.text)
        data, key, options = self.created[0]
        self.assertTrue(key.startswith("planet-live-checkout-"))
        self.assertEqual(data["payment_method_types[0]"], "card")
        self.assertNotIn("payment_method_types[1]", data)
        self.assertEqual(data["wallet_options[link][display]"], "never")
        self.assertEqual(options["api_version"], "2025-04-30.basil")
        self.assertEqual(data["metadata[planet_card_attempt]"], key)

    def test_open_session_with_other_methods_is_replaced_not_reused(self):
        session_id = "cs_live_old" + str(self.owner)
        url = "https://checkout.stripe.com/c/pay/" + session_id
        state = {"status": "open"}
        with commercial.transaction() as db:
            stripe._reserve_checkout(db, self.owner, self.mapping, int(time()))
            db.execute(text("UPDATE checkout_pending SET url=:url, session_id=:id WHERE account_id=:owner"),
                       {"url": url, "id": session_id, "owner": self.owner})

        def provider(path, data=None, idempotency=None, **options):
            if path == "/checkout/sessions/" + session_id:
                return {"id": session_id, "customer": "cus_launch" + str(self.owner), "status": state["status"],
                        "payment_method_types": ["card", "link"], "metadata": {}}
            if path == "/checkout/sessions/" + session_id + "/expire":
                state["status"] = "expired"
                return {"id": session_id, "customer": "cus_launch" + str(self.owner), "status": "expired"}
            return self.provider(path, data, idempotency, **options)

        with patch.object(stripe, "send", side_effect=provider):
            response = self.api.post("/assinatura/checkout", data={"price": self.mapping},
                                     headers=self.headers, follow_redirects=False)
        self.assertEqual(response.status_code, 303, response.text)
        self.assertEqual(state["status"], "expired")
        self.assertEqual(len(self.created), 1)

    def test_unmapped_customer_is_acknowledged_once_without_access(self):
        remote = {"id": "sub_foreign" + str(self.owner), "customer": "cus_foreign" + str(self.owner),
                  "livemode": True, "status": "active",
                  "items": {"data": [{"price": self.price, "quantity": 1, "current_period_end": int(time()) + 3600}]}}
        calls = []

        def provider(path, data=None, idempotency=None, **options):
            calls.append(path)
            self.assertEqual(path, "/subscriptions/" + remote["id"])
            return remote

        body = json.dumps({"id": "evt_foreign" + str(self.owner), "type": "customer.subscription.created",
                           "livemode": True, "data": {"object": {"id": remote["id"]}}}).encode()
        with patch.object(stripe, "send", side_effect=provider):
            for _ in range(3):
                response = self.api.post("/api/stripe/webhook/live", content=body, headers={
                    "Stripe-Signature": signature(body, LIVE["PLANET_STRIPE_LIVE_WEBHOOK_SECRET"])})
                self.assertEqual(response.status_code, 200)
        self.assertEqual(len(calls), 1)
        with get_engine().connect() as db:
            self.assertIsNone(db.execute(text("SELECT 1 FROM subscriptions WHERE external_id=:id"),
                                         {"id": remote["id"]}).scalar())
            self.assertEqual(db.execute(text("""SELECT count(*) FROM commercial_audit
                WHERE action='stripe.unmapped' AND target=:id"""), {"id": remote["id"]}).scalar_one(), 1)

    def test_unmapped_subscription_can_be_recovered_only_with_trusted_mapping(self):
        subscription = "sub_recover" + str(self.owner)
        customer = "cus_recover" + str(self.owner)
        resource = {"id": subscription, "customer": customer, "livemode": True, "status": "active",
                    "items": {"data": [{"price": self.price, "quantity": 1, "current_period_end": int(time()) + 3600}]}}
        admin_owner, admin = account("recovery-admin")
        admin = fixture.staff_headers(admin)
        path = f"/admin/comercial/stripe/{subscription}/reconciliar"
        with commercial.transaction() as db:
            db.execute(text("UPDATE accounts SET commercial_role='admin' WHERE id=:id"), {"id": admin_owner})
            commercial.audit(db, 0, "stripe.unmapped", subscription, {})
        with patch.object(stripe, "send", return_value=resource) as provider:
            self.assertIn(self.api.post(path, headers=fixture.staff_headers(self.headers)).status_code, {401, 403})
            provider.assert_not_called()
            self.assertEqual(self.api.post(path, headers=admin).status_code, 409)
            with commercial.transaction() as db:
                db.execute(text("UPDATE billing_customers SET external_id=:customer WHERE account_id=:id"),
                           {"customer": customer, "id": self.owner})
            for _ in range(2):
                self.assertEqual(self.api.post(path, headers=admin, follow_redirects=False).status_code, 303)
        with get_engine().connect() as db:
            self.assertEqual(commercial.current_subscription(db, self.owner)["external_id"], subscription)
            self.assertEqual(db.execute(text("""SELECT count(*) FROM commercial_audit
                WHERE action='stripe.recovered' AND target=:id"""), {"id": subscription}).scalar_one(), 1)

    def test_concurrent_duplicate_webhooks_are_recorded_once(self):
        remote = {"id": "sub_dup" + str(self.owner), "customer": "cus_launch" + str(self.owner),
                  "livemode": True, "status": "active",
                  "items": {"data": [{"price": self.price, "quantity": 1, "current_period_end": int(time()) + 3600}]}}
        body = json.dumps({"id": "evt_dup" + str(self.owner), "type": "customer.subscription.updated",
                           "livemode": True, "data": {"object": {"id": remote["id"]}}}).encode()

        def deliver(_):
            return self.api.post("/api/stripe/webhook/live", content=body, headers={
                "Stripe-Signature": signature(body, LIVE["PLANET_STRIPE_LIVE_WEBHOOK_SECRET"])}).status_code

        with patch.object(stripe, "send", return_value=remote):
            with ThreadPoolExecutor(max_workers=6) as pool:
                self.assertEqual(set(pool.map(deliver, range(6))), {200})
        with get_engine().connect() as db:
            self.assertEqual(db.execute(text("SELECT count(*) FROM billing_events WHERE event_id=:id"),
                                        {"id": "evt_dup" + str(self.owner)}).scalar_one(), 1)
        self.assertEqual(self.api.get("/api/assinatura", headers=self.headers).json()["usage"]["remaining"], 50)

    def test_session_lookup_follows_pagination_and_refuses_partial_history(self):
        pages = []

        def provider(path, data=None, idempotency=None, **options):
            pages.append(path)
            if "starting_after" not in path:
                return {"data": [{"id": "cs_live_a"}], "has_more": True}
            return {"data": [{"id": "cs_live_b", "url": "target"}], "has_more": False}

        with patch.object(stripe, "send", side_effect=provider):
            self.assertEqual(stripe._find_session("cus_x", lambda item: item.get("url") == "target"), "cs_live_b")
        self.assertIn("starting_after=cs_live_a", pages[1])
        with patch.object(stripe, "send", return_value={"data": [{"id": "cs_live_a"}], "has_more": True}):
            with self.assertRaises(stripe.BillingConflict):
                list(stripe._list_sessions("cus_x"))


class PixFlows(unittest.TestCase):
    """Pix one-off passes in the Sandbox contract and behind the live switch."""

    def setUp(self):
        self.owner, self.headers = account("pix-launch")
        self.api = TestClient(fixture.app, base_url="https://testserver")
        self.env = patch.dict(os.environ, {**TEST, "PLANET_STRIPE_TEST_WEBHOOK_SECRET": "whsec_pixlaunch"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.customer = "cus_pixLaunch" + str(self.owner)
        self.sessions = {}
        self.created = []
        self.refunds = []
        self.expired = []
        with get_engine().connect() as db:
            self.prices = dict(db.execute(text("""SELECT plan,id FROM commercial_prices
                WHERE market='BR' AND enabled=1""")).all())
        patcher = patch.object(stripe, "customer", return_value=self.customer)
        patcher.start()
        self.addCleanup(patcher.stop)
        provider = patch.object(stripe, "send", side_effect=self.provider)
        provider.start()
        self.addCleanup(provider.stop)

    def provider(self, path, data=None, idempotency=None, **options):
        if path.startswith("/subscriptions?"):
            return {"data": [], "has_more": False}
        if path == "/checkout/sessions":
            self.created.append((data, idempotency))
            session_id = f"cs_{stripe.mode()}_PixLaunch{self.owner}x{len(self.created)}"
            self.sessions[session_id] = {
                "id": session_id, "mode": "payment", "status": "open", "payment_status": "unpaid",
                "livemode": stripe.mode() == "live", "customer": self.customer, "currency": "brl",
                "amount_total": data["line_items[0][price_data][unit_amount]"],
                "metadata": {"planet_pix": data["metadata[planet_pix]"]},
                "url": "https://checkout.stripe.com/c/pay/" + session_id,
            }
            return self.sessions[session_id]
        if path.endswith("/expire"):
            session_id = path.split("/")[3]
            self.expired.append(session_id)
            self.sessions[session_id]["status"] = "expired"
            return self.sessions[session_id]
        if path.startswith("/checkout/sessions?"):
            return {"data": list(self.sessions.values()), "has_more": False}
        if path.startswith("/checkout/sessions/"):
            return self.sessions[path.split("/")[3].split("?")[0]]
        if path == "/refunds":
            self.refunds.append((data, idempotency))
            for session in self.sessions.values():
                intent = session.get("payment_intent") or {}
                if intent.get("id") == data["payment_intent"]:
                    intent["latest_charge"]["amount_refunded"] = data["amount"]
            return {"id": "re_pixLaunch" + str(self.owner), "amount": data["amount"], "status": "succeeded"}
        raise AssertionError(path)

    def start(self, plan="plus_monthly"):
        return self.api.post("/assinatura/pix", headers=self.headers, data={"price": self.prices[plan]},
                             follow_redirects=False)

    def last(self):
        return list(self.sessions.values())[-1]

    def pay(self, session, *, disputed=False):
        intent_id = "pi_" + session["id"].split("_", 2)[2]
        session.update(status="complete", payment_status="paid", payment_intent={
            "id": intent_id, "status": "succeeded", "amount_received": session["amount_total"], "currency": "brl",
            "metadata": session["metadata"], "latest_charge": {
                "payment_intent": intent_id, "paid": True, "amount_refunded": 0, "disputed": disputed,
                "payment_method_details": {"type": "pix"}}})
        pix.reconcile(pix.get_session(session["id"]))

    def order(self, session):
        with get_engine().connect() as db:
            return db.execute(text("SELECT * FROM pix_orders WHERE id=:id"),
                              {"id": session["metadata"]["planet_pix"]}).mappings().one()

    def usage(self):
        return self.api.get("/api/assinatura", headers=self.headers).json()["usage"]

    def test_live_requires_its_own_switch_and_uses_live_objects(self):
        with patch.dict(os.environ, LIVE):
            self.assertFalse(pix.enabled())
            self.assertEqual(self.start().status_code, 503)
            with patch.dict(os.environ, {"PLANET_PIX_LIVE_ENABLED": "1", "PLANET_STRIPE_LIVE_ENABLED": "0"}):
                self.assertFalse(pix.enabled())
            with patch.dict(os.environ, {"PLANET_PIX_LIVE_ENABLED": "1"}):
                self.assertTrue(pix.enabled())
                self.assertEqual(self.start().status_code, 303)
                data, key = self.created[-1]
                self.assertTrue(key.startswith("planet-live-pix-"))
                self.assertEqual(data["payment_method_types[0]"], "pix")
                session = self.last()
                self.assertTrue(session["livemode"])
                self.pay(session)
                self.assertEqual(self.order(session)["state"], "paid")
                self.assertEqual(self.usage()["plan"], "plus_monthly")
        # A live object is never accepted in the Sandbox, and vice versa.
        with self.assertRaises(stripe.InvalidEvent):
            pix.reconcile(session)

    def test_paused_live_sales_recover_late_payment_without_allowing_refunds(self):
        env = {**LIVE, "PLANET_PIX_LIVE_ENABLED": "1", "PLANET_REFUNDS_LIVE_ENABLED": "0"}
        with patch.dict(os.environ, env):
            self.assertEqual(self.start().status_code, 303)
            session = self.last()
            order_id = session["metadata"]["planet_pix"]
            with commercial.transaction() as db:
                db.execute(text("UPDATE pix_orders SET state='expired',session_id=NULL,next_check=0,created=:old WHERE id=:id"),
                           {"id": order_id, "old": int(time()) - 7200})
            with patch.object(pix, "reconcile"):
                self.pay(session)
            admin_owner, admin = account("pix-live-admin")
            with commercial.transaction() as db:
                db.execute(text("UPDATE accounts SET commercial_role='admin' WHERE id=:id"), {"id": admin_owner})
            path = f"/admin/comercial/pix/{order_id}/reembolso"
            with patch.dict(os.environ, {"PLANET_PIX_LIVE_ENABLED": "0"}), patch.object(pix, "notify_one"):
                self.assertEqual(self.start().status_code, 503)
                pix.tick()
                self.assertEqual(self.order(session)["state"], "paid")
                self.assertEqual(self.usage()["plan"], "plus_monthly")
                self.assertEqual(self.api.post(path, headers=fixture.staff_headers(admin),
                                               data={"confirm": "true"}).status_code, 503)
                self.assertEqual(self.refunds, [])

    def test_all_four_plans_keep_their_prices(self):
        for plan, amount in pix.PRICES.items():
            self.assertTrue(pix.offer({"market": "BR", "currency": "BRL", "amount": amount, "plan": plan}))
            self.assertFalse(pix.offer({"market": "BR", "currency": "BRL", "amount": amount - 1, "plan": plan}))
        # Card prices and the Premium Monthly promotion are unchanged.
        self.assertEqual((stripe.PREMIUM_INTRO_BASE_AMOUNT, stripe.PREMIUM_INTRO_DISCOUNT, stripe.PREMIUM_INTRO_CYCLES),
                         (3990, 1000, 3))
        self.assertEqual(pix.PRICES, {"plus_monthly": 1990, "plus_annual": 14990, "monthly": 3990, "annual": 19990})

    def test_payment_after_local_expiry_is_recovered(self):
        self.assertEqual(self.start().status_code, 303)
        session = self.last()
        with commercial.transaction() as db:
            db.execute(text("UPDATE pix_orders SET state='expired' WHERE id=:id"), {"id": session["metadata"]["planet_pix"]})
        self.pay(session)
        self.assertEqual(self.order(session)["state"], "paid")
        self.assertEqual(self.usage()["remaining"], 50)

    def test_late_payment_with_other_access_goes_to_review(self):
        self.assertEqual(self.start().status_code, 303)
        session = self.last()
        with commercial.transaction() as db:
            db.execute(text("UPDATE pix_orders SET state='expired' WHERE id=:id"), {"id": session["metadata"]["planet_pix"]})
        fixture.grant_fixture_subscription(self.owner, "annual", external_id=f"other-{self.owner}")
        self.pay(session)
        self.assertEqual(self.order(session)["state"], "conflict")
        self.assertEqual(self.usage()["plan"], "annual")

    def test_choosing_another_plan_replaces_the_unpaid_pix(self):
        self.assertEqual(self.start("plus_monthly").status_code, 303)
        first = self.last()
        self.assertEqual(self.start("plus_annual").status_code, 303)
        self.assertEqual(self.expired, [first["id"]])
        self.assertEqual(self.order(first)["state"], "expired")
        self.assertEqual(self.created[-1][0]["line_items[0][price_data][unit_amount]"], 14990)

    def test_issued_pix_code_is_not_replaced(self):
        self.assertEqual(self.start("plus_monthly").status_code, 303)
        first = self.last()
        first["payment_intent"] = {"id": "pi_issued", "status": "requires_action"}
        self.assertEqual(self.start("plus_annual").status_code, 409)
        self.assertEqual(self.expired, [])

    def test_early_renewal_starts_after_current_access(self):
        self.assertEqual(self.start().status_code, 303)
        first = self.last()
        self.pay(first)
        end = self.order(first)["paid_until"]
        # Outside the renewal window another Pix is refused.
        self.assertEqual(self.start().status_code, 409)
        with commercial.transaction() as db:
            end = int(time()) + 3 * 86400
            db.execute(text("UPDATE pix_orders SET paid_until=:end WHERE id=:id"), {"end": end, "id": first["metadata"]["planet_pix"]})
            db.execute(text("UPDATE subscriptions SET period_end=:end WHERE external_id=:id"),
                       {"end": end, "id": first["metadata"]["planet_pix"]})
        page = self.api.get("/assinatura", headers=self.headers).text
        self.assertIn(fixture.catalog("pt-BR")["pix.renewal_open"], page)
        # Another plan is still blocked while the pass is active.
        self.assertEqual(self.start("plus_annual").status_code, 409)
        self.assertEqual(self.start().status_code, 303)
        renewal = self.last()
        self.pay(renewal)
        row = self.order(renewal)
        self.assertEqual(row["state"], "paid")
        self.assertEqual(row["renews"], first["metadata"]["planet_pix"])
        self.assertEqual(row["access_start"], end)
        self.assertEqual(row["paid_until"], pix.access_end(end, "plus_monthly"))
        with get_engine().connect() as db:
            self.assertEqual(commercial.current_subscription(db, self.owner)["external_id"],
                             first["metadata"]["planet_pix"])
            with patch.object(commercial, "time", return_value=end + 1):
                self.assertEqual(commercial.current_subscription(db, self.owner)["external_id"], row["id"])
        self.assertEqual(self.usage()["plan"], "plus_monthly")
        self.assertEqual(self.start().status_code, 409)
        with get_engine().connect() as db:
            self.assertEqual(db.execute(text("SELECT count(*) FROM pix_orders WHERE account_id=:o AND state='conflict'"),
                                        {"o": self.owner}).scalar_one(), 0)
        # An early pass still prevents a duplicate purchase if the previous
        # pass stops granting access before the next period starts.
        with commercial.transaction() as db:
            db.execute(text("UPDATE subscriptions SET status='canceled' WHERE external_id=:id"),
                       {"id": first["metadata"]["planet_pix"]})
        self.assertEqual(self.usage()["plan"], "free")
        self.assertEqual(self.start().status_code, 409)
        with self.assertRaises(stripe.BillingConflict):
            stripe.checkout(self.owner, self.prices["plus_annual"])


    def test_admin_refund_requires_confirmation_and_closes_access(self):
        member = fixture.staff_headers(self.headers)
        self.assertEqual(self.start().status_code, 303)
        session = self.last()
        self.pay(session)
        order_id = session["metadata"]["planet_pix"]
        path = f"/admin/comercial/pix/{order_id}/reembolso"
        self.assertIn(self.api.post(path, headers=member, data={"confirm": "true"}).status_code, {401, 403})
        admin_owner, admin = account("pix-admin")
        with commercial.transaction() as db:
            db.execute(text("UPDATE accounts SET commercial_role='admin' WHERE id=:id"), {"id": admin_owner})
        admin = fixture.staff_headers(admin)
        self.assertEqual(self.api.post(path, headers=admin, data={}).status_code, 400)
        self.assertEqual(self.refunds, [])
        response = self.api.post(path, headers=admin, data={"confirm": "true"}, follow_redirects=False)
        self.assertEqual(response.status_code, 303, response.text)
        self.assertEqual(self.refunds[0][1], f"planet-test-pix-refund-{order_id}")
        self.assertEqual(self.order(session)["state"], "refunded")
        self.assertEqual(self.usage()["plan"], "free")
        self.assertEqual(self.api.post(path, headers=admin, data={"confirm": "true"}).status_code, 409)
        self.assertEqual(len(self.refunds), 1)

    def test_local_dispute_blocks_pix_credit_despite_stale_charge(self):
        self.assertEqual(self.start().status_code, 303)
        session = self.last()
        self.pay(session)
        order = self.order(session)
        self.assertGreater(pix_changes.quote(self.owner, self.prices["annual"])["credit"], 0)
        with commercial.transaction() as db:
            db.execute(text("""INSERT INTO payment_disputes
                (id,account_id,charge,payment_intent,amount,currency,status,reason,created,updated)
                VALUES (:id,:owner,'ch_pixDisputed',:payment,1990,'brl','lost','fraudulent',:now,:now)"""),
                       {"id": "dp_pix" + str(self.owner), "owner": self.owner, "payment": order["payment_intent"], "now": int(time())})
            self.assertTrue(pix.disputed_credit(db, order["id"]))
        with self.assertRaises(stripe.BillingConflict):
            pix_changes.quote(self.owner, self.prices["annual"])
        with self.assertRaises(stripe.BillingConflict):
            pix.admin_refund(1, order["id"])
        self.assertEqual(self.refunds, [])

    def test_disputed_pix_is_never_refunded(self):
        self.assertEqual(self.start().status_code, 303)
        session = self.last()
        self.pay(session, disputed=True)
        with self.assertRaises(stripe.BillingConflict):
            pix.admin_refund(1, session["metadata"]["planet_pix"])
        self.assertEqual(self.refunds, [])


class RefundApprovalAndDisputes(unittest.TestCase):
    def setUp(self):
        self.owner, self.headers = account("refund-approval")
        self.api = TestClient(fixture.app, base_url="https://testserver")
        with commercial.transaction() as db:
            db.execute(text("UPDATE accounts SET email_verified=1 WHERE id=:owner"), {"owner": self.owner})
            db.execute(text("INSERT INTO billing_customers VALUES (:owner,'stripe',:id)"),
                       {"owner": self.owner, "id": "cus_approval" + str(self.owner)})
        self.ticket = support.create(self.owner, "QA", "refund", "", "pt-BR", "teste", None,
                                     invoice="in_approval" + str(self.owner), refund_reason="duplicate")
        with commercial.transaction() as db:
            db.execute(text("""UPDATE refund_cases SET status='awaiting_approval', payment=:payment, charge=:charge,
                amount=1990, currency='brl' WHERE ticket=:t"""),
                       {"t": self.ticket, "charge": "ch_approval" + str(self.owner), "payment": "pi_approval" + str(self.owner)})

    def status(self):
        with get_engine().connect() as db:
            return db.execute(text("SELECT status FROM refund_cases WHERE ticket=:t"), {"t": self.ticket}).scalar_one()

    def test_only_an_administrator_decides(self):
        path = f"/admin/suporte/ficha/{self.ticket}/reembolso"
        auditor_owner, auditor = account("refund-auditor")
        admin_owner, admin = account("refund-admin")
        with commercial.transaction() as db:
            db.execute(text("UPDATE accounts SET commercial_role='auditor' WHERE id=:id"), {"id": auditor_owner})
            db.execute(text("UPDATE accounts SET commercial_role='admin' WHERE id=:id"), {"id": admin_owner})
        auditor, admin = fixture.staff_headers(auditor), fixture.staff_headers(admin)
        self.assertEqual(self.api.post(path, headers=auditor, data={"decision": "approve", "confirm": "true"}).status_code, 403)
        self.assertEqual(self.api.post(path, headers=admin, data={"decision": "approve"}).status_code, 400)
        page = self.api.get(f"/admin/suporte/ficha/{self.ticket}", headers=admin).text
        self.assertIn(fixture.catalog("pt-BR")["support.refund_approve"], page)
        response = self.api.post(path, headers=admin, data={"decision": "approve", "confirm": "true"},
                                 follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.status(), "approved")
        self.assertEqual(self.api.post(path, headers=admin, data={"decision": "reject", "confirm": "true"}).status_code, 409)
        with get_engine().connect() as db:
            self.assertEqual(db.execute(text("SELECT approved_by FROM refund_cases WHERE ticket=:t"),
                                        {"t": self.ticket}).scalar_one(), admin_owner)

    def test_rejection_notifies_the_customer(self):
        self.assertTrue(refunds.reject(1, self.ticket))
        self.assertEqual(self.status(), "rejected")
        with get_engine().connect() as db:
            self.assertEqual(db.execute(text("SELECT count(*) FROM support_mail WHERE ticket=:t AND kind='refund_rejected'"),
                                        {"t": self.ticket}).scalar_one(), 1)

    def test_live_refunds_have_their_own_switch(self):
        with patch.dict(os.environ, LIVE):
            self.assertFalse(refunds._enabled())
            with patch.dict(os.environ, {"PLANET_REFUNDS_SANDBOX_ENABLED": "1"}):
                self.assertFalse(refunds._enabled())
            with patch.dict(os.environ, {"PLANET_REFUNDS_LIVE_ENABLED": "1"}):
                self.assertTrue(refunds._enabled())
                with self.assertRaises(refunds.Review):
                    refunds._sandbox({"livemode": False})
                self.assertEqual(refunds._sandbox({"livemode": True}), {"livemode": True})

    def test_rejected_case_is_not_restored_by_concurrent_evaluation(self):
        started, release = Event(), Event()
        with commercial.transaction() as db:
            db.execute(text("""UPDATE refund_cases SET status='queued',payment=NULL,charge=NULL,due=0
                WHERE ticket=:id"""), {"id": self.ticket})

        def evaluate(job):
            self.assertEqual(job["ticket"], self.ticket)
            started.set()
            self.assertTrue(release.wait(5))
            return "pi_race", "ch_race", 1990, "brl", None, "approved policy"

        with patch.dict(os.environ, {**TEST, "PLANET_REFUNDS_SANDBOX_ENABLED": "1"}), \
                patch.object(refunds, "_evaluate", side_effect=evaluate), ThreadPoolExecutor(1) as pool:
            worker = pool.submit(refunds.process_one)
            try:
                self.assertTrue(started.wait(5))
                self.assertTrue(refunds.reject(1, self.ticket))
            finally:
                release.set()
            worker.result(timeout=5)
        self.assertEqual(self.status(), "rejected")

    def test_refund_waits_for_plan_lock_and_revalidates_new_renewal_invoice(self):
        self.assertTrue(refunds.approve(1, self.ticket))
        sub = "sub_refund" + str(self.owner)
        with commercial.transaction() as db:
            db.execute(text("UPDATE refund_cases SET subscription=:sub,due=0 WHERE ticket=:id"),
                       {"sub": sub, "id": self.ticket})
        with patch.dict(os.environ, {**TEST, "PLANET_REFUNDS_SANDBOX_ENABLED": "1"}), \
                patch.object(stripe, "send", return_value={
                    "id": sub, "customer": "cus_approval" + str(self.owner),
                    "latest_invoice": "in_new_renewal", "livemode": False}) as provider:
            # Model a lease owned by a separate worker process.
            with commercial.transaction() as db:
                db.execute(text("INSERT INTO commercial_change_lock VALUES (:owner,'external-worker',:expires)"),
                           {"owner": self.owner, "expires": int(time()) + 120})
            with ThreadPoolExecutor(1) as pool:
                pool.submit(refunds.process_one).result(timeout=5)
            provider.assert_not_called()
            self.assertEqual(self.status(), "approved")
            with commercial.transaction() as db:
                db.execute(text("DELETE FROM commercial_change_lock WHERE owner=:owner"), {"owner": self.owner})
                db.execute(text("UPDATE refund_cases SET due=0 WHERE ticket=:id"), {"id": self.ticket})
            refunds.process_one()
            provider.assert_called_once_with("/subscriptions/" + sub)
        self.assertEqual(self.status(), "review")

    def test_concurrent_older_stripe_snapshot_cannot_reopen_closed_dispute(self):
        started, release = Event(), Event()
        dispute = "dp_race" + str(self.owner)
        charge = "ch_approval" + str(self.owner)
        remote = {"status": "needs_response"}

        def provider(path):
            if path == "/disputes/" + dispute:
                return {"id": dispute, "livemode": False, "charge": charge, "amount": 1990,
                        "currency": "brl", "status": remote["status"]}
            self.assertEqual(path, "/charges/" + charge)
            if not started.is_set():
                started.set()
                self.assertTrue(release.wait(5))
            return {"id": charge, "livemode": False, "customer": "cus_approval" + str(self.owner),
                    "payment_intent": "pi_approval" + str(self.owner)}

        def event(kind):
            return {"id": f"evt_{kind}{self.owner}", "type": "charge.dispute." + kind,
                    "data": {"object": {"id": dispute}}}

        with patch.dict(os.environ, TEST), patch.object(stripe, "send", side_effect=provider), ThreadPoolExecutor(1) as pool:
            older = pool.submit(refunds.dispute_event, event("created"))
            try:
                self.assertTrue(started.wait(5))
                remote["status"] = "won"
                refunds.dispute_event(event("closed"))
            finally:
                release.set()
            older.result(timeout=5)
        with get_engine().connect() as db:
            self.assertEqual(db.execute(text("SELECT status FROM payment_disputes WHERE id=:id"),
                                        {"id": dispute}).scalar_one(), "won")

    def test_dispute_is_recorded_from_current_state_and_stops_refunds(self):
        dispute_id = "dp_launch" + str(self.owner)
        charge_id = "ch_approval" + str(self.owner)
        remote = {"status": "needs_response"}

        def provider(path, data=None, idempotency=None, **options):
            if path == "/disputes/" + dispute_id:
                return {"id": dispute_id, "livemode": False, "charge": charge_id, "amount": 1990,
                        "currency": "brl", "reason": "fraudulent", "status": remote["status"]}
            if path == "/charges/" + charge_id:
                return {"id": charge_id, "livemode": False, "customer": "cus_approval" + str(self.owner),
                        "payment_intent": "pi_approval" + str(self.owner)}
            raise AssertionError(path)

        def deliver(event_id, kind):
            body = json.dumps({"id": event_id, "type": kind, "livemode": False,
                               "data": {"object": {"id": dispute_id}}}).encode()
            return self.api.post("/api/stripe/webhook", content=body,
                                 headers={"Stripe-Signature": signature(body, TEST["PLANET_STRIPE_TEST_WEBHOOK_SECRET"])})

        with patch.dict(os.environ, TEST), patch.object(stripe, "send", side_effect=provider):
            # The "closed" delivery arrives first; the record follows Stripe's current state.
            remote["status"] = "lost"
            self.assertEqual(deliver("evt_dpclosed" + str(self.owner), "charge.dispute.closed").status_code, 200)
            self.assertEqual(deliver("evt_dpcreated" + str(self.owner), "charge.dispute.created").status_code, 200)
            self.assertEqual(deliver("evt_dpcreated" + str(self.owner), "charge.dispute.created").status_code, 200)
        with get_engine().connect() as db:
            row = db.execute(text("SELECT account_id,status FROM payment_disputes WHERE id=:id"), {"id": dispute_id}).one()
            self.assertEqual(tuple(row), (self.owner, "lost"))
            self.assertEqual(db.execute(text("SELECT count(*) FROM commercial_audit WHERE action='dispute' AND target=:id"),
                                        {"id": dispute_id}).scalar_one(), 1)
        self.assertEqual(self.status(), "review")
        self.assertFalse(refunds.approve(1, self.ticket))


class Platform(unittest.TestCase):
    def test_sqlite_connection_settings(self):
        with get_engine().connect() as db:
            self.assertEqual(db.exec_driver_sql("PRAGMA journal_mode").scalar(), "wal")
            self.assertEqual(db.exec_driver_sql("PRAGMA busy_timeout").scalar(), 30000)
            self.assertEqual(db.exec_driver_sql("PRAGMA foreign_keys").scalar(), 1)

    def test_production_switches_for_pix_and_refunds(self):
        import tempfile
        from pathlib import Path
        import sqlite3
        with tempfile.TemporaryDirectory() as root:
            with sqlite3.connect(Path(root) / "plantia.db") as db:
                db.execute("CREATE TABLE fixture (id INTEGER)")
            (Path(root) / "uploads").mkdir()
            env = {
                "PLANET_DEPLOYMENT": "production", "RAILWAY_ENVIRONMENT_NAME": "production",
                "RAILWAY_VOLUME_MOUNT_PATH": root, "PLANET_DATA_DIR": root,
                "PLANET_PUBLIC_ORIGIN": "https://planetia.example.com", "PLANET_REQUIRE_VERIFIED_EMAIL": "1",
                "PLANET_PRIVACY_CONTACT": "privacy@example.com", "PLANET_RESEND_API_KEY": "re_fixture",
                "PLANET_RESEND_FROM": "PLANET-IA <verify@example.com>", "GEMINI_API_KEY": "fixture",
                "PLANET_STRIPE_MODE": "live", "PLANET_STRIPE_LIVE_ENABLED": "0", "PORT": "8080",
            }
            self.assertEqual(validate(env), 8080)
            for name in ("PLANET_PIX_LIVE_ENABLED", "PLANET_REFUNDS_LIVE_ENABLED"):
                with self.subTest(name=name):
                    with self.assertRaises(ValueError):
                        validate({**env, name: "1"})
                    with self.assertRaises(ValueError):
                        validate({**env, name: "yes"})
                    self.assertEqual(validate({**env, name: "0"}), 8080)
            with self.assertRaises(ValueError):
                validate({**env, "PLANET_REFUNDS_SANDBOX_ENABLED": "1"})


class PixAvailability(unittest.TestCase):
    """Pix display conditions on staging and why the button can be absent."""

    SECRET = "sk_test_DoNotPrintThisValue123"

    def setUp(self):
        self.env = patch.dict(os.environ, {**TEST, "PLANET_STRIPE_TEST_KEY": self.SECRET})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.api = TestClient(fixture.app, base_url="https://testserver")

    def diagnose(self):
        with get_engine().connect() as db:
            return pix.diagnostics(db)

    def offered(self, headers, market="BR"):
        response = self.api.get("/api/assinatura", headers=headers, params={"market": market})
        self.assertEqual(response.status_code, 200, response.text)
        return [price["plan"] for price in response.json()["prices"] if price["pix_checkout"]]

    def sellable(self):
        return sorted(plan for plan, row in self.diagnose()["plans"].items() if row["offer"])

    def test_diagnostics_match_enabled_and_never_reveal_values(self):
        cases = {
            "staging": ({}, []),
            "no deployment": ({"PLANET_DEPLOYMENT": ""}, ["PLANET_DEPLOYMENT=staging"]),
            "railway production": ({"RAILWAY_ENVIRONMENT_NAME": "production"}, ["RAILWAY_ENVIRONMENT_NAME=staging"]),
            "live key in test": ({"PLANET_STRIPE_TEST_KEY": "sk_live_fixture", "PLANET_STRIPE_KEY": ""},
                                 ["PLANET_STRIPE_TEST_KEY"]),
            "no webhook secret": ({"PLANET_STRIPE_TEST_WEBHOOK_SECRET": "", "PLANET_STRIPE_WEBHOOK_SECRET": ""},
                                  ["PLANET_STRIPE_TEST_WEBHOOK_SECRET"]),
            "unknown mode": ({"PLANET_STRIPE_MODE": "sandbox"}, ["PLANET_STRIPE_MODE"]),
            "live without Pix switch": (LIVE, ["PLANET_PIX_LIVE_ENABLED=1"]),
            "live with Pix switch": ({**LIVE, "PLANET_PIX_LIVE_ENABLED": "1"}, []),
        }
        for name, (env, issues) in cases.items():
            with self.subTest(name), patch.dict(os.environ, env):
                report = self.diagnose()
                self.assertEqual(report["issues"], issues)
                self.assertEqual(report["enabled"], pix.enabled())
                self.assertNotIn(self.SECRET, json.dumps(report))
                self.assertNotIn("whsec_", json.dumps(report))

    def test_every_eligible_account_sees_pix_for_each_official_price(self):
        sellable = self.sellable()
        self.assertIn("plus_monthly", sellable)
        now = int(time())
        states = {
            "new": None,
            "expired pass": ("paid", now - 10, "active", now - 10),
            "refunded pass": ("refunded", now - 10, "canceled", now - 10),
            "abandoned Pix": ("expired", None, None, None),
            "unpaid Pix for another plan": ("pending", None, None, None),
        }
        for name, state in states.items():
            with self.subTest(name):
                owner, headers = account("pix-visible")
                if state:
                    order_state, until, status, end = state
                    oid = f"{owner:032x}"
                    with commercial.transaction() as db:
                        db.execute(text("""INSERT INTO pix_orders (id,account_id,plan,amount,locale,created,state,
                            session_id,customer,payment_intent,paid_until,next_check,access_start) VALUES
                            (:id,:owner,'plus_annual',14990,'pt-BR',:old,:state,:session,:customer,:intent,:until,:far,:old)"""),
                                   dict(id=oid, owner=owner, old=now - 86400 * 40, state=order_state,
                                        session="cs_test_visible" + str(owner), customer="cus_visible" + str(owner),
                                        intent="pi_visible" + str(owner), until=until, far=now + 10 ** 6))
                        if status:
                            db.execute(text("""INSERT INTO subscriptions VALUES
                                ('stripe_pix',:id,:owner,'plus_annual',:status,:end,0,'BRL',14990,'BR',:checked)"""),
                                       dict(id=oid, owner=owner, status=status, end=end, checked=time_ns()))
                self.assertEqual(sorted(self.offered(headers)), sellable)
                self.assertEqual(self.offered(headers, "US"), [])

    def test_missing_setting_is_shown_to_operators_only(self):
        owner, headers = account("pix-customer")
        admin_owner, admin = account("pix-operator")
        with commercial.transaction() as db:
            db.execute(text("UPDATE accounts SET commercial_role='admin' WHERE id=:id"), {"id": admin_owner})
        self.assertEqual(self.api.get("/assinatura", headers=headers).text.count('action="/assinatura/pix"'),
                         len(self.sellable()))
        self.assertNotIn(fixture.catalog("pt-BR")["pix.diagnostics"], self.api.get("/assinatura", headers=admin).text)
        with patch.dict(os.environ, {"PLANET_DEPLOYMENT": ""}):
            customer_page = self.api.get("/assinatura", headers=headers).text
            operator_page = self.api.get("/assinatura", headers=admin).text
            self.assertNotIn('action="/assinatura/pix"', customer_page)
            self.assertNotIn("PLANET_DEPLOYMENT", customer_page)
            self.assertIn("<code>PLANET_DEPLOYMENT=staging</code>", operator_page)
            panel = self.api.get("/admin/comercial", headers=fixture.staff_headers(admin)).text
            self.assertIn("<code>PLANET_DEPLOYMENT=staging</code>", panel)
            self.assertNotIn(self.SECRET, panel + operator_page)

    def test_active_premium_annual_hides_pix_and_the_report_says_why(self):
        from scripts.payment_diagnostics import report
        now = int(time())
        for provider, block in (("stripe", "card_active"), ("stripe_pix", "pix_active")):
            with self.subTest(provider):
                owner, headers = account("premium-annual")
                with commercial.transaction() as db:
                    commercial.apply_subscription(db, commercial.SubscriptionSnapshot(
                        provider=provider, external_id=f"premium-{provider}-{owner}", account_id=owner,
                        plan="annual", status="active", period_end=now + 300 * 86400, cancel_pending=False,
                        currency="BRL", amount=19990, market="BR", checked_at=time_ns()))
                # One active plan at a time: a second purchase would overlap the paid year.
                self.assertTrue(pix.enabled())
                self.assertEqual(self.offered(headers), [])
                self.assertEqual(report(owner)["account"]["purchase_block"], block)

    def test_command_line_report_reads_only(self):
        from scripts.payment_diagnostics import report
        owner, _ = account("pix-script")
        with get_engine().connect() as db:
            before = db.execute(text("SELECT count(*) FROM pix_orders")).scalar_one()
        with patch.object(stripe, "send", side_effect=AssertionError("no Stripe call")):
            data = report(owner)
        self.assertTrue(data["pix"]["enabled"])
        self.assertIsNone(data["account"]["purchase_block"])
        self.assertNotIn(self.SECRET, json.dumps(data, default=str))
        with get_engine().connect() as db:
            self.assertEqual(db.execute(text("SELECT count(*) FROM pix_orders")).scalar_one(), before)


class Translations(unittest.TestCase):
    def setUp(self):
        self.catalogs = {path.rsplit("/", 1)[-1][:-5]: json.load(open(path, encoding="utf-8"))
                         for path in glob.glob(os.path.join(LOCALES, "*.json"))}

    def test_twelve_languages_share_every_key_and_placeholder(self):
        self.assertEqual(len(self.catalogs), 12)
        reference = self.catalogs["pt-BR"]
        for locale, messages in self.catalogs.items():
            self.assertEqual(set(messages), set(reference), locale)
            for key, value in reference.items():
                if key.startswith(("commercial.", "pix.", "support.", "quota.")):
                    self.assertEqual(set(re.findall(r"\{[a-z_]+\}", messages[key])),
                                     set(re.findall(r"\{[a-z_]+\}", value)), (locale, key))

    def test_audit_actions_and_statuses_have_labels(self):
        source = "".join(open(path, encoding="utf-8").read() for path in glob.glob(
            os.path.join(LOCALES, "..", "**", "*.py"), recursive=True))
        actions = set(re.findall(r'audit\(db, [^,]+, "([a-z_.]+)"', source))
        self.assertIn("dispute", actions)
        statuses = {"active", "canceled", "pending", "expired", "disputed", "unmapped", "trialing", "past_due",
                    "incomplete", "incomplete_expired", "unpaid", "paused"}
        for locale, messages in self.catalogs.items():
            for action in actions:
                self.assertIn("commercial.event." + action, messages, locale)
            for status in statuses:
                self.assertIn("commercial.status." + status, messages, locale)
            for state in ("queued", "awaiting_approval", "approved", "processing", "review", "succeeded", "rejected"):
                self.assertIn("support.refund_state." + state, messages, locale)

    def test_brand_and_plan_names_are_not_translated_as_words(self):
        mistakes = ("franja", "Streifen", "الشريط", "धारी", "garis", "ストライプ", "스트라이프",
                    "Prima ", "Prime ", "Premio ", "Jahrbuch", "قسط", "保费", "Premi ")
        for locale, messages in self.catalogs.items():
            for key in ("commercial.plan.monthly", "commercial.plan.annual", "commercial.payment_unavailable",
                        "commercial.stripe_price", "commercial.status.trialing"):
                for mistake in mistakes:
                    self.assertNotIn(mistake, messages[key], (locale, key))
            self.assertNotIn("test", messages["commercial.payment_unavailable"].lower(), locale)


if __name__ == "__main__":
    unittest.main()
