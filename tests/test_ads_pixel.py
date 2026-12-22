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
    meta = False        # Meta pixel flag
    meta_token = ""     # Conversions API token

    def setUp(self):
        env = {"PLANET_TIKTOK_PIXEL": "1" if self.on else "", "PLANET_TIKTOK_EVENTS_TOKEN": self.token,
               "PLANET_TIKTOK_TEST_EVENT_CODE": "", "PLANET_META_PIXEL": "1" if self.meta else "",
               "PLANET_META_CAPI_TOKEN": self.meta_token, "PLANET_META_TEST_EVENT_CODE": ""}
        self.posted = []
        self.meta_posted = []
        for item in (patch.dict(os.environ, env), patch.object(accounts, "send_verification"),
                     patch.object(accounts, "send_email"),
                     patch.object(ads_pixel, "_post", side_effect=self.posted.append),
                     patch.object(ads_pixel, "_post_meta", side_effect=self.meta_posted.append),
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

    def meta_events(self):
        return [item["data"][0] for item in self.meta_posted]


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
    def test_no_banner_and_only_an_unchecked_optional_box_on_sign_up(self):
        for lang in ("pt-BR", "en", "ar", "ja"):
            messages = json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))
            for path in SCREENS:
                page = self.client.get(f"{path}?lang={lang}&ttclid=ArrivedFromTheAd01")
                for marker in ('action="/publicidade"', "medicao-aviso", messages["ads.notice"][:40],
                               messages["ads.accept"] + "</button>"):
                    self.assertNotIn(marker, page.text, (lang, path, marker))
                self.assertNotIn("ads-pixel.js", page.text, path)
                self.assertNotIn(OFFICIAL, page.text, path)
                self.assertNotIn("planet_ttclid", page.headers.get("set-cookie", ""), path)
                box = re.findall(r'<input type="checkbox" name="publicidade"[^>]*>', page.text)
                if path == "/conta/cadastro":
                    self.assertEqual(len(box), 1, (lang, path))
                    self.assertNotIn("checked", box[0])  # optional and unchecked by default
                    self.assertIn(messages["ads.signup_optin"][:30], page.text)
                    self.assertIn('name="ttclid" value="ArrivedFromTheAd01"', page.text)  # rides with the form only
                else:
                    self.assertEqual(box, [], (lang, path))
        self.assertIn('href="/preferencias-privacidade"', self.client.get("/conta/cadastro").text)

    def test_box_left_unchecked_is_not_consent(self):
        email = f"ads-{time.time_ns()}@example.com"
        r = self.client.post("/conta/cadastro", data={"email": email, "password": fixture.PASSWORD,
                                                      "publicidade_campo": "1", "ttclid": "ArrivedFromTheAd01"},
                             follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertNotIn("planet_ads_consent", r.headers.get("set-cookie", ""))
        self.assertNotIn("planet_ttclid", r.headers.get("set-cookie", ""))
        self.assertEqual(self.posted, [])

    def test_ticking_the_box_is_consent_and_counts_the_sign_up_once(self):
        email = f"ads-{time.time_ns()}@example.com"
        r = self.client.post("/conta/cadastro", data={"email": email, "password": fixture.PASSWORD, "publicidade": "1",
                                                      "publicidade_campo": "1", "ttclid": "ArrivedFromTheAd01"},
                             follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertIn("planet_ads_consent=1.v2.", r.headers.get("set-cookie", ""))
        self.assertIn("planet_ads_event=reg-", r.headers.get("set-cookie", ""))  # browser event, same id as the server's
        page = self.client.get("/conta/verificar?conta=nova").text
        self.assertIn("ads-pixel.js", page)
        self.assertIn("CompleteRegistration", page)

    def test_unticking_after_accepting_withdraws(self):
        self.choose("accept")
        email = f"ads-{time.time_ns()}@example.com"
        r = self.client.post("/conta/cadastro", data={"email": email, "password": fixture.PASSWORD,
                                                      "publicidade_campo": "1"}, follow_redirects=False)
        self.assertIn("planet_ads_consent=0.v2.", r.headers.get("set-cookie", ""))
        self.assertEqual(self.posted, [])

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
        self.assertIn("planet_ads_consent=1.v2.", r.headers.get("set-cookie", ""))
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
        self.assertIn("planet_ads_consent=0.v2.", r.headers.get("set-cookie", ""))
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

    def test_box_ticked_before_google_counts_the_new_account(self):
        state, nonce = self.helper.open_google(params={"publicidade": "1", "ttclid": "ArrivedFromTheAd01"})
        self.assertTrue(self.client.cookies.get("planet_ads_google", "").startswith('"1~ArrivedFromTheAd01')
                        or self.client.cookies.get("planet_ads_google", "").startswith("1~ArrivedFromTheAd01"))
        subject, email = f"ads-g-{time.time_ns()}", f"ads-g-{time.time_ns()}@example.com"
        self.assertEqual(self.helper.callback(state, nonce, subject, email).status_code, 303)
        self.assertTrue(self.client.cookies.get("planet_ads_consent", "").startswith("1.v2."))
        self.assertEqual([e["event"] for e in self.events()], ["CompleteRegistration"])
        self.assertIsNone(self.client.cookies.get("planet_ads_google"))  # one-shot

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
        shared = [c for c in cookie if c.startswith("planet_ads_consent=1.v2.")]
        self.assertEqual(len(shared), 1)
        self.assertIn("Domain=testserver", shared[0])
        self.assertNotIn("HttpOnly", shared[0])

    def test_other_hosts_keep_a_host_only_cookie(self):
        with patch.dict(os.environ, {"PLANET_ADS_COOKIE_DOMAIN": "meuqi.ia.br"}):
            cookie = self.choose("accept").headers.get("set-cookie", "")
        self.assertNotIn("Domain=", cookie.split("planet_ads_consent=")[1].split(",")[0])

    def test_choice_already_made_is_honoured(self):
        self.client.cookies.set("planet_ads_consent", "1.v2.20261219")
        page = self.client.get("/conta/cadastro")
        self.assertIn("ads-pixel.js", page.text)
        self.assertNotIn('action="/publicidade"', page.text)

    def test_click_and_browser_ids_from_the_sales_page_reach_server_events(self):
        self.client.cookies.set("planet_ads_consent", "1.v2.20261219")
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


META = "1466684915624965"
REAL_POST_META = ads_pixel._post_meta
JS = Path(__file__).resolve().parents[1] / "plantia" / "static" / "js" / "ads-pixel.js"
SALES = Path(__file__).resolve().parents[1] / "pagina-vendas" / "site"


def paid_invoice(owner, invoice, amount=1990, currency="BRL"):
    with get_engine().begin() as db:
        db.execute(text("""INSERT INTO card_invoices(invoice_id,account_id,subscription,event_id,amount,currency,paid_at)
            VALUES (:i,:o,'sub_x','evt_x',:a,:c,:t)"""), {"i": invoice, "o": owner, "a": amount, "c": currency, "t": int(time.time())})


class MetaOff(Base):
    """TikTok alone on: the page has no trace of Meta (flags off = page identical)."""
    token = "test-token"

    def test_no_meta_in_page_or_events(self):
        self.choose("accept")
        page = self.client.get("/conta/cadastro")
        self.assertIn(f'src="/static/js/ads-pixel.js" data-pixel="{OFFICIAL}" data-events=', page.text)
        self.assertNotIn("data-meta", page.text)
        self.assertNotIn(META, page.text)
        self.signup()
        self.assertEqual(self.meta_posted, [])
        self.assertEqual(len(self.posted), 1)

    def test_meta_ids_in_the_address_are_ignored(self):
        self.choose("accept")
        r = self.client.get("/assinatura/escolher?plano=free&fbclid=ClickFromMetaAd01", follow_redirects=False)
        self.assertNotIn("fbclid", r.headers["location"])
        self.assertNotIn("planet_fbclid", r.headers.get("set-cookie", ""))


class MetaConsent(Base):
    on = False
    meta = True

    def test_nothing_before_acceptance(self):
        for path in ("/", "/conta/cadastro", "/assinatura", "/privacidade"):
            page = self.client.get(path)
            self.assertNotIn("ads-pixel.js", page.text, path)
            self.assertNotIn(META, page.text, path)
            self.assertNotIn("facebook", page.text.lower().replace("facebook e instagram", ""), path) if path != "/privacidade" else None
        self.assertNotIn("planet_fbclid", self.client.get("/conta/cadastro?fbclid=ClickFromMetaAd01").headers.get("set-cookie", ""))
        self.signup()
        self.assertEqual((self.posted, self.meta_posted), ([], []))

    def test_old_v1_choice_counts_as_not_chosen(self):
        self.client.cookies.set("planet_ads_consent", "1.v1.20261219")
        self.assertNotIn("ads-pixel.js", self.client.get("/conta/cadastro").text)
        self.assertIn("ainda não escolheu", self.client.get("/preferencias-privacidade?lang=pt-BR").text)

    def test_refusing_loads_nothing(self):
        self.choose("reject")
        self.assertNotIn("ads-pixel.js", self.client.get("/conta/cadastro").text)

    def test_accepting_loads_only_the_meta_pixel_on_the_plans_page_too(self):
        self.choose("accept")
        for path in ("/conta/cadastro", "/assinatura"):
            page = self.client.get(path)
            self.assertIn(f'src="/static/js/ads-pixel.js" data-meta="{META}" data-events=', page.text, path)
            self.assertNotIn("data-pixel=", page.text, path)
            self.assertNotIn("<noscript><img", page.text, path)

    def test_script_never_sends_purchase_and_has_no_noscript_pixel(self):
        code = JS.read_text(encoding="utf-8")
        self.assertNotRegex(code, r"track\(\s*[\"'](Purchase|CompletePayment)")
        self.assertNotIn("<noscript", code)
        self.assertIn('"autoConfig", false', code)
        for name in ("PageView", "ViewContent", "InitiateCheckout"):
            self.assertIn(name, code)

    def test_pixel_id_is_fixed_and_valid(self):
        self.assertEqual(ads_pixel.META_PIXEL_ID, META)
        self.assertRegex(META, r"^\d{15,16}$")
        self.assertIn(META, ads_pixel.META_ENDPOINT)
        root = Path(__file__).resolve().parents[1]
        found = set()
        for path in list((root / "plantia").rglob("*.py")) + list((root / "pagina-vendas" / "site").glob("*.js")):
            found |= set(re.findall(r"\b\d{15,16}\b", path.read_text(encoding="utf-8", errors="ignore")))
        self.assertTrue(found <= {META}, found)

    def test_refusing_erases_meta_cookies_on_host_and_shared_domain(self):
        with patch.dict(os.environ, {"PLANET_ADS_COOKIE_DOMAIN": "testserver"}):
            self.choose("accept")
            self.client.get("/conta/cadastro?fbclid=ClickFromMetaAd01")
            r = self.choose("reject")
        cookies = r.headers.get_list("set-cookie")
        for name in ("_fbp", "_fbc", "planet_fbclid", "planet_fbp"):
            self.assertTrue(any(c.startswith(f'{name}=""') for c in cookies), name)
        for name in ("_fbp", "_fbc"):
            self.assertTrue(any(c.startswith(f'{name}=""') and "Domain=testserver" in c for c in cookies), name)

    def test_refusing_unlinks_the_account(self):
        self.choose("accept")
        account, _ = self.signup()
        with get_engine().connect() as db:
            self.assertTrue(ads_pixel.account_consented(db, account))
        self.choose("reject")
        with get_engine().connect() as db:
            self.assertFalse(ads_pixel.account_consented(db, account))

    @unittest.skipUnless((Path(__file__).resolve().parents[1] / "pagina-vendas/site/config.js").exists(),
                         "branch without the sales page (staging)")
    def test_sales_page_config_is_off_and_reads_the_same_v2_choice(self):
        config = (SALES / "config.js").read_text(encoding="utf-8")
        self.assertRegex(config, r'meta:\s*\{\s*id:\s*"1466684915624965",\s*enabled:\s*false\s*\}')
        ads = (SALES / "ads.js").read_text(encoding="utf-8")
        self.assertIn('VERSION = "v2"', ads)
        self.assertNotIn("<noscript", ads)
        self.assertNotIn("facebook.com/tr", ads)
        self.assertIn("autoConfig", ads)
        self.assertNotRegex(ads, r"fbq\(\s*[\"']track[\"']\s*,\s*[\"'](Purchase|InitiateCheckout|CompleteRegistration)")


class MetaServer(Base):
    on = False
    meta = True
    meta_token = "meta-secret-token-123"

    def setUp(self):
        super().setUp()
        self.fbp, self.fbc = "fb.1.1700000000000.1234567890", "fb.1.1700000000000.AbCdEfGhIjKl"

    def test_registration_same_event_id_in_browser_and_server_and_hashed_payload(self):
        self.choose("accept")
        self.client.cookies.set("_fbp", self.fbp)
        self.client.cookies.set("_fbc", self.fbc)
        account, email = self.signup()
        (event,) = self.meta_events()
        self.assertEqual((event["event_name"], event["event_id"], event["action_source"]),
                         ("CompleteRegistration", f"reg-{account}", "website"))
        user = event["user_data"]
        self.assertEqual(user["em"], [ads_pixel._sha(email)])
        self.assertEqual(user["external_id"], [ads_pixel._sha(str(account))])
        self.assertEqual((user["fbp"], user["fbc"]), (self.fbp, self.fbc))
        self.assertTrue(event["event_source_url"].startswith("https://testserver/conta/cadastro"))
        self.assertIn("client_user_agent", user)
        body = json.dumps(self.meta_posted)
        self.assertNotIn(email, body)
        self.assertNotIn(self.meta_token, body)  # the token is added only at the HTTP call
        page = self.client.get("/conta/verificar?conta=nova")
        self.assertIn(f"reg-{account}", page.text)  # the browser fires the same id through ads-pixel.js
        self.assertEqual(self.posted, [])           # TikTok is off: nothing for it

    def test_checkout_event_same_id_as_the_browser_cookie(self):
        self.assertTrue(ads_pixel.emit("checkout", "chk-abc123def456", None, fbp=self.fbp, fbc=self.fbc,
                                       agent="UA", url="https://testserver/assinatura") == 1)
        (event,) = self.meta_events()
        self.assertEqual((event["event_name"], event["event_id"]), ("InitiateCheckout", "chk-abc123def456"))

    def test_fbc_is_built_from_the_click_id_and_fbp_travels_with_the_address(self):
        self.choose("accept")
        r = self.client.get("/assinatura/escolher?plano=free&fbclid=ClickFromMetaAd01&fbp=" + self.fbp, follow_redirects=False)
        self.assertEqual(r.headers["location"], "/conta/cadastro")  # with consent: kept in cookies, not in the address
        self.assertIn("planet_fbclid=ClickFromMetaAd01", r.headers.get("set-cookie", ""))
        self.assertIn("planet_fbp=", r.headers.get("set-cookie", ""))
        self.signup()
        (event,) = self.meta_events()
        self.assertRegex(event["user_data"]["fbc"], r"^fb\.1\.\d{13}\.ClickFromMetaAd01$")
        self.assertEqual(event["user_data"]["fbp"], self.fbp)

    def test_click_id_in_the_address_is_not_stored_without_consent(self):
        r = self.client.get("/assinatura/escolher?plano=free&fbclid=ClickFromMetaAd01&fbp=" + self.fbp, follow_redirects=False)
        self.assertIn("fbclid=ClickFromMetaAd01", r.headers["location"])
        self.assertNotIn("planet_fb", r.headers.get("set-cookie", ""))
        self.signup()
        self.assertEqual(self.meta_posted, [])

    def test_ticking_the_sign_up_box_keeps_the_meta_click_from_the_address(self):
        page = self.client.get("/conta/cadastro?fbclid=ClickFromMetaAd01&fbp=" + self.fbp)
        self.assertIn('name="fbclid" value="ClickFromMetaAd01"', page.text)
        self.assertNotIn("planet_fb", page.headers.get("set-cookie", ""))  # nothing stored before the choice
        email = f"ads-{time.time_ns()}@example.com"
        r = self.client.post("/conta/cadastro", data={"email": email, "password": fixture.PASSWORD, "publicidade": "1",
                                                      "publicidade_campo": "1", "fbclid": "ClickFromMetaAd01",
                                                      "fbp": self.fbp}, follow_redirects=False)
        self.assertIn("planet_fbclid=ClickFromMetaAd01", r.headers.get("set-cookie", ""))
        (event,) = self.meta_events()
        self.assertEqual(event["event_name"], "CompleteRegistration")
        self.assertRegex(event["user_data"]["fbc"], r"^fb\.1\.\d{13}\.ClickFromMetaAd01$")
        self.assertEqual(event["user_data"]["fbp"], self.fbp)

    def test_unticked_sign_up_box_keeps_no_meta_click(self):
        email = f"ads-{time.time_ns()}@example.com"
        r = self.client.post("/conta/cadastro", data={"email": email, "password": fixture.PASSWORD,
                                                      "publicidade_campo": "1", "fbclid": "ClickFromMetaAd01"},
                             follow_redirects=False)
        self.assertNotIn("planet_fb", r.headers.get("set-cookie", ""))
        self.assertEqual(self.meta_posted, [])

    def test_malformed_meta_ids_are_dropped(self):
        r = self.client.get("/assinatura/escolher?plano=free&fbclid=<x>&fbp=zz", follow_redirects=False)
        self.assertEqual(r.headers["location"], "/conta/cadastro")

    def test_purchase_only_after_confirmed_payment_once_even_with_repeated_sweeps(self):
        self.choose("accept")
        self.client.cookies.set("_fbp", self.fbp)
        yes, _ = self.signup()
        no, _ = self.signup(TestClient(fixture.app, base_url="https://testserver", headers=fixture.ORIGIN))
        self.meta_posted.clear()
        self.assertEqual(ads_pixel.sweep_payments(), 0)  # nothing paid yet: nothing sent
        paid_invoice(yes, "in_metaYes")
        paid_invoice(no, "in_metaNo")
        self.assertEqual([ads_pixel.sweep_payments() for _ in range(3)], [1, 0, 0])
        (event,) = self.meta_events()
        self.assertEqual((event["event_name"], event["event_id"]), ("Purchase", "pay-in-metaYes"))
        self.assertEqual(event["custom_data"], {"currency": "BRL", "value": 19.9, "content_type": "product"})
        self.assertEqual(event["action_source"], "system_generated")  # no browser: not a "website" event
        self.assertEqual(event["user_data"]["fbp"], self.fbp)
        self.assertNotIn("client_user_agent", event["user_data"])

    def test_first_payment_after_checkout_is_a_website_purchase_and_renewal_is_not(self):
        from starlette.requests import Request
        self.choose("accept")
        account, _ = self.signup()
        self.meta_posted.clear()
        scope = {"type": "http", "method": "POST", "path": "/assinatura/checkout", "scheme": "https", "query_string": b"",
                 "server": ("testserver", 443), "root_path": "",
                 "headers": [(b"host", b"testserver"), (b"user-agent", b"Mozilla/5.0 Test"),
                             (b"referer", b"https://testserver/assinatura?x=1")]}
        ads_pixel.link_account(Request(scope), account, checkout=True)
        paid_invoice(account, "in_first")
        self.assertEqual(ads_pixel.sweep_payments(), 1)
        (event,) = self.meta_events()
        self.assertEqual(event["action_source"], "website")
        self.assertEqual(event["event_source_url"], "https://testserver/assinatura")
        self.assertEqual(event["user_data"]["client_user_agent"], "Mozilla/5.0 Test")
        with get_engine().begin() as db:  # a month later, the automatic renewal
            db.execute(text("UPDATE ads_consent SET checkout_at=checkout_at-40*86400 WHERE account_id=:a"), {"a": account})
        self.meta_posted.clear()
        paid_invoice(account, "in_renewal")
        self.assertEqual(ads_pixel.sweep_payments(), 1)
        (event,) = self.meta_events()
        self.assertEqual(event["action_source"], "system_generated")
        ads_pixel.withdraw(account)  # refusing erases the browser and page kept for this
        with get_engine().connect() as db:
            self.assertIsNone(db.execute(text("SELECT agent FROM ads_consent WHERE account_id=:a"), {"a": account}).scalar())

    def test_pix_purchase_only_when_paid_and_zero_decimal_currency(self):
        self.assertEqual(ads_pixel._amount(1990, "BRL"), 19.9)
        self.assertEqual(ads_pixel._amount(1500, "JPY"), 1500)
        self.choose("accept")
        owner, _ = self.signup()
        self.meta_posted.clear()
        now = int(time.time())
        with get_engine().begin() as db:
            db.execute(text("""INSERT INTO pix_orders(id,account_id,plan,amount,locale,created,state,next_check)
                VALUES ('ord-pending',:o,'plus_monthly',1990,'pt-BR',:t,'pending',:t)"""), {"o": owner, "t": now})
        self.assertEqual(ads_pixel.sweep_payments(), 0)  # the Pix was only created, not paid
        with get_engine().begin() as db:
            db.execute(text("UPDATE pix_orders SET state='paid' WHERE id='ord-pending'"))
        self.assertEqual([ads_pixel.sweep_payments(), ads_pixel.sweep_payments()], [1, 0])
        (event,) = self.meta_events()
        self.assertEqual((event["event_name"], event["event_id"]), ("Purchase", "pix-ord-pending"))
        self.assertEqual(event["custom_data"]["value"], 19.9)

    def test_failed_send_is_retried_by_the_next_sweep_and_then_sent_once(self):
        self.choose("accept")
        owner, _ = self.signup()
        paid_invoice(owner, "in_metaRetry")
        self.meta_posted.clear()
        with patch.object(ads_pixel, "_post_meta", side_effect=OSError("down")):
            self.assertEqual(ads_pixel.sweep_payments(), 0)
        self.assertEqual([ads_pixel.sweep_payments(), ads_pixel.sweep_payments()], [1, 0])

    def test_events_too_old_for_the_api_are_not_sent_and_not_blocked(self):
        old = int(time.time()) - 6 * 86400 - 3600
        self.assertFalse(ads_pixel.send("Purchase", "pay-old-1", None, platform="meta", at=old))
        self.assertEqual(self.meta_posted, [])
        with get_engine().connect() as db:
            self.assertEqual(db.execute(text("SELECT COUNT(*) FROM ads_events_sent WHERE event_id='meta:pay-old-1'")).scalar(), 0)

    def test_no_token_no_server_call(self):
        with patch.dict(os.environ, {"PLANET_META_CAPI_TOKEN": ""}):
            self.assertFalse(ads_pixel.send("CompleteRegistration", "reg-77777", None, platform="meta"))
            self.assertEqual(ads_pixel.sweep_payments(), 0)
        self.assertEqual(self.meta_posted, [])

    def test_test_event_code_is_optional(self):
        self.assertNotIn("test_event_code", ads_pixel.build_meta("Purchase", "pay-x-12345", None))
        with patch.dict(os.environ, {"PLANET_META_TEST_EVENT_CODE": "TEST123"}):
            self.assertEqual(ads_pixel.build_meta("Purchase", "pay-x-12345", None)["test_event_code"], "TEST123")

    def test_the_token_goes_only_in_the_request_body_and_never_in_logs(self):
        captured = []

        class Reply:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self, n=-1): return b'{"events_received": 1}'

        def fake(request, timeout=0):
            captured.append(request)
            return Reply()

        with patch.object(ads_pixel, "_post_meta", REAL_POST_META), \
                patch("urllib.request.urlopen", fake):
            self.assertTrue(ads_pixel.send("CompleteRegistration", "reg-55555", None, platform="meta"))
        (request,) = captured
        self.assertEqual(request.full_url, f"https://graph.facebook.com/v27.0/{META}/events")
        self.assertNotIn(self.meta_token, request.full_url)
        self.assertEqual(json.loads(request.data)["access_token"], self.meta_token)
        self.assertNotIn(self.meta_token, str(request.headers))
        with patch.object(ads_pixel, "_post_meta", REAL_POST_META), \
                patch("urllib.request.urlopen", side_effect=OSError("boom")), self.assertLogs("plantia.ads_pixel", "WARNING") as logs:
            self.assertFalse(ads_pixel.send("CompleteRegistration", "reg-55556", None, platform="meta"))
        self.assertNotIn(self.meta_token, "\n".join(logs.output))
        self.assertNotIn(self.meta_token, Path(ads_pixel.__file__).read_text(encoding="utf-8"))

    def test_api_error_answers_are_failures(self):
        class Reply:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self, n=-1): return b'{"error": {"message": "x"}}'
        with patch.object(ads_pixel, "_post_meta", REAL_POST_META), patch("urllib.request.urlopen", lambda r, timeout=0: Reply()):
            self.assertFalse(ads_pixel.send("Purchase", "pay-err-1", None, platform="meta", release_on_failure=True))
        self.assertTrue(ads_pixel.send("Purchase", "pay-err-1", None, platform="meta"))  # claim was released


