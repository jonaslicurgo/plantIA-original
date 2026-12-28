"""Try without account (/experimentar), its limits, FirstIdentification, campaign on purchases and the funnel."""
import csv
import io
import os
import re
import time
import unittest
from html import unescape
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
import test_google_login
from plantia import accounts, ads_pixel, commercial, funnel, trial
from plantia.config import UPLOADS_DIR
from plantia.database import get_engine
from plantia.i18n import LANGUAGES, catalog
from plantia.schemas.planta import IdentificacionGemini
from plantia.services.gemini_service import GeminiService

PLANT = IdentificacionGemini(nombre_comun="Jiboia", nombre_cientifico="Epipremnum aureum",
                             descripcion="Trepadeira de folhas em forma de coração. " * 12)
TABLES = ("trials", "trial_ip_daily", "rate_windows", "ads_consent", "ads_events_sent", "origin_visits_daily",
          "origin_visits_market", "checkout_starts")


class Base(unittest.TestCase):
    env = {}

    def setUp(self):
        env = {"PLANET_TRIAL": "1", "PLANET_TRIAL_DAILY_CAP": "", "PLANET_TRIAL_IP_DAILY_CAP": "",
               "PLANET_TRIAL_DEVICE_LIMIT": "", "PLANET_TRIAL_TTL_HOURS": "", "PLANET_META_PIXEL": "1",
               "PLANET_META_CAPI_TOKEN": "meta-test-token", "PLANET_TIKTOK_PIXEL": "", **self.env}
        self.meta = []
        for item in (patch.dict(os.environ, env), patch.object(accounts, "send_verification"),
                     patch.object(accounts, "send_email"),
                     patch.object(ads_pixel, "_post_meta", side_effect=self.meta.append),
                     patch.object(ads_pixel, "_background", side_effect=lambda f, *a, **k: f(*a, **k))):
            item.start()
            self.addCleanup(item.stop)
        mock = patch.object(GeminiService, "identificar", return_value=PLANT.model_copy(deep=True))
        self.identify = mock.start()
        self.addCleanup(mock.stop)
        with get_engine().begin() as db:
            for table in TABLES:
                db.execute(text(f"DELETE FROM {table}"))
        self.client = self.browser()

    def browser(self, ip="8.8.8.8"):
        client = TestClient(fixture.app, base_url="https://testserver", client=(ip, 50000))
        client.headers.update(fixture.ORIGIN)
        return client

    def accept(self, client=None):
        (client or self.client).post("/publicidade", data={"choice": "accept"}, follow_redirects=False)

    def attempt(self, client=None, query=""):
        return (client or self.client).post("/experimentar" + query, files=fixture.photo())

    def signup(self, client=None, query=""):
        client = client or self.client
        email = f"trial-{time.time_ns()}@example.com"
        r = client.post("/conta/cadastro" + query, data={"email": email, "password": fixture.PASSWORD},
                        follow_redirects=False)
        self.assertEqual(r.status_code, 303, r.text)
        return self.account(email)

    def account(self, email):
        return self.one("SELECT id FROM accounts WHERE email=:e", e=email)

    def one(self, query, **params):
        with get_engine().connect() as db:
            return db.execute(text(query), params).scalar()

    def names(self):
        return [body["data"][0]["event_name"] for body in self.meta]


