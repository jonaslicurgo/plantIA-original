"""Pix contract tests with signed deliveries and a simulated Stripe Sandbox."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import hmac
import json
from time import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from plantia import commercial
from plantia.database import get_engine
from plantia.services import pix, stripe_billing as stripe


class PixCheckout(unittest.TestCase):
    def setUp(self):
        mail = f"pix-{self._testMethodName.lower()}@example.com"
        fixture.accounts.register(mail, fixture.PASSWORD)
        token = fixture.accounts.login(mail, fixture.PASSWORD)
        self.owner = fixture.accounts.account_for(token)
        self.headers = {"Authorization": f"Bearer {token}"}
        self.api = TestClient(fixture.app, base_url="https://testserver")
        env = patch.dict("os.environ", {
            "PLANET_DEPLOYMENT": "staging", "RAILWAY_ENVIRONMENT_NAME": "staging", "PLANET_STRIPE_MODE": "test",
            "PLANET_STRIPE_TEST_KEY": "sk_test_fixture", "PLANET_STRIPE_TEST_WEBHOOK_SECRET": "whsec_pix",
        })
        env.start()
        self.addCleanup(env.stop)
        self.customer = "cus_fixturePix"
        self.checkout_params = None
        self.remote_subscriptions = []
        self.session_id = f"cs_test_Pix{self.owner}"

        def send(path, data=None, idempotency=None):
            if path.startswith("/subscriptions?"):
                return {"data": self.remote_subscriptions, "has_more": False}
            if path == "/checkout/sessions":
                self.checkout_params = data
                self.assertTrue(idempotency.startswith("planet-test-pix-"))
                self.session = {
                    "id": self.session_id, "mode": "payment", "status": "open", "payment_status": "unpaid",
                    "livemode": False, "customer": self.customer, "currency": "brl",
                    "amount_total": data["line_items[0][price_data][unit_amount]"],
                    "metadata": {"planet_pix": data["metadata[planet_pix]"]},
                    "url": "https://checkout.stripe.com/c/pay/" + self.session_id,
                }
                return self.session
            self.assertTrue(path.startswith(f"/checkout/sessions/{self.session_id}?expand"))
            return self.session

        adapter = patch.object(stripe, "send", side_effect=send)
        adapter.start()
        self.addCleanup(adapter.stop)
        customer = patch.object(stripe, "customer", return_value=self.customer)
        customer.start()
        self.addCleanup(customer.stop)
        with get_engine().connect() as db:
            self.price = db.execute(text("""SELECT id FROM commercial_prices
                WHERE market='BR' AND plan='plus_monthly' AND enabled=1""")).scalar_one()

    def start(self):
        return self.api.post("/assinatura/pix", headers=self.headers, data={"price": self.price},
                             follow_redirects=False)

    def deliver(self, kind, suffix, obj=None, *, valid=True):
        raw = json.dumps({"id": "evt_pix" + suffix, "livemode": False, "type": kind,
                          "data": {"object": obj or self.session}}).encode()
        now = str(int(time()))
        sig = hmac.new(b"whsec_pix" if valid else b"wrong", now.encode() + b"." + raw, hashlib.sha256).hexdigest()
        return self.api.post("/api/stripe/webhook", content=raw,
                             headers={"stripe-signature": f"t={now},v1={sig}"})

    def subscription(self):
        return self.api.get("/api/assinatura", headers=self.headers).json()

    def test_confirmation_replay_refund_and_allowance(self):
        with commercial.transaction() as db:
            for _ in range(3):
                db.execute(text("INSERT INTO ai_meter(account_id,feature,created_at,state) VALUES (:owner,'identify',:now,'success')"),
                           {"owner": self.owner, "now": int(time())})
        response = self.start()
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.checkout_params["mode"], "payment")
        self.assertEqual(self.checkout_params["payment_method_types[0]"], "pix")
        self.assertEqual(self.checkout_params["line_items[0][price_data][unit_amount]"], 1990)
        self.assertFalse(any("coupon" in key for key in self.checkout_params))
        self.assertEqual(self.deliver("checkout.session.completed", "Unpaid").status_code, 200)
        self.assertEqual(self.subscription()["usage"]["plan"], "free")
        self.session.update(status="complete", payment_intent={"status": "requires_action"})
        with self.assertRaises(stripe.BillingConflict):
            pix.cancel(self.owner)
        self.session.update(status="complete", payment_status="paid", payment_intent={
            "id": "pi_fixturePix", "status": "succeeded", "amount_received": 1990, "currency": "brl",
            "metadata": self.session["metadata"], "latest_charge": {
                "payment_intent": "pi_fixturePix", "paid": True, "amount_refunded": 0,
                "payment_method_details": {"type": "pix"},
            },
        })
        self.assertEqual(self.deliver("checkout.session.async_payment_succeeded", "Bad", valid=False).status_code, 400)
        self.assertEqual(self.subscription()["usage"]["plan"], "free")
        with ThreadPoolExecutor(max_workers=3) as workers:
            results = list(workers.map(lambda suffix: self.deliver("checkout.session.async_payment_succeeded", suffix),
                                       ["Paid", "Paid", "PaidAgain"]))
        self.assertEqual([r.status_code for r in results], [200, 200, 200])
        data = self.subscription()
        self.assertEqual(data["usage"]["remaining"], 50)
        self.assertEqual(data["subscription"]["provider"], "stripe_pix")
        with get_engine().connect() as db:
            self.assertEqual(db.execute(text("SELECT count(*) FROM ai_meter WHERE account_id=:owner"),
                                        {"owner": self.owner}).scalar_one(), 3)
        with patch.object(fixture.accounts, "send_email") as send_email:
            pix.notify_one()
            send_email.assert_called_once()
            with commercial.transaction() as db:
                db.execute(text("UPDATE pix_mail SET due=:now WHERE kind='reminder' AND order_id=:id"),
                           {"now": int(time()), "id": self.session["metadata"]["planet_pix"]})
            pix.notify_one()
            self.assertEqual(send_email.call_count, 2)
        charge = self.session["payment_intent"]["latest_charge"]
        charge["amount_refunded"] = 1990
        with commercial.transaction() as db:
            db.execute(text("UPDATE pix_orders SET next_check=0 WHERE id=:order"),
                       {"order": self.session["metadata"]["planet_pix"]})
        pix.refresh_pending()
        self.assertEqual(self.subscription()["usage"]["plan"], "free")
        self.assertEqual(self.deliver("charge.refunded", "Refund", charge).status_code, 200)
        self.assertEqual(self.deliver("checkout.session.completed", "Late").status_code, 200)
        self.assertEqual(self.subscription()["usage"]["plan"], "free")

    def test_expiration_releases_account_and_card_blocks_pix(self):
        self.assertEqual(self.start().status_code, 303)
        self.session["status"] = "expired"
        self.assertEqual(self.deliver("checkout.session.expired", "Expired").status_code, 200)
        self.assertEqual(self.subscription()["pix_order"]["status"], "expired")
        fixture.grant_fixture_subscription(self.owner, "plus_monthly")
        self.assertEqual(self.start().status_code, 409)

    def test_pix_stays_visible_after_card_return_refresh_and_new_login(self):
        session_id = "cs_test_Card"
        card = {"id": session_id, "customer": self.customer, "status": "open",
                "url": "https://checkout.stripe.com/c/pay/" + session_id}
        with commercial.transaction() as db:
            stripe._reserve_checkout(db, self.owner, self.price, int(time()))
            db.execute(text("UPDATE checkout_pending SET url=:url,session_id=:session WHERE account_id=:owner"),
                       {"url": card["url"], "session": session_id, "owner": self.owner})
        for _ in range(2):
            page = self.api.get("/assinatura", headers=self.headers)
            self.assertIn('action="/assinatura/pix"', page.text)
        self.api.post("/api/auth/logout", headers=self.headers)
        mail = f"pix-{self._testMethodName.lower()}@example.com"
        login = self.api.post("/api/auth/login", data={"email": mail, "password": fixture.PASSWORD})
        self.assertEqual(login.status_code, 200)
        self.headers = {"Authorization": "Bearer " + login.json()["access_token"]}
        self.assertIn('action="/assinatura/pix"', self.api.get("/assinatura", headers=self.headers).text)
        send = stripe.send.side_effect

        def provider(path, data=None, idempotency=None):
            if path == "/checkout/sessions/" + session_id:
                return card
            if path == "/checkout/sessions/" + session_id + "/expire":
                card["status"] = "expired"
                return card
            return send(path, data, idempotency)

        with patch.object(stripe, "account_customer", return_value=self.customer),              patch.object(stripe, "send", side_effect=provider):
            card["status"] = "complete"
            self.assertEqual(self.start().status_code, 409)
            self.assertIsNone(self.checkout_params)
            card["status"] = "open"
            self.assertEqual(self.start().status_code, 303)
        self.assertEqual(card["status"], "expired")
        self.assertEqual(self.checkout_params["mode"], "payment")

    def test_unpaid_pix_can_be_closed_to_switch_method(self):
        self.assertEqual(self.start().status_code, 303)
        fallback = stripe.send.side_effect

        def provider(path, data=None, idempotency=None):
            if path == "/checkout/sessions/" + self.session_id + "/expire":
                self.session["status"] = "expired"
                return self.session
            return fallback(path, data, idempotency)

        with patch.object(stripe, "send", side_effect=provider):
            response = self.api.post("/assinatura/pix/cancelar", headers=self.headers, follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.subscription()["pix_order"]["status"], "expired")
        with get_engine().connect() as db:
            self.assertIsNone(pix.pending(db, self.owner))

    def test_paid_pix_with_other_access_enters_administrative_review(self):
        self.assertEqual(self.start().status_code, 303)
        fixture.grant_fixture_subscription(self.owner, "annual")
        self.session.update(status="complete", payment_status="paid", payment_intent={
            "id": "pi_overlapPix", "status": "succeeded", "amount_received": 1990, "currency": "brl",
            "metadata": self.session["metadata"], "latest_charge": {
                "payment_intent": "pi_overlapPix", "paid": True, "amount_refunded": 0,
                "payment_method_details": {"type": "pix"},
            },
        })
        self.assertEqual(self.deliver("checkout.session.async_payment_succeeded", "Overlap").status_code, 200)
        self.assertEqual(self.subscription()["pix_order"]["status"], "conflict")
        self.assertEqual(self.subscription()["usage"]["plan"], "annual")
        with get_engine().connect() as db:
            self.assertTrue(db.execute(text("SELECT 1 FROM commercial_audit WHERE target=:id AND action='pix.conflict'"),
                                       {"id": self.session["metadata"]["planet_pix"]}).scalar())

    def test_already_paid_card_missing_webhook_blocks_pix(self):
        self.remote_subscriptions = [{"status": "active"}]
        self.assertEqual(self.start().status_code, 409)
        self.assertIsNone(self.checkout_params)
        self.assertIsNone(self.subscription()["pix_order"])

    def test_live_never_allows_pix_and_all_languages_present(self):
        with patch.dict("os.environ", {"PLANET_STRIPE_MODE": "live"}):
            self.assertEqual(self.start().status_code, 503)
        for locale in fixture.LANGUAGES:
            page = self.api.get("/assinatura", headers={**self.headers, "Accept-Language": locale})
            self.assertIn(fixture.catalog(locale)["pix.pay"], page.text)
            self.assertIn('action="/assinatura/pix"', page.text)

    def test_orphaned_extra_credit_is_restored_once(self):
        from plantia.services import ai_meter
        now = int(time())
        with commercial.transaction() as db:
            db.execute(text("""INSERT INTO ai_meter(account_id,feature,created_at,state,credit_reserved)
                VALUES (:owner,'identify',:when,'running',1)"""),
                       {"owner": self.owner, "when": now - commercial.AI_RESERVATION_AGE})
            ai_meter.recover_reservations(db, self.owner)
            ai_meter.recover_reservations(db, self.owner)
            self.assertEqual(commercial.credit_balance(db, self.owner), 1)
            self.assertEqual(commercial.allowance(db, self.owner)["remaining"], 3)

    def test_plan_amounts_and_annual_calendar(self):
        for plan, amount in (("plus_monthly", 1990), ("plus_annual", 14990), ("monthly", 3990), ("annual", 19990)):
            mapping = dict(market="BR", currency="BRL", plan=plan, amount=amount)
            self.assertTrue(pix.offer(mapping))
            self.assertFalse(pix.offer({**mapping, "market": "US"}))
            self.assertFalse(pix.offer({**mapping, "currency": "USD"}))
            self.assertFalse(pix.offer({**mapping, "amount": 1}))
        leap_day = datetime(2028, 2, 29, 12, tzinfo=timezone.utc)
        start = int(leap_day.timestamp())
        self.assertEqual(pix.access_end(start, "monthly") - start, 30 * 86400)
        self.assertEqual(datetime.fromtimestamp(pix.access_end(start, "annual"), timezone.utc),
                         leap_day.replace(year=2029, day=28))
