"""Advertising pixel: off by default, separate consent, official id only, no duplicate events."""
import json
import os
import re
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from plantia import accounts, ads_pixel
from plantia.database import get_engine

OFFICIAL = "DCJ72KBC77U59480G8R0"
KEYS = ("ads.title", "ads.notice", "ads.accept", "ads.reject",
        "ads.status.accepted", "ads.status.refused", "ads.status.undecided", "ads.revoke_note")
SCREENS = ("/conta/cadastro", "/conta/entrar", "/instalar", "/assinatura")
LOCALES = Path(__file__).resolve().parents[1] / "plantia" / "locales"
VENDOR = re.compile(r"\b(tiktok|meta|facebook|google|pixel|stripe|railway)\b", re.I)


class Base(unittest.TestCase):
    on = True
    token = ""

    def setUp(self):
        env = {"PLANET_TIKTOK_PIXEL": "1" if self.on else "", "PLANET_TIKTOK_EVENTS_TOKEN": self.token,
               "PLANET_TIKTOK_TEST_EVENT_CODE": ""}
        self.posted = []
        for item in (patch.dict(os.environ, env), patch.object(accounts, "send_verification"),
                     patch.object(accounts, "send_email"),
                     patch.object(ads_pixel, "_post", side_effect=self.posted.append),
                     patch.object(ads_pixel, "_background", side_effect=lambda f, *a, **k: f(*a, **k))):
            item.start()
            self.addCleanup(item.stop)
        with get_engine().begin() as db:
            for table in ("rate_windows", "ads_consent", "ads_events_sent"):
                db.execute(text(f"DELETE FROM {table}"))
        self.client = TestClient(fixture.app, base_url="https://testserver")
        self.client.headers.update(fixture.ORIGIN)

    def choose(self, choice, client=None, next_path="/conta/cadastro"):
        return (client or self.client).post("/publicidade", data={"choice": choice, "next": next_path},
                                            follow_redirects=False)

    def signup(self, client=None, query=""):
        email = f"ads-{time.time_ns()}@example.com"
        data = {"email": email, "password": fixture.PASSWORD}
        r = (client or self.client).post("/conta/cadastro" + (f"?{query}" if query else ""), data=data,
                                         follow_redirects=False)
        self.assertEqual(r.status_code, 303, r.text)
        self.last = r
        with get_engine().connect() as db:
            return db.execute(text("SELECT id FROM accounts WHERE email=:e"), {"e": email}).scalar(), email

    def events(self):
        return [item["data"][0] for item in self.posted]


class Disabled(Base):
    on = False

    def test_off_changes_nothing(self):
        for path in ("/", "/conta/cadastro", "/privacidade"):
            page = self.client.get(path)
            self.assertNotIn("ads-pixel.js", page.text)
            self.assertNotIn('action="/publicidade"', page.text)
            self.assertNotIn("planet_ads", page.headers.get("set-cookie", ""))
        self.assertNotIn('action="/publicidade"', self.client.get("/preferencias-privacidade").text)
        self.assertEqual(self.choose("accept").status_code, 404)
        self.signup()
        self.assertEqual(self.posted, [])


