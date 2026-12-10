"""New customer: free sign-up from the public header, and a chosen plan kept through sign-up and confirmation."""

import unittest
from html import unescape
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from plantia import commercial

SIGNUP = 'href="/assinatura/escolher?plano=free"'


class NewCustomerJourney(unittest.TestCase):
    def setUp(self):
        with fixture.get_engine().begin() as db:
            db.execute(text("DELETE FROM rate_windows"))
        config = patch.dict("os.environ", {"PLANET_REQUIRE_VERIFIED_EMAIL": "1"})
        config.start()
        self.addCleanup(config.stop)

    def test_create_free_account_button_in_every_language(self):
        client = TestClient(fixture.app, base_url="https://testserver")
        for locale in fixture.LANGUAGES:
            messages = fixture.catalog(locale)
            headers = {"Accept-Language": locale}
            with self.subTest(locale=locale):
                home = client.get("/", headers=headers).text
                header = home.split("</header>")[0]
                self.assertIn(f'class="landing-link landing-signup" {SIGNUP}>{messages["landing.signup_free"]}', unescape(header))
                self.assertIn('href="/conta/entrar"', header)
                # The free plan card invites to the same free sign-up.
                plans = home.split('data-plan-tier="free"')[1].split("</article>")[0]
                self.assertIn(f'{SIGNUP}>{messages["landing.signup_free"]}', unescape(plans))
                for path in ("/instalar", "/privacidade", "/conta/entrar"):
                    self.assertIn(f'nav-signup" {SIGNUP}>', client.get(path, headers=headers).text)
                signup = client.get("/conta/cadastro", headers=headers).text
                self.assertNotIn("nav-signup", signup)
                self.assertIn(messages["auth.signup_free_note"], unescape(signup))
                for field in ("card", "cartao", "cpf", "phone"):
                    self.assertNotIn(f'name="{field}', signup)
                self.assertEqual(client.get("/assinatura/escolher?plano=free", follow_redirects=False).headers["location"],
                                 "/conta/cadastro")

    def test_chosen_plan_survives_signup_and_email_confirmation(self):
        for index, plan in enumerate(commercial.PAID):
            with self.subTest(plan=plan), patch("plantia.accounts.send_verification") as sender:
                browser = TestClient(fixture.app, base_url="https://testserver")
                browser.headers.update({**fixture.ORIGIN, "Accept-Language": "pt-BR"})
                chosen = browser.get(f"/assinatura/escolher?plano={plan}", follow_redirects=False)
                self.assertEqual(chosen.headers["location"], "/conta/cadastro")
                page = unescape(browser.get("/conta/cadastro").text)
                self.assertIn(fixture.catalog("pt-BR")["commercial.plan." + plan], page)
                self.assertNotIn(fixture.catalog("pt-BR")["auth.signup_free_note"], page)
                email = f"journey-{index}@example.com"
                signed = browser.post("/conta/cadastro", data={"email": email, "password": fixture.PASSWORD},
                                      follow_redirects=False)
                self.assertEqual(signed.headers["location"], "/conta/verificar?conta=nova&enviado=1")
                self.assertEqual(browser.cookies.get(commercial.OFFER_COOKIE), plan)
                code = sender.call_args.args[1]
                verified = browser.post("/conta/verificar", follow_redirects=False,
                                        data={"email": email, "password": fixture.PASSWORD, "token": code})
                self.assertEqual(verified.status_code, 303)
                self.assertEqual(verified.headers["location"], f"/assinatura?plano={plan}&aviso=email_confirmado#planos")
                self.assertIsNone(browser.cookies.get(commercial.OFFER_COOKIE))
                self.assertEqual(browser.get(verified.headers["location"]).status_code, 200)

    def test_chosen_plan_reaches_card_and_pix_checkout_after_confirmation(self):
        """Monthly and annual, card and Pix: the real purchase gate, Stripe replaced by a recorder."""
        amounts = {"plus_monthly": 1990, "plus_annual": 14990, "monthly": 3990, "annual": 19990}
        fixture.accounts.register("journey-operator@example.com", fixture.PASSWORD)
        actor = fixture.accounts.account_for(fixture.accounts.login("journey-operator@example.com", fixture.PASSWORD))
        with commercial.transaction() as db:
            previous = db.execute(text("SELECT id FROM commercial_prices WHERE market='BR' AND enabled=1")).scalars().all()
            for plan, amount in amounts.items():
                commercial.put_price(db, actor, "BR", plan, "BRL", amount, "price_journey" + plan.replace("_", ""))
            ids = {plan: db.execute(text("SELECT id FROM commercial_prices WHERE stripe_price=:p"),
                                    {"p": "price_journey" + plan.replace("_", "")}).scalar() for plan in amounts}

        def restore():
            with commercial.transaction() as db:
                db.execute(text("DELETE FROM commercial_prices WHERE stripe_price LIKE 'price_journey%'"))
                for price in previous:
                    db.execute(text("UPDATE commercial_prices SET enabled=1 WHERE id=:id"), {"id": price})
        self.addCleanup(restore)
        calls = []
        card = lambda owner, price, intro=False: calls.append(("card", owner, price)) or f"https://checkout.stripe.com/c/pay/cs_test_card{price}"
        pix_checkout = lambda owner, price, locale: calls.append(("pix", owner, price)) or f"https://checkout.stripe.com/c/pay/cs_test_pix{price}"
        from plantia.services import pix, stripe_billing
        with patch.object(stripe_billing, "checkout", side_effect=card), patch.object(pix, "checkout", side_effect=pix_checkout), \
                patch("plantia.accounts.send_verification") as sender:
            for index, plan in enumerate(amounts):
                with self.subTest(plan=plan):
                    browser = TestClient(fixture.app, base_url="https://testserver")
                    browser.headers.update(fixture.ORIGIN)
                    browser.get(f"/assinatura/escolher?plano={plan}")
                    email = f"journey-pay-{index}@example.com"
                    browser.post("/conta/cadastro", data={"email": email, "password": fixture.PASSWORD})
                    # Before confirming the email, paying leads to the code, never to Stripe.
                    blocked = browser.post("/assinatura/checkout", data={"price": ids[plan]}, follow_redirects=False)
                    self.assertEqual(blocked.headers["location"], "/conta/verificar?motivo=compra")
                    self.assertEqual(calls, [])
                    verified = browser.post("/conta/verificar", follow_redirects=False, data={
                        "email": email, "password": fixture.PASSWORD, "token": sender.call_args.args[1]})
                    self.assertTrue(verified.headers["location"].startswith(f"/assinatura?plano={plan}&"))
                    owner = fixture.accounts.account_for(browser.cookies.get("planet_session"))
                    for method, path in (("card", "/assinatura/checkout"), ("pix", "/assinatura/pix")):
                        response = browser.post(path, data={"price": ids[plan]}, follow_redirects=False)
                        self.assertEqual(response.status_code, 303)
                        self.assertTrue(response.headers["location"].startswith("https://checkout.stripe.com/c/pay/cs_test_"))
                        self.assertEqual(calls.pop(), (method, owner, ids[plan]))

    def test_free_signup_needs_no_card_and_opens_the_app(self):
        with patch("plantia.accounts.send_verification"):
            browser = TestClient(fixture.app, base_url="https://testserver")
            browser.headers.update(fixture.ORIGIN)
            browser.get("/assinatura/escolher?plano=free")
            signed = browser.post("/conta/cadastro", data={"email": "journey-free@example.com", "password": fixture.PASSWORD},
                                  follow_redirects=False)
            self.assertEqual(signed.status_code, 303)
            self.assertIsNone(browser.cookies.get(commercial.OFFER_COOKIE))
            home = browser.get("/").text
            self.assertIn('id="camera-btn"', home)
            self.assertNotIn("nav-signup", home)


if __name__ == "__main__":
    unittest.main()
