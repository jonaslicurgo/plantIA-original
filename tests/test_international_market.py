"""International market in USD: detection, offers, checkout, catalog sync and finance."""

import unittest
from time import time
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from plantia import commercial, markets
from plantia.api import owner as owner_api
from plantia.services import stripe_billing


class FakeRequest:
    def __init__(self, cookies=None, language=None):
        self.cookies = cookies or {}
        self.headers = {"accept-language": language} if language else {}


class Detection(unittest.TestCase):
    def test_time_zone_wins_over_language_and_choice_wins_over_both(self):
        self.assertEqual(markets.for_request(FakeRequest({"planet_tz": "America/Sao_Paulo"}, "en-US")), "BR")
        self.assertEqual(markets.for_request(FakeRequest({"planet_tz": "America/Manaus"}, "ja")), "BR")
        self.assertEqual(markets.for_request(FakeRequest({"planet_tz": "Europe/Lisbon"}, "pt-BR")), "INTL")
        self.assertEqual(markets.for_request(FakeRequest({}, "pt-BR,pt;q=0.9")), "BR")
        self.assertEqual(markets.for_request(FakeRequest({}, "pt-PT")), "INTL")
        self.assertEqual(markets.for_request(FakeRequest({}, "en-US,en;q=0.8")), "INTL")
        self.assertEqual(markets.for_request(FakeRequest()), "BR")
        self.assertEqual(markets.for_request(FakeRequest({"planet_market": "INTL", "planet_tz": "America/Sao_Paulo"})), "INTL")
        self.assertEqual(markets.for_request(FakeRequest({"planet_market": "XX", "planet_tz": "Asia/Tokyo"})), "INTL")
        self.assertIsNone(markets.from_zone("../../etc"))