class Consent(Base):
    def test_no_consent_ui_on_sign_up_login_install_or_checkout(self):
        for lang in ("pt-BR", "en", "ar", "ja"):
            messages = json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))
            for path in SCREENS:
                page = self.client.get(f"{path}?lang={lang}&ttclid=ArrivedFromTheAd01")
                for marker in ('action="/publicidade"', 'name="publicidade"', 'type="checkbox" name="publicidade',
                               "medicao-aviso", messages["ads.notice"][:40], messages["ads.accept"] + "</button>"):
                    self.assertNotIn(marker, page.text, (lang, path, marker))
                self.assertNotIn("ads-pixel.js", page.text, path)
                self.assertNotIn(OFFICIAL, page.text, path)
                self.assertNotIn("planet_ttclid", page.headers.get("set-cookie", ""), path)
        self.assertIn('href="/preferencias-privacidade"', self.client.get("/conta/cadastro").text)

    def test_sign_up_alone_is_never_consent(self):
        self.signup()
        self.assertNotIn("planet_ads_consent", self.last.headers.get("set-cookie", ""))
        self.assertNotIn("ads-pixel.js", self.client.get("/conta/verificar?conta=nova").text)

    def test_accepting_in_the_privacy_preferences_is_the_consent(self):
        page = self.client.get("/preferencias-privacidade?lang=pt-BR")
        self.assertIn('action="/publicidade"', page.text)
        self.assertIn("ainda não escolheu", page.text)
        r = self.client.post("/publicidade", data={"choice": "accept"}, follow_redirects=False)
        self.assertEqual(r.headers["location"], "/preferencias-privacidade")
        self.assertIn("planet_ads_consent=1.v1.", r.headers.get("set-cookie", ""))
        self.assertIn("ads-pixel.js", self.client.get("/conta/cadastro").text)
        self.assertIn("Você aceitou", self.client.get("/preferencias-privacidade?lang=pt-BR").text)

    def test_refuse_never_loads_pixel(self):
        self.assertEqual(self.choose("reject").status_code, 303)
        page = self.client.get("/conta/cadastro")
        self.assertNotIn("ads-pixel.js", page.text)
        self.assertNotIn('action="/publicidade"', page.text)
        self.assertIn('href="/preferencias-privacidade"', page.text)  # revocation stays one click away

    def test_accept_loads_only_the_official_pixel(self):
        self.choose("accept")
        page = self.client.get("/conta/cadastro")
        self.assertIn(f'src="/static/js/ads-pixel.js" data-pixel="{OFFICIAL}"', page.text)
        ids = set(re.findall(r'data-pixel="([A-Z0-9]+)"', page.text))
        self.assertEqual(ids, {OFFICIAL})

    def test_unsafe_next_goes_home(self):
        r = self.choose("accept", next_path="https://evil.example/")
        self.assertEqual(r.headers["location"], "/")

    def test_admin_site_untouched(self):
        self.assertFalse(ads_pixel.context(type("R", (), {"state": type("S", (), {"admin_site": True})()})()))

    def test_only_one_pixel_id_in_code(self):
        root = Path(__file__).resolve().parents[1]
        found = set()
        for path in list((root / "plantia").rglob("*.py")) + list((root / "plantia" / "static" / "js").glob("*.js")) \
                + list((root / "pagina-vendas" / "site").glob("*.js")):
            found |= set(re.findall(r"\b[A-Z0-9]{20}\b", path.read_text(encoding="utf-8", errors="ignore")))
        self.assertEqual({i for i in found if i.startswith("D") and any(c.isdigit() for c in i)}, {OFFICIAL})


class Texts(unittest.TestCase):
    def test_twelve_languages_and_no_vendor_names(self):
        files = sorted(LOCALES.glob("*.json"))
        self.assertEqual(len(files), 12)
        for path in files:
            data = json.loads(path.read_text(encoding="utf-8"))
            for key in KEYS:
                self.assertTrue(data.get(key), f"{path.name} {key}")
                self.assertIsNone(VENDOR.search(data[key]), f"{path.name} {key}")