class TryWithoutAccount(Base):
    def test_off_by_default_the_campaign_link_still_leads_to_sign_up(self):
        with patch.dict(os.environ, {"PLANET_TRIAL": ""}):
            r = self.client.get("/experimentar?utm_source=meta&fbclid=ClickFromMetaAd01", follow_redirects=False)
            self.assertEqual(r.status_code, 303)
            self.assertEqual(r.headers["location"], "/conta/cadastro?utm_source=meta&fbclid=ClickFromMetaAd01")
            self.assertEqual(self.attempt().url.path, "/conta/cadastro")
        self.identify.assert_not_called()

    def test_result_has_names_and_short_summary_only_then_the_invite(self):
        page = self.client.get("/experimentar?utm_source=meta&utm_campaign=frio")
        self.assertEqual(page.status_code, 200)
        self.assertIn(catalog("pt-BR")["trial.cta"], page.text)
        self.assertIn('action="/experimentar?utm_source=meta&amp;utm_campaign=frio"', page.text)
        result = self.attempt(query="?utm_source=meta&utm_campaign=frio")
        self.assertEqual(result.status_code, 200, result.text)
        body = unescape(result.text)
        for expected in ("Jiboia", "Epipremnum aureum", catalog("pt-BR")["trial.invite"], "data:image/jpeg;base64,",
                         'href="/conta/cadastro?utm_source=meta&utm_campaign=frio"'):
            self.assertIn(expected, body)
        self.assertNotIn(PLANT.descripcion.strip(), body)  # short summary
        for hidden in (catalog("pt-BR")["Cuidados"] + "</h3>", "care-grid"):
            self.assertNotIn(hidden, body)
        cookie = result.headers.get("set-cookie", "")
        self.assertIn("planet_trial=", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("Jiboia", self.client.get("/experimentar").text)  # shown again, no new call
        self.assertEqual(self.identify.call_count, 1)

    def test_twelve_languages(self):
        for lang in LANGUAGES:
            self.client.cookies.set("planet_language", lang)
            page = unescape(self.client.get("/experimentar").text)
            with self.subTest(lang=lang):
                for key in ("trial.title", "trial.lead", "trial.cta", "plans.no_card"):
                    self.assertIn(catalog(lang)[key], page)

    def test_one_per_device_and_forged_cookie_does_not_count_as_a_result(self):
        self.assertEqual(self.attempt().status_code, 200)
        blocked = self.attempt()
        self.assertEqual(blocked.status_code, 200)  # the stored result is shown
        self.assertEqual(self.identify.call_count, 1)
        other = self.browser("1.1.1.1")
        other.cookies.set("planet_trial", "forged.0.deadbeef")
        self.assertNotIn("Jiboia", other.get("/experimentar").text)

    def test_limits_show_the_invite_without_calling_the_service(self):
        for _ in range(3):
            self.assertEqual(self.attempt(self.browser()).status_code, 200)
        fourth = self.attempt(self.browser())
        self.assertEqual(fourth.status_code, 429)
        self.assertIn(catalog("pt-BR")["trial.limit"], unescape(fourth.text))
        self.assertIn('href="/conta/cadastro"', fourth.text)
        self.assertEqual(self.identify.call_count, 3)
        self.assertEqual(self.attempt(self.browser("9.9.9.9")).status_code, 200)
        with patch.dict(os.environ, {"PLANET_TRIAL_DAILY_CAP": "4"}):
            self.assertEqual(self.attempt(self.browser("1.1.1.1")).status_code, 429)
            self.assertIn(catalog("pt-BR")["trial.limit"], unescape(self.browser("1.0.0.1").get("/experimentar").text))
        self.assertEqual(self.identify.call_count, 4)

    def test_address_is_never_stored_by_the_trial(self):
        self.attempt()
        with get_engine().connect() as db:
            for table in ("trials", "trial_ip_daily", "trial_keys"):
                for row in db.execute(text(f"SELECT * FROM {table}")):
                    self.assertNotIn("8.8.8.8", " ".join(map(str, row)))
        first = self.one("SELECT ip_hash FROM trial_ip_daily")
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM trial_keys WHERE name<>'device'"))  # the salt changes every day
        self.attempt(self.browser())
        self.assertNotEqual(self.one("SELECT ip_hash FROM trial_ip_daily ORDER BY rowid DESC"), first)

    def test_inconclusive_keeps_the_device_free_and_bad_files_never_reach_the_service(self):
        self.identify.return_value = IdentificacionGemini(nombre_comun="?", nombre_cientifico="", confianza="bajo")
        r = self.attempt()
        self.assertEqual(r.status_code, 422)
        self.assertIn(catalog("pt-BR")["botany.inconclusive"], unescape(r.text))
        self.assertNotIn("planet_trial=", r.headers.get("set-cookie", ""))
        bad = self.client.post("/experimentar", files={"file": ("a.txt", b"x", "text/plain")})
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.identify.call_count, 1)

    def test_expired_trial_erases_photo_and_result(self):
        self.attempt()
        name = self.one("SELECT image FROM trials")
        self.assertTrue((UPLOADS_DIR / name).is_file())
        self.assertEqual(self.client.get(f"/uploads/{name}").status_code, 401)  # never served by address
        trial.purge(int(time.time()) + 25 * 3600)
        self.assertFalse((UPLOADS_DIR / name).exists())
        self.assertEqual(self.one("SELECT payload || image || token FROM trials"), "")
        self.assertEqual(self.one("SELECT state FROM trials"), "done")  # anonymous counter stays


