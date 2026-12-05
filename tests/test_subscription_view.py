"""Commercial presentation contract for the active offer and its payment method."""

from time import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from plantia import commercial
from plantia.services import stripe_billing as stripe


class SubscriptionView(unittest.TestCase):
    def test_commercial_offer_matrix(self):
        api = TestClient(fixture.app, base_url="https://testserver")
        fixtures = {"plus_monthly": 1990, "plus_annual": 14990, "monthly": 3990, "annual": 19990}
        mapped_ids = []
        with commercial.transaction() as db:
            previous = db.execute(text("SELECT id FROM commercial_prices WHERE market='BR' AND enabled=1")).scalars().all()
            for plan, amount in fixtures.items():
                price = "price_view" + plan.replace("_", "")
                commercial.put_price(db, 0, "BR", plan, "BRL", amount, price)
                mapped_ids.append(price)
        self.addCleanup(self.restore, previous, mapped_ids)

        cases = [
            ("free", None, "none"),
            ("plus_monthly", "stripe", "active"),
            ("plus_annual", "stripe", "active"),
            ("plus_monthly", "stripe_pix", "active"),
            ("plus_annual", "stripe_pix", "active"),
            ("plus_monthly", "stripe", "cancel_pending"),
            ("plus_monthly", "stripe_pix", "expired"),
            ("plus_monthly", "stripe", "incomplete"),
        ]
        config = {"PLANET_DEPLOYMENT": "staging", "PLANET_STRIPE_MODE": "test", "RAILWAY_ENVIRONMENT_NAME": "staging",
                  "PLANET_STRIPE_TEST_KEY": "sk_test_fixture", "PLANET_STRIPE_TEST_WEBHOOK_SECRET": "whsec_fixture",
                  "PLANET_STRIPE_TEST_PREMIUM_INTRO_COUPON": "fixtureCoupon"}
        with patch.dict("os.environ", config), patch.object(stripe, "send") as provider:
            for index, (plan, method, status) in enumerate(cases):
                with self.subTest(plan=plan, method=method, status=status):
                    email = f"commercial-view-{index}@example.com"
                    fixture.accounts.register(email, fixture.PASSWORD)
                    token = fixture.accounts.login(email, fixture.PASSWORD)
                    owner = fixture.accounts.account_for(token)
                    headers = {"Authorization": f"Bearer {token}", "Accept-Language": "pt-BR"}
                    if method:
                        with commercial.transaction() as db:
                            commercial.apply_subscription(db, commercial.SubscriptionSnapshot(
                                provider=method, external_id=f"fixture_view_{index}", account_id=owner,
                                plan=plan, status="incomplete" if status == "incomplete" else "active",
                                period_end=int(time()) + (-30 if status == "expired" else 6400),
                                cancel_pending=status == "cancel_pending", currency="BRL", market="BR",
                                amount=fixtures[plan], checked_at=1,
                            ))
                    data = api.get("/api/assinatura", headers=headers).json()
                    body = api.get("/assinatura", headers=headers).text
                    active = status in {"active", "cancel_pending"}
                    self.assertEqual(data["usage"]["plan"], plan if active else "free")
                    self.assertEqual([p["plan"] for p in data["prices"] if p["is_current"]], [plan] if active else [])
                    self.assertEqual('href="/assinatura/escolher?plano=free"' in body, not active)
                    premium = next(p for p in data["prices"] if p["plan"] == "monthly")
                    available = not active and status != "incomplete"
                    self.assertEqual(premium["show_intro"], available)
                    self.assertEqual(premium["pix_checkout"], available)
                    self.assertEqual((premium["amount"], premium["intro_amount"]), (3990, 2990))
                    self.assertEqual(any(p["can_change"] for p in data["prices"]), status == "active" and method in {"stripe", "stripe_pix"})
                    self.assertEqual('action="/assinatura/renovacao"' in body, active and method == "stripe")
                    if method == "stripe_pix" and active:
                        term = "annual" if plan.endswith("annual") else "monthly"
                        self.assertIn(fixture.catalog("pt-BR")["pix.prepaid." + term], body)
                        self.assertNotIn(fixture.catalog("pt-BR")["commercial.terms_auto_renewal"], body)
                    if available:
                        with patch.dict("os.environ", {"PLANET_STRIPE_TEST_PREMIUM_INTRO_COUPON": "",
                                                     "PLANET_STRIPE_PREMIUM_INTRO_COUPON": ""}):
                            offers = api.get("/api/assinatura", headers=headers).json()["prices"]
                            premium = next(p for p in offers if p["plan"] == "monthly")
                            self.assertEqual(premium["checkout_issue"], "intro_coupon_missing")
                            self.assertFalse(premium["show_intro"])
                            self.assertTrue(premium["pix_checkout"])
            provider.assert_not_called()

    @staticmethod
    def restore(previous, mapped_ids):
        with commercial.transaction() as db:
            for price in mapped_ids:
                db.execute(text("DELETE FROM commercial_prices WHERE stripe_price=:price"), {"price": price})
            for price in previous:
                db.execute(text("UPDATE commercial_prices SET enabled=1 WHERE id=:id"), {"id": price})