class ServerEvents(Base):
    token = "test-token"

    def test_registration_browser_and_server_share_event_id(self):
        self.choose("accept")
        account, email = self.signup()
        sent = self.events()
        self.assertEqual([e["event"] for e in sent], ["CompleteRegistration"])
        self.assertEqual(sent[0]["event_id"], f"reg-{account}")
        self.assertEqual(sent[0]["user"]["email"], ads_pixel._sha(email))
        self.assertNotIn(email, json.dumps(self.posted))
        self.assertEqual(self.posted[0]["event_source_id"], OFFICIAL)
        page = self.client.get("/conta/verificar?conta=nova")
        self.assertIn(f"reg-{account}", page.text)
        self.assertIn("planet_ads_event", page.headers.get("set-cookie", ""))  # one-shot cookie cleared

    def test_no_consent_no_server_event(self):
        self.signup()
        self.choose("reject")
        self.signup()
        self.assertEqual(self.posted, [])

    def test_refusing_in_the_preferences_while_signed_in_unlinks_the_account(self):
        self.choose("accept")
        account, _ = self.signup()
        with get_engine().connect() as db:
            self.assertTrue(ads_pixel.account_consented(db, account))
        r = self.choose("reject")
        self.assertIn("planet_ads_consent=0.v1.", r.headers.get("set-cookie", ""))
        self.assertIn('_ttp=""', r.headers.get("set-cookie", ""))
        self.assertTrue(any(c.startswith('_ttp=""') and "Domain=testserver" in c for c in r.headers.get_list("set-cookie")))
        with get_engine().connect() as db:
            self.assertFalse(ads_pixel.account_consented(db, account))

    def test_same_event_id_is_sent_once(self):
        self.assertTrue(ads_pixel.send("CompleteRegistration", "reg-99999", None))
        self.assertFalse(ads_pixel.send("CompleteRegistration", "reg-99999", None))
        self.assertEqual(len(self.posted), 1)

    def test_no_token_no_server_call(self):
        with patch.dict(os.environ, {"PLANET_TIKTOK_EVENTS_TOKEN": ""}):
            self.assertFalse(ads_pixel.send("CompleteRegistration", "reg-88888", None))
        self.assertEqual(self.posted, [])

    def test_failure_never_breaks_and_purchase_can_retry(self):
        with patch.object(ads_pixel, "_post", side_effect=OSError):
            self.assertFalse(ads_pixel.send("CompletePayment", "pay-in-1", None, release_on_failure=True))
        self.assertTrue(ads_pixel.send("CompletePayment", "pay-in-1", None, release_on_failure=True))

    def test_purchase_sweep_only_consented_once_each(self):
        self.choose("accept")
        yes, _ = self.signup()
        self.posted.clear()
        no, _ = self.signup(TestClient(fixture.app, base_url="https://testserver", headers=fixture.ORIGIN))
        now = int(time.time())
        with get_engine().begin() as db:
            for invoice, owner in (("in_adsYes", yes), ("in_adsNo", no)):
                db.execute(text("""INSERT INTO card_invoices(invoice_id,account_id,subscription,event_id,amount,currency,paid_at)
                    VALUES (:i,:o,'sub_x','evt_x',1990,'BRL',:t)"""), {"i": invoice, "o": owner, "t": now})
        self.assertEqual(ads_pixel.sweep_payments(), 1)
        self.assertEqual(ads_pixel.sweep_payments(), 0)
        (event,) = self.events()
        self.assertEqual((event["event"], event["event_id"]), ("CompletePayment", "pay-in-adsYes"))
        self.assertEqual(event["properties"], {"currency": "BRL", "value": 19.9, "content_type": "product"})

    def test_revoking_unlinks_account(self):
        self.choose("accept")
        account, _ = self.signup()
        with get_engine().connect() as db:
            self.assertTrue(ads_pixel.account_consented(db, account))
        ads_pixel.withdraw(account)
        with get_engine().connect() as db:
            self.assertFalse(ads_pixel.account_consented(db, account))


if __name__ == "__main__":
    unittest.main()


class GoogleSignup(Base):
    token = "test-token"

    def setUp(self):
        super().setUp()
        import test_google_login
        config = patch.dict("os.environ", test_google_login.CONFIG)
        config.start()
        self.addCleanup(config.stop)
        self.helper = test_google_login.GoogleLogin(methodName="run")
        self.helper.api = self.client

    def google(self, subject, email):
        state, nonce = self.helper.open_google()
        return self.helper.callback(state, nonce, subject, email)

    def test_new_google_account_counts_once_returning_does_not(self):
        self.choose("accept")
        subject, email = f"ads-g-{time.time_ns()}", f"ads-g-{time.time_ns()}@example.com"
        self.assertEqual(self.google(subject, email).status_code, 303)
        sent = self.events()
        self.assertEqual([e["event"] for e in sent], ["CompleteRegistration"])
        with get_engine().connect() as db:
            account = db.execute(text("SELECT id FROM accounts WHERE email=:e"), {"e": email}).scalar()
        self.assertEqual(sent[0]["event_id"], f"reg-{account}")
        self.assertEqual(self.google(subject, email).status_code, 303)  # signing in again is not a sign-up
        self.assertEqual(len(self.posted), 1)

    def test_google_signup_without_consent_sends_nothing(self):
        self.assertEqual(self.google(f"ads-n-{time.time_ns()}", f"ads-n-{time.time_ns()}@example.com").status_code, 303)
        self.assertEqual(self.posted, [])


class PrivacyPolicy(unittest.TestCase):
    def test_privacy_names_tiktok_in_twelve_languages(self):
        legal = LOCALES / "legal"
        files = sorted(legal.glob("*.json"))
        self.assertEqual(len(files), 12)
        for path in files:
            sections = json.loads(path.read_text(encoding="utf-8"))["privacy"]["sections"]
            found = [body for title, body in sections if "TikTok" in title]
            self.assertEqual(len(found), 1, path.name)
            for needle in ("TikTok", "SHA-256", "180", "30"):
                self.assertIn(needle, found[0], path.name)