class Claim(Base):
    def usage(self, owner):
        with get_engine().connect() as db:
            return commercial.allowance(db, owner)

    def test_email_sign_up_gets_the_plant_as_first_of_three(self):
        self.accept()
        self.attempt(query="?utm_source=meta&utm_campaign=frio&utm_content=video1")
        owner = self.signup(query="?utm_source=meta&utm_campaign=frio&utm_content=video1")
        self.assertEqual(self.one("SELECT count(*) FROM plantas WHERE owner_id=:o", o=owner), 1)
        self.assertEqual(self.usage(owner)["used"], 1)
        self.assertEqual(self.usage(owner)["remaining"], 2)
        self.assertEqual(self.identify.call_count, 1)  # not charged, not run again
        self.assertEqual(self.names(), ["CompleteRegistration", "FirstIdentification"])
        event = self.meta[1]["data"][0]
        self.assertEqual(event["event_id"], f"fid-{owner}")
        page = self.client.get("/conta/verificar?conta=nova")
        self.assertIn(f'"event_id": "fid-{owner}", "name": "FirstIdentification"', page.text)
        self.assertIn('"custom": true', page.text)
        self.assertNotIn(f"fid-{owner}", self.client.get("/plantas").text)  # one-shot
        for path in ("/plantas", "/jardim"):
            self.assertIn("Jiboia", self.client.get(path).text, path)
        # A later identification is not "first" again.
        self.client.post("/identificar", files=fixture.photo())
        self.assertEqual(self.names().count("FirstIdentification"), 1)

    def test_google_sign_up_gets_the_plant_and_the_campaign(self):
        with patch.dict(os.environ, test_google_login.CONFIG):
            helper = test_google_login.GoogleLogin(methodName="run")
            helper.api = self.client
            self.accept()
            self.attempt()
            state, nonce = helper.open_google(params={"utm_source": "meta", "utm_campaign": "frio-g"})
            email = f"trial-g-{time.time_ns()}@example.com"
            self.assertEqual(helper.callback(state, nonce, f"sub-{time.time_ns()}", email).status_code, 303)
        owner = self.account(email)
        self.assertEqual(self.one("SELECT count(*) FROM plantas WHERE owner_id=:o", o=owner), 1)
        self.assertEqual(self.usage(owner)["used"], 1)
        self.assertEqual(self.one("SELECT campaign FROM account_origin WHERE account_id=:o", o=owner), "frio-g")
        self.assertEqual(self.names(), ["CompleteRegistration", "FirstIdentification"])

    def test_without_consent_the_plant_moves_but_no_event_leaves(self):
        self.attempt()
        owner = self.signup()
        self.assertEqual(self.one("SELECT count(*) FROM plantas WHERE owner_id=:o", o=owner), 1)
        self.client.post("/identificar", files=fixture.photo())
        self.assertEqual(self.meta, [])
        self.assertEqual(self.one("SELECT count(*) FROM ads_events_sent"), 0)
        self.assertEqual(self.one("SELECT count(*) FROM account_first_identification WHERE account_id=:o", o=owner), 1)

    def test_a_trial_is_claimed_once(self):
        self.attempt()
        self.signup()
        self.client.post("/conta/sair")
        second = self.signup()
        self.assertEqual(self.one("SELECT count(*) FROM plantas WHERE owner_id=:o", o=second), 0)

    def test_first_identification_of_a_signed_in_account_once(self):
        self.accept()
        owner = self.signup()
        page = self.client.post("/identificar", files=fixture.photo())
        self.assertIn(f"fid-{owner}", page.text)
        self.client.post("/identificar", files=fixture.photo())
        self.assertEqual(self.names(), ["CompleteRegistration", "FirstIdentification"])
        self.assertIsNotNone(self.one("SELECT 1 FROM ads_events_sent WHERE event_id=:e", e=f"meta:fid-{owner}"))

    def test_accounts_that_identified_before_are_not_first_again(self):
        owner = self.signup()
        with get_engine().begin() as db:
            db.execute(text("""INSERT INTO ai_meter(account_id,feature,created_at,state)
                VALUES (:o,'identify',1000,'success')"""), {"o": owner})
        funnel.init()
        self.accept()
        self.client.post("/identificar", files=fixture.photo())
        self.assertNotIn("FirstIdentification", self.names())


