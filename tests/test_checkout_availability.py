"""Regression coverage for the storefront with legacy Stripe sandbox settings."""

import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from plantia import commercial
from plantia.services import stripe_billing


class CheckoutAvailability(unittest.TestCase):
    def test_blank_test_settings_use_legacy_and_all_paid_plans_open_checkout(self):
        email = "checkout-availability@example.com"
        fixture.accounts.register(email, fixture.PASSWORD)
        token = fixture.accounts.login(email, fixture.PASSWORD)
        owner = fixture.accounts.account_for(token)
        headers = {"Authorization": f"Bearer {token}", "Accept-Language": "pt-BR"}
        api = TestClient(fixture.app, base_url="https://testserver")
        prices = {"plus_monthly": 1990, "plus_annual": 14990, "monthly": 3990, "annual": 19990}
        objects, sessions = {}, {}
        failed = set()
        provider_subscriptions = {}
        pix_session = {}
        second_email = "checkout-isolated@example.com"
        fixture.accounts.register(second_email, fixture.PASSWORD)
        second_token = fixture.accounts.login(second_email, fixture.PASSWORD)
        second_owner = fixture.accounts.account_for(second_token)
        second_headers = {"Authorization": f"Bearer {second_token}"}
        with commercial.transaction() as db:
            db.execute(text("DELETE FROM rate_windows"))
            previous = db.execute(text("SELECT id FROM commercial_prices WHERE market='BR' AND enabled=1")).scalars().all()
            for plan, amount in prices.items():
                price = "price_avail" + plan.replace("_", "")
                commercial.put_price(db, owner, "BR", plan, "BRL", amount, price)
                objects[price] = {"active": True, "livemode": False, "unit_amount": amount, "currency": "brl",
                                  "product": "prod_avail", "recurring": {"interval_count": 1,
                                  "interval": "year" if "annual" in plan else "month"}}
        self.addCleanup(self.restore, owner, previous, list(objects))

        self.addCleanup(self.restore, second_owner, [], [])

        def send(path, data=None, idempotency=None, *, api_version=None):
            if path.startswith("/subscriptions/"):
                return provider_subscriptions[path.split("/")[-1]]
            if path.startswith("/checkout/sessions/cs_test_ReversePix"):
                if path.endswith("/expire"):
                    pix_session["status"] = "expired"
                return pix_session.copy()
            if path.startswith("/prices/"):
                return objects[path.split("/")[-1]]
            if path.startswith("/coupons/"):
                return {"id": "fixtureCoupon", "livemode": False, "valid": True, "amount_off": 1000,
                        "currency": "brl", "duration": "repeating", "duration_in_months": 3,
                        "applies_to": {"products": ["prod_avail"]}}
            if path == "/customers":
                return {"id": f"cus_avail{data['metadata[planet_account]']}"}
            if path.startswith("/checkout/sessions?"):
                return {"data": [dict(session, url=f"https://checkout.stripe.com/custom/hosted-{sid}#fragment")
                                 for sid, session in sessions.items()]}
            if path.startswith("/checkout/sessions/"):
                session = sessions[path.split("/")[3]]
                if path.endswith("/expire"):
                    self.assertEqual(session["status"], "open")
                    session["status"] = "expired"
                return session.copy()
            self.assertEqual(path, "/checkout/sessions")
            self.assertEqual(data.get("payment_method_types[0]"), "card")
            self.assertNotIn("payment_method_types[1]", data)
            self.assertEqual(data["wallet_options[link][display]"], "never")
            self.assertEqual(api_version, "2025-04-30.basil")
            price = objects[data["line_items[0][price]"]]
            self.assertEqual(data.get("discounts[0][coupon]"), "fixtureCoupon" if price["unit_amount"] == 3990 else None)
            if price["unit_amount"] in failed:
                raise stripe_billing.StripeAPIError(400)
            identifier = f"cs_test_fixture{len(sessions)}"
            sessions[identifier] = {"id": identifier, "customer": data["customer"], "status": "open", "payment_method_types": ["card"],
                                    "metadata": {"planet_link_display": data["metadata[planet_link_display]"]}}
            return {"id": identifier, "url": f"https://checkout.stripe.com/custom/hosted-{identifier}#fragment"}

        config = {
            "PLANET_STRIPE_MODE": "test",
            "PLANET_DEPLOYMENT": "staging",
            "PLANET_STRIPE_KEY": "sk_test_fixture",
            "PLANET_STRIPE_WEBHOOK_SECRET": "whsec_fixture",
            "PLANET_STRIPE_PREMIUM_INTRO_COUPON": "fixtureCoupon",
            "PLANET_STRIPE_TEST_KEY": " ",
            "PLANET_STRIPE_TEST_WEBHOOK_SECRET": "",
            "PLANET_STRIPE_TEST_PREMIUM_INTRO_COUPON": "",
        }
        real_send = stripe_billing.send
        with patch.dict(os.environ, config), patch.object(stripe_billing, "send", side_effect=send):
            page = api.get("/assinatura", headers=headers)
            for locale in fixture.LANGUAGES:
                localized = api.get("/assinatura?market=BR", headers={**headers, "Accept-Language": locale}).text
                messages = fixture.catalog(locale)
                self.assertEqual(localized.count(messages["commercial.pay_card"] + "</button>"), 4)
                self.assertIn(messages["commercial.cycle.monthly"], localized)
                self.assertIn(messages["commercial.cycle.annual"], localized)
                self.assertEqual(localized.count('data-plan-tier="'), 3)
                self.assertIn(messages["commercial.card_current"], localized)
            self.assertEqual(page.text.count('action="/assinatura/checkout"'), 4)
            plans = api.get("/api/assinatura", headers=headers).json()["prices"]
            self.assertEqual({entry["plan"] for entry in plans}, set(prices))
            for plan in ("free", *prices):
                with self.subTest(public_offer=plan):
                    browser = TestClient(fixture.app, base_url="https://testserver")
                    browser.headers["Accept-Language"] = "pt-BR"
                    link = f"/assinatura/escolher?plano={plan}"
                    public = browser.get("/")
                    self.assertIn(f'href="{link}"', public.text)
                    response = browser.get(link, follow_redirects=False)
                    self.assertEqual(response.headers["location"], "/conta/cadastro")
                    self.assertEqual(browser.cookies.get(commercial.OFFER_COOKIE), plan if plan != "free" else None)
                    sign_in = browser.post("/conta/entrar", data={"email": email, "password": fixture.PASSWORD},
                                           follow_redirects=False)
                    self.assertEqual(sign_in.status_code, 303, sign_in.text)
                    self.assertEqual(sign_in.headers["location"], commercial.offer_destination(plan))
                    self.assertIsNone(browser.cookies.get(commercial.OFFER_COOKIE))
                    next_page = browser.get(sign_in.headers["location"])
                    if plan == "free":
                        self.assertIn('id="upload-form"', next_page.text)
                        self.assertIn('id="camera-btn"', next_page.text)
                    else:
                        price_id = next(item["id"] for item in plans if item["plan"] == plan)
                        self.assertEqual(next_page.text.count('action="/assinatura/checkout"'), 1)
                        self.assertIn(f'name="price" value="{price_id}"', next_page.text)
                        self.assertEqual('name="accept_intro"' in next_page.text, plan == "monthly")
                    self.assertFalse(sessions, "Opening the confirmation must never create a Stripe session")
            live_disabled = {
                "PLANET_STRIPE_MODE": "live",
                "PLANET_DEPLOYMENT": "production",
                "RAILWAY_ENVIRONMENT_NAME": "production",
                "PLANET_STRIPE_LIVE_ENABLED": "0",
                "PLANET_STRIPE_LIVE_KEY": "sk_live_fixture",
                "PLANET_STRIPE_LIVE_WEBHOOK_SECRET": "whsec_live_fixture",
                "PLANET_STRIPE_LIVE_PREMIUM_INTRO_COUPON": "fixtureCoupon",
            }
            with patch.dict(os.environ, live_disabled), patch.object(stripe_billing, "send", real_send), patch.object(
                stripe_billing.CLIENT, "open"
            ) as upstream:
                page = api.get("/assinatura", headers=headers)
                self.assertEqual(page.status_code, 200)
                # Each unavailable offer explains why and offers a next step, never a dead button.
                self.assertEqual(page.text.count('id="plan-unavailable-'), 4)
                self.assertNotIn(" disabled", page.text)
                self.assertEqual(page.text.count('href="/suporte" aria-describedby="plan-unavailable-'), 4)
                self.assertNotIn('action="/assinatura/checkout"', page.text)
                for offer in plans:
                    response = api.post("/assinatura/checkout", headers=headers, follow_redirects=False,
                                        data={"price": offer["id"], "accept_intro": True})
                    self.assertEqual(response.status_code, 503)
                upstream.assert_not_called()
                self.assertIsNone(api.get("/api/assinatura", headers=headers).json()["checkout_pending"])
            failed.add(3990)
            premium = next(entry for entry in plans if entry["premium_intro"])
            denied = api.post("/assinatura/checkout", headers=headers, follow_redirects=False,
                              data={"price": premium["id"], "accept_intro": True})
            self.assertEqual(denied.status_code, 503)
            self.assertIsNone(api.get("/api/assinatura", headers=headers).json()["checkout_pending"])
            failed.clear()
            for entry in plans:
                response = api.post("/assinatura/checkout", headers=headers, follow_redirects=False,
                                    data={"price": entry["id"], "accept_intro": entry["premium_intro"]})
                self.assertEqual(response.status_code, 303, response.text)
                self.assertTrue(response.headers["location"].startswith("https://checkout.stripe.com/"))
            current = sessions["cs_test_fixture3"]
            self.assertEqual(api.post("/assinatura/checkout/retomar", headers=headers,
                                      follow_redirects=False).status_code, 303)
            with commercial.transaction() as db:
                # Legacy rows only have a URL; use the Stripe customer-scoped lookup.
                db.execute(text("UPDATE checkout_pending SET session_id=NULL WHERE account_id=:id"), {"id": owner})
            self.assertEqual(api.post("/assinatura/checkout/cancelar", headers=second_headers,
                                      follow_redirects=False).headers["location"], "/assinatura")
            self.assertEqual(current["status"], "open")
            self.assertEqual(api.post("/assinatura/checkout/cancelar", headers=headers,
                                      follow_redirects=False).headers["location"], "/assinatura")
            self.assertEqual(current["status"], "expired")
            first_session = sessions["cs_test_fixture0"]
            self.assertEqual(first_session["status"], "expired")
            self.assertIsNone(api.get("/api/assinatura", headers=second_headers).json()["checkout_pending"])
            premium = next(entry for entry in plans if entry["premium_intro"])
            second = api.post("/assinatura/checkout", headers=second_headers, follow_redirects=False,
                              data={"price": premium["id"], "accept_intro": True})
            self.assertEqual(second.status_code, 303)
            second_id = second.headers["location"].rsplit("/hosted-", 1)[-1].split("#")[0]
            self.assertNotEqual(sessions[second_id]["customer"], first_session["customer"])
            self.assertEqual(api.get("/api/assinatura", headers=second_headers).json()["checkout_pending"]["price_id"], premium["id"])
            self.assertEqual(sessions["cs_test_fixture3"]["status"], "expired")
            resumed = api.post("/assinatura/checkout", headers=second_headers, follow_redirects=False,
                               data={"price": premium["id"], "accept_intro": True})
            self.assertEqual(resumed.headers["location"], second.headers["location"])
            alternative = next(entry for entry in plans if not entry["premium_intro"])
            second_customer = sessions[second_id]["customer"]
            sessions[second_id]["customer"] = first_session["customer"]
            mismatch = api.post("/assinatura/checkout", headers=second_headers, follow_redirects=False,
                                data={"price": alternative["id"]})
            self.assertEqual(mismatch.status_code, 409)
            self.assertEqual(sessions[second_id]["status"], "open")
            sessions[second_id].update(customer=second_customer, status="complete")
            response = api.post("/assinatura/checkout", headers=second_headers, follow_redirects=False,
                                data={"price": alternative["id"]})
            self.assertEqual(response.status_code, 409)
            self.assertEqual(len(sessions), 5)
            # Successful Stripe payment with a delayed webhook and expired local reservation.
            from time import time
            with commercial.transaction() as db:
                db.execute(text("UPDATE checkout_pending SET expires=:expires WHERE account_id=:owner"),
                           {"expires": int(time()) - 1, "owner": second_owner})
            sessions[second_id]["subscription"] = "sub_checkoutDelayed"
            with commercial.transaction() as db:
                remote_price_id = db.execute(text("SELECT stripe_price FROM commercial_prices WHERE id=:id"),
                                             {"id": premium["id"]}).scalar_one()
            provider_subscriptions["sub_checkoutDelayed"] = {
                "id": "sub_checkoutDelayed", "livemode": False, "customer": second_customer, "status": "active",
                "items": {"data": [{"quantity": 1, "current_period_end": int(time()) + 3600,
                                    "price": {**objects[remote_price_id], "id": remote_price_id}}]},
            }
            response = api.post("/assinatura/checkout", headers=second_headers, follow_redirects=False,
                                data={"price": alternative["id"]})
            self.assertEqual(response.status_code, 409)
            self.assertEqual(len(sessions), 5)
            self.assertEqual(api.get("/api/assinatura", headers=second_headers).json()["usage"]["tier"], "premium")
            legacy = api.post("/assinatura/checkout", headers=headers, follow_redirects=False,
                              data={"price": alternative["id"]})
            self.assertEqual(legacy.status_code, 303)
            legacy_session = sessions["cs_test_fixture5"]
            legacy_session["metadata"].clear()
            renewed = api.post("/assinatura/checkout", headers=headers, follow_redirects=False,
                               data={"price": alternative["id"]})
            self.assertEqual(renewed.status_code, 303)
            self.assertNotEqual(renewed.headers["location"], legacy.headers["location"])
            self.assertEqual(legacy_session["status"], "expired")
            self.assertEqual(sessions["cs_test_fixture6"]["payment_method_types"], ["card"])
            sessions["cs_test_fixture6"]["payment_method_types"].append("link")
            resume = api.post("/assinatura/checkout/retomar", headers=headers, follow_redirects=False)
            self.assertEqual(resume.headers["location"], "/assinatura")
            self.assertEqual(sessions["cs_test_fixture6"]["status"], "expired")
            pix_session.update(id="cs_test_ReversePix", mode="payment", status="open", customer=first_session["customer"],
                               metadata={"planet_pix": "reverse-pix-fixture"}, livemode=False, currency="brl",
                               amount_total=1990, payment_status="unpaid")
            with commercial.transaction() as db:
                db.execute(text("""INSERT INTO pix_orders
                    (id,account_id,plan,amount,locale,created,next_check,session_id,customer)
                    VALUES ('reverse-pix-fixture',:owner,'plus_monthly',1990,'pt-BR',:now,:now,:session,:customer)"""),
                           {"owner": owner, "now": int(time()), "session": pix_session["id"], "customer": pix_session["customer"]})
            response = api.post("/assinatura/checkout", headers=headers, follow_redirects=False,
                                data={"price": alternative["id"]})
            self.assertEqual(response.status_code, 303)
            self.assertEqual(pix_session["status"], "expired")
            self.assertEqual(sessions["cs_test_fixture7"]["payment_method_types"], ["card"])

            with patch.dict(os.environ, {"PLANET_STRIPE_TEST_KEY": "sk_live_fixture"}):
                page = api.get("/assinatura", headers=headers)
                self.assertNotIn('action="/assinatura/checkout"', page.text)
                self.assertIn(fixture.catalog("pt-BR")["commercial.checkout_reason.stripe_unavailable"], page.text)

    @staticmethod
    def restore(owner, previous, stripe_prices):
        with commercial.transaction() as db:
            db.execute(text("DELETE FROM checkout_pending WHERE account_id=:id"), {"id": owner})
            db.execute(text("DELETE FROM pix_orders WHERE id='reverse-pix-fixture' AND account_id=:id"), {"id": owner})
            for price in stripe_prices:
                db.execute(text("DELETE FROM commercial_prices WHERE stripe_price=:price"), {"price": price})
            for price in previous:
                db.execute(text("UPDATE commercial_prices SET enabled=1 WHERE id=:id"), {"id": price})