class TwoPlatforms(Base):
    token = "test-token"
    meta = True
    meta_token = "meta-token"

    def test_each_platform_dedupes_on_its_own_and_one_never_blocks_the_other(self):
        self.assertTrue(ads_pixel.send("CompleteRegistration", "reg-4242", None))
        self.assertTrue(ads_pixel.send("CompleteRegistration", "reg-4242", None, platform="meta"))
        self.assertFalse(ads_pixel.send("CompleteRegistration", "reg-4242", None))
        self.assertFalse(ads_pixel.send("CompleteRegistration", "reg-4242", None, platform="meta"))
        with get_engine().connect() as db:
            keys = set(db.execute(text("SELECT event_id FROM ads_events_sent WHERE event_id LIKE '%4242'")).scalars())
        self.assertEqual(keys, {"reg-4242", "meta:reg-4242"})

    def test_one_choice_loads_both_and_purchase_goes_once_to_each(self):
        self.choose("accept")
        page = self.client.get("/conta/cadastro")
        self.assertIn(f'data-pixel="{OFFICIAL}" data-meta="{META}"', page.text)
        owner, _ = self.signup()
        self.assertEqual((len(self.posted), len(self.meta_posted)), (1, 1))
        paid_invoice(owner, "in_both")
        self.assertEqual(ads_pixel.sweep_payments(), 2)
        self.assertEqual(ads_pixel.sweep_payments(), 0)
        self.assertEqual([e["event"] for e in self.events()], ["CompleteRegistration", "CompletePayment"])
        self.assertEqual([e["event_name"] for e in self.meta_events()], ["CompleteRegistration", "Purchase"])

    def test_meta_failure_does_not_touch_tiktok(self):
        with patch.object(ads_pixel, "_post_meta", side_effect=OSError):
            self.assertEqual(ads_pixel.emit("purchase", "pay-split-1", None, release_on_failure=True), 1)
        self.assertEqual(len(self.posted), 1)
        self.assertEqual(ads_pixel.emit("purchase", "pay-split-1", None, release_on_failure=True), 1)  # only Meta retried
        self.assertEqual((len(self.posted), len(self.meta_posted)), (1, 1))


class MetaPolicy(unittest.TestCase):
    def test_privacy_names_meta_in_twelve_languages(self):
        files = sorted((LOCALES / "legal").glob("*.json"))
        self.assertEqual(len(files), 12)
        for path in files:
            sections = json.loads(path.read_text(encoding="utf-8"))["privacy"]["sections"]
            found = [body for title, body in sections if "Meta" in title]
            self.assertEqual(len(found), 1, path.name)
            for needle in ("Meta", "SHA-256", "180", "30", "TikTok"):
                self.assertIn(needle, found[0], (path.name, needle))
            self.assertEqual(len([t for t, _ in sections if "TikTok" in t]), 1, path.name)

    def test_consent_notice_covers_more_than_one_platform_and_names_no_vendor(self):
        for path in sorted(LOCALES.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertTrue(data["ads.notice"], path.name)
            self.assertIsNone(VENDOR.search(data["ads.notice"]), path.name)