class InternationalOffers(unittest.TestCase):
    def setUp(self):
        self.email = f"intl-{time_ns()}@example.com"
        fixture.accounts.register(self.email, fixture.PASSWORD)
        token = fixture.accounts.login(self.email, fixture.PASSWORD)
        self.owner = fixture.accounts.account_for(token)
        self.headers = {"Authorization": f"Bearer {token}"}
        self.api = TestClient(fixture.app, base_url="https://testserver")
        with commercial.transaction() as db:
            db.execute(text("DELETE FROM rate_windows"))
            db.execute(text("UPDATE accounts SET email_verified=1 WHERE id=:id"), {"id": self.owner})
            self.rows = {r["plan"]: r for r in db.execute(text(
                "SELECT * FROM commercial_prices WHERE market='INTL' AND enabled=1")).mappings()}
            for plan, row in self.rows.items():
                db.execute(text("UPDATE commercial_prices SET stripe_price=:p WHERE id=:id"),
                           {"p": "price_intl" + plan.replace("_", ""), "id": row["id"]})
        self.addCleanup(self.unmap)

    def unmap(self):
        with commercial.transaction() as db:
            for row in self.rows.values():
                db.execute(text("UPDATE commercial_prices SET stripe_price=NULL WHERE id=:id"), {"id": row["id"]})
            db.execute(text("DELETE FROM stripe_catalog"))
            db.execute(text("DELETE FROM checkout_pending WHERE account_id=:id"), {"id": self.owner})

    def test_usd_catalog_and_promotion(self):
        self.assertEqual({p: r["amount"] for p, r in self.rows.items()},
                         {"plus_monthly": 499, "plus_annual": 3999, "monthly": 999, "annual": 7999})
        self.assertTrue(all(r["currency"] == "USD" for r in self.rows.values()))
        monthly = self.rows["monthly"]
        self.assertTrue(stripe_billing.premium_intro(monthly))
        self.assertEqual(stripe_billing.intro_discount(monthly), 200)
        self.assertTrue(stripe_billing.new_checkout_price(monthly))
        self.assertFalse(stripe_billing.new_checkout_price(dict(monthly, amount=1299)))

    def test_page_shows_dollars_card_only_and_never_pix(self):
        with commercial.transaction() as db:
            db.execute(text("INSERT INTO stripe_catalog VALUES ('coupon:INTL','planet-intl-premium-intro-v1')"))
        with patch.object(stripe_billing, "ready", return_value=True), \
             patch.dict("os.environ", {"PLANET_PIX_ENABLED": "1"}):
            data = self.api.get("/api/assinatura?market=INTL", headers=self.headers).json()
            page = self.api.get("/assinatura?market=INTL", headers={**self.headers, "Accept-Language": "pt-BR"})
        self.assertEqual(data["market"], "INTL")
        self.assertEqual({p["currency"] for p in data["prices"]}, {"USD"})
        self.assertTrue(all(p["payment_methods"] == ["card"] for p in data["prices"]))
        self.assertFalse(any(p["pix_checkout"] for p in data["prices"]))
        monthly = next(p for p in data["prices"] if p["plan"] == "monthly")
        self.assertEqual((monthly["intro_amount"], monthly["amount"]), (799, 999))
        self.assertIn("US$ 7.99", page.text)
        self.assertIn("US$ 9.99", page.text)
        self.assertNotIn('action="/assinatura/pix"', page.text)
        self.assertEqual(page.cookies.get("planet_market") or self.api.cookies.get("planet_market"), "INTL")

    def test_checkout_uses_usd_price_coupon_and_adaptive_pricing(self):
        monthly = self.rows["monthly"]
        provider_price = dict(id="price_intlmonthly", unit_amount=999, currency="usd", active=True,
                              product="prod_intlPremium", recurring={"interval": "month", "interval_count": 1})
        coupon = dict(id="planet-intl-premium-intro-v1", valid=True, livemode=False, amount_off=200, currency="usd",
                      duration="repeating", duration_in_months=3, max_redemptions=None, redeem_by=None,
                      applies_to={"products": ["prod_intlPremium"]})
        sessions = []

        def send(path, data=None, idempotency=None, **_):
            if path == "/prices/price_intlmonthly":
                return provider_price
            if path.startswith("/coupons/planet-intl-premium-intro-v1?"):
                return coupon
            if path == "/checkout/sessions":
                sessions.append(data)
                return {"id": "cs_test_intl", "url": "https://checkout.stripe.com/c/pay/cs_test_intl"}
            if path == "/customers":
                return {"id": "cus_intlFixture"}
            raise AssertionError(path)

        with commercial.transaction() as db:
            db.execute(text("INSERT INTO stripe_catalog VALUES ('coupon:INTL','planet-intl-premium-intro-v1')"))
        with patch.object(stripe_billing, "ready", return_value=True), \
             patch.object(stripe_billing, "send", side_effect=send), \
             patch.dict("os.environ", {"PLANET_PUBLIC_ORIGIN": "https://testserver"}):
            refused = self.api.post("/assinatura/checkout", headers=self.headers, follow_redirects=False,
                                    data={"price": monthly["id"]})
            self.assertEqual(refused.status_code, 409)
            response = self.api.post("/assinatura/checkout", headers=self.headers, follow_redirects=False,
                                     data={"price": monthly["id"], "accept_intro": "true"})
        self.assertEqual(response.status_code, 303, response.text)
        params = sessions[-1]
        self.assertEqual(params["line_items[0][price]"], "price_intlmonthly")
        self.assertEqual(params["discounts[0][coupon]"], "planet-intl-premium-intro-v1")
        self.assertEqual(params["subscription_data[metadata][planet_offer]"], "intl-premium-monthly-799x3-999-v1")
        self.assertEqual(params["adaptive_pricing[enabled]"], "true")
        self.assertEqual(params["payment_method_types[0]"], "card")
        self.assertEqual(params["metadata[planet_market]"], "INTL")

    def test_brazilian_subscriber_keeps_brazil_even_with_international_choice(self):
        with commercial.transaction() as db:
            commercial.apply_subscription(db, commercial.SubscriptionSnapshot(
                provider="stripe", external_id="sub_brKeep" + str(self.owner), account_id=self.owner, plan="plus_monthly",
                status="active", period_end=int(time()) + 86400, cancel_pending=False, currency="BRL", amount=1990,
                market="BR", checked_at=time_ns()))
        self.api.cookies.set("planet_market", "INTL")
        data = self.api.get("/api/assinatura", headers=self.headers).json()
        self.assertEqual(data["market"], "BR")

    def test_market_switch_is_public_and_remembered(self):
        visitor = TestClient(fixture.app, base_url="https://testserver")
        response = visitor.get("/mercado/INTL", follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/inicio#planos")
        self.assertIn("planet_market=INTL", response.headers["set-cookie"])
        home = visitor.get("/inicio")
        self.assertIn('data-currency="USD"', home.text)
        self.assertNotIn("Pix ·", home.text)
        refused = visitor.get("/mercado/XX", follow_redirects=False)
        self.assertNotEqual(refused.status_code, 200)
        self.assertNotIn("planet_market", refused.headers.get("set-cookie", ""))


class CatalogSync(unittest.TestCase):
    def test_creates_verifies_and_maps_missing_prices_then_the_coupon(self):
        created, coupons = [], []
        with commercial.transaction() as db:
            rows = db.execute(text("SELECT * FROM commercial_prices WHERE market='INTL' AND enabled=1")).mappings().all()
        self.assertTrue(all(r["stripe_price"] is None for r in rows))

        def send(path, data=None, idempotency=None, **_):
            if path == "/prices" and data:
                created.append((data, idempotency))
                return {"id": f"price_sync{len(created)}", "active": True, "livemode": False, "unit_amount": data["unit_amount"],
                        "currency": data["currency"], "product": "prod_sync" + data["metadata[planet_plan]"],
                        "recurring": {"interval": data["recurring[interval]"], "interval_count": 1}}
            if path.startswith("/prices/price_sync"):
                return {"product": "prod_syncmonthly"}
            if path.startswith("/coupons/planet-intl-premium-intro-v1?"):
                if not coupons:
                    raise stripe_billing.StripeAPIError(404)
                return dict(id="planet-intl-premium-intro-v1", valid=True, livemode=False, amount_off=200, currency="usd",
                            duration="repeating", duration_in_months=3, max_redemptions=None, redeem_by=None,
                            applies_to={"products": ["prod_syncmonthly"]})
            if path == "/coupons":
                coupons.append(data)
                return {"id": data["id"]}
            raise AssertionError(path)

        def restore():
            with commercial.transaction() as db:
                db.execute(text("UPDATE commercial_prices SET stripe_price=NULL WHERE stripe_price LIKE 'price_sync%'"))
                db.execute(text("DELETE FROM stripe_catalog"))
        self.addCleanup(restore)
        with patch.object(stripe_billing, "ready", return_value=True), \
             patch.object(stripe_billing, "send", side_effect=send):
            with patch.dict("os.environ", {"PLANET_STRIPE_CATALOG_SYNC": "1"}):
                stripe_billing._next_sync = 0
                stripe_billing.sync_catalog_tick()
            stripe_billing.sync_catalog(market="INTL")  # idempotent: nothing left to create
        self.assertEqual(len(created), 4)
        by_plan = {d["metadata[planet_plan]"]: d for d, _ in created}
        self.assertEqual({p: (d["unit_amount"], d["currency"], d["recurring[interval]"]) for p, d in by_plan.items()},
                         {"plus_monthly": (499, "usd", "month"), "plus_annual": (3999, "usd", "year"),
                          "monthly": (999, "usd", "month"), "annual": (7999, "usd", "year")})
        self.assertEqual(len({key for _, key in created}), 4)
        self.assertEqual(coupons[0]["amount_off"], 200)
        self.assertEqual(coupons[0]["currency"], "usd")
        self.assertEqual(coupons[0]["duration_in_months"], 3)
        self.assertEqual(coupons[0]["applies_to[products][0]"], "prod_syncmonthly")
        with commercial.transaction() as db:
            mapped = db.execute(text("""SELECT count(*) FROM commercial_prices WHERE market='INTL' AND enabled=1
                AND stripe_price LIKE 'price_sync%'""")).scalar()
            brazil = db.execute(text("SELECT count(*) FROM commercial_prices WHERE market='BR' AND stripe_price LIKE 'price_sync%'")).scalar()
        self.assertEqual((mapped, brazil), (4, 0))
        self.assertEqual(stripe_billing.premium_intro_coupon("INTL"), "planet-intl-premium-intro-v1")


class Finance(unittest.TestCase):
    def test_dollars_are_never_added_to_reais(self):
        now = int(time())
        with commercial.transaction() as db:
            db.execute(text("""INSERT INTO card_invoices VALUES ('in_usdFinance',NULL,'sub_x','evt_usdFinance',799,'USD',:t),
                ('in_brlFinance',NULL,'sub_y','evt_brlFinance',1990,'BRL',:t)"""), {"t": now})
        self.addCleanup(self.cleanup)
        with fixture.get_engine().connect() as db:
            before = owner_api.finance(db, now - 10, now + 10)
        self.assertEqual(before["gross_real"] % 1990, 0)
        self.assertIn(("USD", 799), before["foreign"])
        self.assertNotIn(799, (before["gross"], before["gross_real"]))
        chart = owner_api.series([r for r in before["payments"] if r["currency"] == "BRL"], "dia")
        self.assertEqual(sum(v for _, v in chart) % 1990, 0)

    def test_finance_chart_never_adds_dollars(self):
        import inspect
        source = inspect.getsource(owner_api.financial)
        self.assertIn('r["currency"] == "BRL"', source)

    def cleanup(self):
        with commercial.transaction() as db:
            db.execute(text("DELETE FROM card_invoices WHERE invoice_id IN ('in_usdFinance','in_brlFinance')"))


def time_ns():
    from time import time_ns as clock
    return clock()


if __name__ == "__main__":
    unittest.main()