class CrossDomain(Base):
    """Sales page and app share one choice through the parent domain; ad ids survive the jump."""
    token = "test-token"

    def setUp(self):
        super().setUp()
        domain = patch.dict(os.environ, {"PLANET_ADS_COOKIE_DOMAIN": "testserver"})
        domain.start()
        self.addCleanup(domain.stop)

    def test_choice_is_written_on_the_parent_domain_and_readable_by_the_sales_page(self):
        cookie = self.choose("accept").headers.get_list("set-cookie")
        shared = [c for c in cookie if c.startswith("planet_ads_consent=1.v1.")]
        self.assertEqual(len(shared), 1)
        self.assertIn("Domain=testserver", shared[0])
        self.assertNotIn("HttpOnly", shared[0])

    def test_other_hosts_keep_a_host_only_cookie(self):
        with patch.dict(os.environ, {"PLANET_ADS_COOKIE_DOMAIN": "meuqi.ia.br"}):
            cookie = self.choose("accept").headers.get("set-cookie", "")
        self.assertNotIn("Domain=", cookie.split("planet_ads_consent=")[1].split(",")[0])

    def test_choice_already_made_is_honoured(self):
        self.client.cookies.set("planet_ads_consent", "1.v1.20261219")
        page = self.client.get("/conta/cadastro")
        self.assertIn("ads-pixel.js", page.text)
        self.assertNotIn('action="/publicidade"', page.text)

    def test_click_and_browser_ids_from_the_sales_page_reach_server_events(self):
        self.client.cookies.set("planet_ads_consent", "1.v1.20261219")
        self.client.get("/conta/cadastro?ttclid=ClickFromSalesPage1&ttp=TtpFromSalesPage01")
        account, _ = self.signup()
        (event,) = self.events()
        self.assertEqual((event["user"]["ttclid"], event["user"]["ttp"]), ("ClickFromSalesPage1", "TtpFromSalesPage01"))
        self.assertEqual(event["event_id"], f"reg-{account}")

    def test_ids_are_not_kept_without_consent(self):
        page = self.client.get("/conta/cadastro?ttclid=ClickFromSalesPage1&ttp=TtpFromSalesPage01")
        self.assertNotIn("planet_ttclid", page.headers.get("set-cookie", ""))
        self.assertNotIn("planet_ttp", page.headers.get("set-cookie", ""))


class ClickBeforeChoice(Base):
    token = "test-token"

    def test_click_id_rides_in_the_address_and_is_never_stored_without_consent(self):
        r = self.client.get("/assinatura/escolher?plano=free&ttclid=ArrivedBeforeChoice1&ttp=TtpBeforeChoice01",
                            follow_redirects=False)
        self.assertEqual(r.headers["location"], "/conta/cadastro?ttclid=ArrivedBeforeChoice1&ttp=TtpBeforeChoice01")
        self.assertNotIn("planet_ttclid", r.headers.get("set-cookie", ""))
        page = self.client.get(r.headers["location"])
        self.assertNotIn("planet_ttclid", page.headers.get("set-cookie", ""))
        self.signup()
        self.assertEqual(self.posted, [])

    def test_with_valid_consent_the_click_id_reaches_the_sign_up_event(self):
        self.choose("accept")
        r = self.client.get("/assinatura/escolher?plano=free&ttclid=ArrivedAfterChoice01&ttp=TtpAfterChoice001",
                            follow_redirects=False)
        self.assertIn("planet_ttclid=ArrivedAfterChoice01", r.headers.get("set-cookie", ""))
        self.signup()
        (event,) = self.events()
        self.assertEqual((event["user"]["ttclid"], event["user"]["ttp"]), ("ArrivedAfterChoice01", "TtpAfterChoice001"))

    def test_refusing_keeps_nothing(self):
        r = self.client.post("/publicidade", data={"choice": "reject", "ttclid": "ArrivedBeforeChoice1"},
                             follow_redirects=False)
        self.assertNotIn("planet_ttclid=ArrivedBeforeChoice1", r.headers.get("set-cookie", ""))

    def test_malformed_ids_are_dropped(self):
        r = self.client.get("/assinatura/escolher?plano=free&ttclid=<script>&ttp=x", follow_redirects=False)
        self.assertEqual(r.headers["location"], "/conta/cadastro")
