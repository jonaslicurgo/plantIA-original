"""Entrance notice for advertising cookies: the three paths (accept, refuse, no answer), 12 languages."""
from html import unescape
import json
import re
import time
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from test_ads_pixel import Base, LOCALES
from plantia import ads_pixel
from plantia.database import get_engine
from plantia.i18n import LANGUAGES, catalog

PIXEL_SCRIPT = "/static/js/ads-pixel.js"
PUBLIC = ("/", "/inicio", "/conta/entrar", "/conta/cadastro", "/conta/recuperar", "/privacidade",
          "/termos", "/instalar", "/suporte", "/preferencias-privacidade", "/experimentar")
PRIVATE = ("/", "/assinatura", "/plantas", "/minha-conta", "/jardim")


class ThreePaths(Base):
    meta = True
    meta_token = "meta-test-token"

    def visit(self):
        page = self.client.get("/conta/cadastro?fbclid=ClickFromMetaAd01")
        account, _ = self.signup()
        self.client.get("/conta/verificar?conta=nova")
        return page, account

    def checkout_and_purchase(self, account):
        from plantia.services import stripe_billing
        with get_engine().begin() as db:
            db.execute(text("UPDATE accounts SET email_verified=1 WHERE id=:id"), {"id": account})
        with unittest.mock.patch.object(stripe_billing, "checkout", return_value="https://pay.example/session"):
            self.client.post("/assinatura/checkout", data={"price": "1"}, follow_redirects=False)
        with get_engine().begin() as db:
            db.execute(text("""INSERT INTO card_invoices(invoice_id,account_id,subscription,event_id,amount,currency,paid_at)
                VALUES (:i,:o,'sub_c','evt_c',1990,'BRL',:t)"""),
                       {"i": f"in_consent{account}", "o": account, "t": int(time.time())})
        ads_pixel.sweep_payments()

    def names(self):
        return [event["event_name"] for event in self.meta_events()]

    def test_accepted_loads_the_pixel_and_sends_the_events(self):
        self.assertEqual(self.choose("accept").status_code, 303)
        page, account = self.visit()
        self.assertIn(PIXEL_SCRIPT, page.text)
        self.assertIn(f'data-meta="{ads_pixel.META_PIXEL_ID}"', page.text)  # the script sends PageView
        self.checkout_and_purchase(account)
        self.assertEqual(self.names(), ["CompleteRegistration", "InitiateCheckout", "Purchase"])

    def _nothing_leaves(self):
        page, account = self.visit()
        self.assertNotIn(PIXEL_SCRIPT, page.text)
        self.assertNotIn(ads_pixel.META_PIXEL_ID, page.text)
        self.checkout_and_purchase(account)
        self.assertEqual(self.meta_events(), [])
        self.assertEqual(self.posted, [])

    def test_refused_sends_nothing(self):
        self.choose("reject")
        self._nothing_leaves()

    def test_no_answer_sends_nothing(self):
        self._nothing_leaves()

    def test_campaign_measurement_does_not_depend_on_the_answer(self):
        self.choose("reject")
        self.client.post("/conta/cadastro?utm_source=meta&utm_campaign=frio",
                         data={"email": f"r-{time.time_ns()}@example.com", "password": fixture.PASSWORD},
                         follow_redirects=False)
        with get_engine().connect() as db:
            self.assertEqual(db.execute(text("""SELECT campaign FROM account_origin
                ORDER BY account_id DESC LIMIT 1""")).scalar(), "frio")


class Notice(Base):
    meta = True

    def test_twelve_languages_public_and_signed_in_pages(self):
        signed = TestClient(fixture.app, base_url="https://testserver", headers=fixture.ORIGIN)
        self.signup(signed)
        for lang in LANGUAGES:
            messages = catalog(lang)
            self.assertNotEqual(messages["consent.text"], "consent.text")
            for client, paths in ((self.client, PUBLIC), (signed, PRIVATE)):
                client.cookies.set("planet_language", lang)
                for path in paths:
                    page = client.get(path)
                    body = unescape(page.text)
                    with self.subTest(lang=lang, path=path):
                        self.assertEqual(body.count('class="consent"'), 1)
                        self.assertIn(messages["consent.text"], body)
                        self.assertNotIn(PIXEL_SCRIPT, body)
                        if lang == "ar":
                            self.assertIn('dir="rtl"', body)

    def test_admin_and_disabled_pixel_show_no_notice(self):
        from unittest.mock import patch
        with patch.dict("os.environ", {"PLANET_META_PIXEL": "", "PLANET_TIKTOK_PIXEL": ""}):
            self.assertNotIn('class="consent"', self.client.get("/conta/cadastro").text)
        admin = TestClient(fixture.app, base_url="https://admin.testserver")
        self.assertNotIn('class="consent"', admin.get("/admin/entrar").text)

    def test_choice_cookie_is_the_one_the_sales_page_reads(self):
        with unittest.mock.patch.dict("os.environ", {"PLANET_ADS_COOKIE_DOMAIN": "testserver"}):
            cookies = self.choose("reject").headers.get_list("set-cookie")
        chosen = [c for c in cookies if c.startswith("planet_ads_consent=0.v2.") and "Domain=testserver" in c]
        self.assertEqual(len(chosen), 1, cookies)
        self.assertRegex(chosen[0], r"^planet_ads_consent=0\.v2\.\d{8};")
        self.assertNotIn("HttpOnly", chosen[0])

    def test_the_choice_can_be_changed_in_the_preferences(self):
        self.choose("reject")
        self.assertNotIn('class="consent"', self.client.get("/conta/cadastro").text)
        self.assertIn('action="/publicidade"', self.client.get("/preferencias-privacidade").text)
        self.choose("accept")
        self.assertIn(PIXEL_SCRIPT, self.client.get("/conta/cadastro").text)

    def test_policy_mentions_the_notice_in_twelve_languages(self):
        files = sorted((LOCALES / "legal").glob("*.json"))
        for path in files:
            sections = json.loads(path.read_text(encoding="utf-8"))["privacy"]["sections"]
            for title, body in sections:
                if "Meta" in title or "TikTok" in title:
                    self.assertIsNone(re.search("nada é pedido|nothing is asked", body), path.name)
        english = json.loads((LOCALES / "legal" / "en.json").read_text(encoding="utf-8"))["privacy"]["sections"]
        meta = next(body for title, body in english if "Meta" in title)
        self.assertIn("notice shown on your first visit", meta)
        self.assertIn("the first completed identification", meta)


if __name__ == "__main__":
    unittest.main()