class PurchaseAndReport(Base):
    QUERY = "?utm_source=meta&utm_campaign=frio-compra&utm_content=video1"

    def pay(self, owner, invoice, currency="BRL", amount=1990):
        with get_engine().begin() as db:
            db.execute(text("""INSERT INTO card_invoices(invoice_id,account_id,subscription,event_id,amount,currency,paid_at)
                VALUES (:i,:o,'sub_f','evt_f',:a,:c,:t)"""),
                       {"i": invoice, "o": owner, "a": amount, "c": currency, "t": int(time.time())})

    def admin(self, role="admin"):
        client = self.browser("1.1.1.1")
        owner = self.signup(client)
        token = client.cookies.get("planet_session")
        headers = fixture.staff_headers({"Authorization": "Bearer " + token})
        with commercial.transaction() as db:
            db.execute(text("UPDATE accounts SET commercial_role=:r WHERE id=:o"), {"r": role, "o": owner})
        return TestClient(fixture.app, base_url="https://admin.testserver", headers=headers)

    def journey(self):
        from plantia.services import stripe_billing
        self.client.get("/experimentar" + self.QUERY)
        self.attempt(query=self.QUERY)
        owner = self.signup(query=self.QUERY)
        with get_engine().begin() as db:
            db.execute(text("UPDATE accounts SET email_verified=1 WHERE id=:id"), {"id": owner})
        with patch.object(stripe_billing, "checkout", return_value="https://pay.example/s"):
            for _ in range(2):
                self.client.post("/assinatura/checkout", data={"price": "1"}, follow_redirects=False)
        self.pay(owner, f"in_f{owner}")
        self.pay(owner, f"in_f{owner}b")  # renewal
        return owner

    def test_purchase_inherits_the_campaign_and_the_market(self):
        owner = self.journey()
        with get_engine().connect() as db:
            row = db.execute(text("SELECT * FROM purchase_origin WHERE purchase_id=:p"),
                             {"p": f"pay-in_f{owner}"}).mappings().one()
        self.assertEqual((row["utm_source"], row["utm_campaign"], row["utm_content"]), ("meta", "frio-compra", "video1"))
        self.assertIn(row["market"], ("BR", "INTL"))
        self.client.post("/medicao-origem", data={"choice": "off"}, follow_redirects=False)
        self.assertEqual(self.one("SELECT utm_campaign FROM purchase_origin WHERE account_id=:o", o=owner), "")

    def test_report_counts_rates_filters_and_csv(self):
        self.journey()
        admin = self.admin()
        page = admin.get("/admin/central/funil")
        self.assertEqual(page.status_code, 200, page.text)
        self.assertNotIn("@example.com", page.text)  # aggregated counts only
        with get_engine().connect() as db:
            day = trial.today()
            data = funnel.report(db, day, day, campaign="frio-compra", content="video1")
        total = data["total"]
        self.assertEqual({k: total[k] for k in funnel.STEPS},
                         {"visits": 1, "trials": 1, "claimed": 1, "signups": 1, "identified": 1,
                          "checkouts": 1, "purchases": 1})
        self.assertEqual(total["rates"]["checkout_purchase"], 1.0)
        self.assertEqual(sum(r["visits"] for r in data["markets"]), 1)
        with get_engine().connect() as db:
            self.assertEqual(funnel.report(db, day, day, campaign="outra")["days"], [])
        sheet = admin.get("/admin/central/funil.csv?utm_campaign=frio-compra")
        self.assertEqual(sheet.status_code, 200)
        self.assertIn("text/csv", sheet.headers["content-type"])
        rows = list(csv.DictReader(io.StringIO(sheet.text.lstrip("\ufeff"))))
        self.assertEqual(sum(int(r["compras"]) for r in rows), 1)
        self.assertEqual(sum(int(r["testes_sem_cadastro"]) for r in rows), 1)

    def test_report_is_for_administrators_only(self):
        for role in ("auditor", "member"):
            client = self.admin(role)
            for path in ("/admin/central/funil", "/admin/central/funil.csv"):
                self.assertIn(client.get(path, follow_redirects=False).status_code, (303, 401, 403), (role, path))
        self.assertEqual(self.client.get("/admin/central/funil").status_code, 404)

    def test_internal_navigation_is_not_a_new_visit(self):
        self.client.get("/experimentar" + self.QUERY)
        self.client.get("/conta/cadastro" + self.QUERY,
                        headers={"Referer": "https://testserver/experimentar" + self.QUERY})
        self.client.get("/experimentar" + self.QUERY, headers={"Referer": "https://planet.example/"})
        self.assertEqual(self.one("SELECT sum(visits) FROM origin_visits_daily"), 2)

    def test_checkout_redirect_to_email_confirmation_is_not_counted(self):
        with patch.dict(os.environ, {"PLANET_REQUIRE_VERIFIED_EMAIL": "1"}):
            self.signup()
            self.client.post("/assinatura/checkout", data={"price": "1"}, follow_redirects=False)
        self.assertEqual(self.one("SELECT count(*) FROM checkout_starts"), 0)

    def test_purchase_value_by_currency(self):
        self.assertEqual(ads_pixel._amount(1990, "usd"), 19.9)
        self.assertEqual(ads_pixel._amount(1500, "JPY"), 1500)
        self.assertEqual(ads_pixel._amount(1500, "KRW"), 1500)
        for cents in ("HUF", "TWD", "ISK", "UGX"):
            self.assertEqual(ads_pixel._amount(150000, cents), 1500)


class PlansPage(Base):
    def test_monthly_equivalent_cancel_and_no_card_in_twelve_languages(self):
        self.signup()
        for lang in LANGUAGES:
            self.client.cookies.set("planet_language", lang)
            page = unescape(self.client.get("/assinatura").text)
            with self.subTest(lang=lang):
                for key in ("plans.no_card", "plans.cancel_anytime"):
                    self.assertIn(catalog(lang)[key], page)
                self.assertIn(catalog(lang)["plans.monthly_equivalent"].split("{valor}")[0], page)
        # Real annual price divided by twelve, rounded up: R$ 149,90 and R$ 199,90.
        self.client.cookies.set("planet_language", "pt-BR")
        page = self.client.get("/assinatura?market=BR").text
        for value in ("12.5", "16.66"):
            self.assertIn(f'data-money="{value}"', page)


if __name__ == "__main__":
    unittest.main()
