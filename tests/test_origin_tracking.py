"""Origin measurement (UTM): off by default, consent-based, first-party, 12 languages."""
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
from plantia import accounts, commercial, origin
from plantia.database import get_engine
from plantia.i18n import LANGUAGES

UTM = "utm_source=instagram&utm_medium=social&utm_campaign=lancamento&utm_content=reel1&ref=amigo"
KEYS = ("origin.title", "origin.notice", "origin.accept", "origin.reject", "origin.footer_link",
        "origin.status.accepted", "origin.status.refused", "origin.status.undecided", "origin.revoke_note")
LOCALES = Path(__file__).resolve().parents[1] / "plantia" / "locales"
TECH = re.compile(r"\b(gemini|stripe|railway|resend|fastapi|sqlite|google|facebook|meta|pixel|analytics|utm|claude|openai)\b", re.I)


class OriginBase(unittest.TestCase):
    on = True

    def setUp(self):
        for item in (patch.dict(os.environ, {"PLANET_ORIGIN_TRACKING": "1" if self.on else ""}),
                     patch.object(accounts, "send_verification"), patch.object(accounts, "send_email")):
            item.start()
            self.addCleanup(item.stop)
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM rate_windows"))
            db.execute(text("DELETE FROM origin_visits_daily"))
            db.execute(text("DELETE FROM account_origin"))
        self.client = TestClient(fixture.app, base_url="https://testserver")
        self.client.headers.update(fixture.ORIGIN)

    def signup(self, client=None, name="o"):
        email = f"{name}-{time.time_ns()}@example.com"
        r = (client or self.client).post("/conta/cadastro", data={"email": email, "password": fixture.PASSWORD},
                                         follow_redirects=False)
        self.assertEqual(r.status_code, 303, r.text)
        with get_engine().connect() as db:
            return db.execute(text("SELECT id FROM accounts WHERE email=:e"), {"e": email}).scalar()

    def origin_of(self, account):
        with get_engine().connect() as db:
            return db.execute(text("SELECT * FROM account_origin WHERE account_id=:i"), {"i": account}).mappings().first()

    def visits(self):
        with get_engine().connect() as db:
            return db.execute(text("SELECT COALESCE(SUM(visits),0) FROM origin_visits_daily")).scalar()

    def accept(self, client=None, path="/conta/cadastro"):
        c = client or self.client
        page = c.get(f"{path}?{UTM}")
        self.assertIn("/medicao-origem", page.text)
        fields = dict(re.findall(r'name="(utm_\w+|ref)" value="([^"]*)"', page.text))
        return c.post("/medicao-origem", data={"choice": "accept", "next": path, **fields}, follow_redirects=False)


class Disabled(OriginBase):
    on = False

    def test_feature_off_changes_nothing(self):
        for path in ("/", "/conta/cadastro", "/privacidade"):
            page = self.client.get(f"{path}?{UTM}")
            self.assertNotIn("medicao", page.text)
            self.assertNotIn("planet_origin", page.headers.get("set-cookie", ""))
        self.assertEqual(self.client.get("/medicao-origem").status_code, 404)
        self.assertEqual(self.client.post("/medicao-origem", data={"choice": "accept"}).status_code, 404)
        self.assertEqual(self.client.get(f"/assinatura/escolher?plano=free&{UTM}", follow_redirects=False)
                         .headers["location"], "/conta/cadastro")
        account = self.signup()
        self.assertIsNone(self.origin_of(account))
        self.assertEqual(self.visits(), 0)

    def test_owner_report_says_it_is_off(self):
        self.assertFalse(origin.enabled())
        with get_engine().connect() as db:
            self.assertEqual(origin.report(db, 0, int(time.time()) + 10, set())["rows"], [])


class Enabled(OriginBase):
    def test_notice_only_with_origin_in_url_and_in_all_languages(self):
        self.assertNotIn("medicao-aviso", self.client.get("/conta/cadastro").text)
        for lang in LANGUAGES:
            page = self.client.get(f"/conta/cadastro?{UTM}&lang={lang}")
            self.assertIn("medicao-aviso", page.text, lang)
            messages = json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))
            self.assertIn(messages["origin.accept"], page.text, lang)
            self.assertIn(messages["origin.reject"], page.text, lang)
            self.assertIn(messages["origin.footer_link"], page.text, lang)
        self.assertIn('dir="rtl"', self.client.get(f"/conta/cadastro?{UTM}&lang=ar").text)
        # No third-party script or host appears because of the notice.
        page = self.client.get(f"/conta/cadastro?{UTM}").text
        self.assertNotRegex(page.split('class="medicao-aviso')[1].split("</section>")[0], r"https?://")

    def test_undecided_visit_stores_nothing_and_redirect_carries_origin_in_url_only(self):
        r = self.client.get(f"/assinatura/escolher?plano=free&{UTM}", follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertTrue(r.headers["location"].startswith("/conta/cadastro?utm_source=instagram"))
        self.assertNotIn("planet_origin", r.headers.get("set-cookie", ""))
        self.assertEqual(self.visits(), 0)
        account = self.signup()
        self.assertIsNone(self.origin_of(account))

    def test_refused_stores_nothing(self):
        r = self.client.post("/medicao-origem", data={"choice": "reject", "next": "/conta/cadastro",
                                                      "utm_source": "instagram"}, follow_redirects=False)
        self.assertEqual(r.headers["location"], "/conta/cadastro")
        cookies = r.headers.get_list("set-cookie")
        self.assertTrue(any(c.startswith('planet_origin=""') and "Max-Age=0" in c for c in cookies))  # erased, not set
        self.assertNotIn("medicao-aviso", self.client.get(f"/conta/cadastro?{UTM}").text)
        self.client.get(f"/assinatura/escolher?plano=free&{UTM}", follow_redirects=False)
        self.assertEqual(self.visits(), 0)
        self.assertIsNone(self.origin_of(self.signup()))

    def test_accepted_is_recorded_at_signup_with_no_ip_or_agent(self):
        r = self.accept()
        self.assertEqual(r.status_code, 303)
        self.assertEqual(self.visits(), 1)
        self.client.get(f"/conta/cadastro?{UTM}")   # same day and campaign: not counted twice
        self.assertEqual(self.visits(), 1)
        account = self.signup()
        row = self.origin_of(account)
        self.assertEqual((row["source"], row["medium"], row["campaign"], row["content"], row["ref"]),
                         ("instagram", "social", "lancamento", "reel1", "amigo"))
        self.assertEqual(row["first_visit"], origin.today())
        with get_engine().connect() as db:
            columns = {c[1] for c in db.exec_driver_sql("PRAGMA table_info(account_origin)")}
            visit_columns = {c[1] for c in db.exec_driver_sql("PRAGMA table_info(origin_visits_daily)")}
        for forbidden in ("ip", "user_agent", "agent", "email", "token"):
            self.assertFalse(any(forbidden in c for c in columns | visit_columns), forbidden)

    def test_other_campaign_is_counted_but_first_touch_is_kept(self):
        self.accept()
        self.client.get("/conta/cadastro?utm_source=blog&utm_campaign=outra")
        self.assertEqual(self.visits(), 2)
        row = self.origin_of(self.signup())
        self.assertEqual(row["campaign"], "lancamento")

    def test_revoking_erases_cookie_and_account_link(self):
        self.accept()
        account = self.signup()
        self.assertIsNotNone(self.origin_of(account))
        # signed in by the signup cookie
        r = self.client.post("/medicao-origem", data={"choice": "reject", "next": "/medicao-origem"}, follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertIsNone(self.origin_of(account))
        self.assertIn("recusou", self.client.get("/medicao-origem?lang=pt-BR").text)
        self.assertFalse(self.client.cookies.get("planet_origin"))

    def test_preferences_page_and_footer_link(self):
        page = self.client.get("/medicao-origem?lang=pt-BR")
        self.assertEqual(page.status_code, 200)
        self.assertIn("ainda não escolheu", page.text)
        self.assertIn("Preferências de medição", self.client.get("/privacidade?lang=pt-BR").text)

    def test_input_validation(self):
        self.assertEqual(origin.clean("  Black-Friday_2026 "), "black-friday_2026")
        for bad in ("", "a" * 65, "<script>", "a b", "x;y", "-start", "a/b", "ação", None):
            self.assertIsNone(origin.clean(bad), bad)
        self.assertEqual(origin.parse([("utm_source", "ok"), ("utm_term", "x"), ("utm_medium", "<b>"), ("ref", "r1")]),
                         {"utm_source": "ok", "ref": "r1"})
        self.assertEqual(origin.safe_next("//evil.example"), "/")
        self.assertEqual(origin.safe_next("https://evil.example"), "/")
        self.assertEqual(origin.safe_next("/\\evil"), "/")
        self.assertEqual(origin.safe_next("/plantas"), "/plantas")
        page = self.client.get("/conta/cadastro?utm_source=%3Cscript%3E&utm_campaign=ok")
        self.assertNotIn("<script>alert", page.text)
        self.assertNotIn('value="<script>', page.text)
        r = self.client.post("/medicao-origem", data={"choice": "accept", "next": "//evil.example",
                                                      "utm_source": "<x>", "utm_campaign": "ok"}, follow_redirects=False)
        self.assertEqual(r.headers["location"], "/")
        self.assertEqual(self.client.post("/medicao-origem", data={"choice": "maybe"}).status_code, 422)
        # A forged cookie is re-validated on read.
        forged = TestClient(fixture.app, base_url="https://testserver")
        forged.headers.update(fixture.ORIGIN)
        forged.cookies.set("planet_origin_consent", "1")
        forged.cookies.set("planet_origin", "utm_source=%3Cscript%3E&utm_campaign=ok&d=zzz")
        row = self.origin_of(self.signup(forged))
        self.assertEqual((row["source"], row["campaign"]), ("", "ok"))
        self.assertEqual(row["first_visit"], origin.today())

    def test_google_hosts_and_scripts_are_not_added(self):
        page = self.client.get(f"/conta/cadastro?{UTM}").text
        self.assertNotIn("dataLayer", page)

    def test_report_crosses_user_origin_and_active_subscription(self):
        self.accept()
        a, b = self.signup(), self.signup()
        plain = self.signup(TestClient(fixture.app, base_url="https://testserver", headers=fixture.ORIGIN))
        fixture.grant_fixture_subscription(a, "plus_monthly")
        now = int(time.time())
        with get_engine().connect() as db:
            active = {r["account_id"] for r in __import__("plantia.api.owner", fromlist=["_active"])._active(db, now)}
            data = origin.report(db, now - 3600, now + 3600, active)
        self.assertIn(a, active)
        self.assertNotIn(plain, active)
        self.assertEqual(data["totals"], {"visits": 1, "signups": 2, "subscribers": 1})
        row = data["rows"][0]
        self.assertEqual((row["campaign"], row["content"], row["signups"], row["subscribers"]), ("lancamento", "reel1", 2, 1))
        with get_engine().connect() as db:
            self.assertEqual(origin.report(db, now - 7200, now - 3600, active)["totals"]["signups"], 0)

    def test_owner_panel_origin_section_in_portuguese(self):
        email = f"owner-{time.time_ns()}@example.com"
        self.assertTrue(accounts.register(email, fixture.PASSWORD))
        owner = accounts.account_for(accounts.login(email, fixture.PASSWORD))
        with commercial.transaction() as db:
            db.execute(text("UPDATE accounts SET email_verified=1,commercial_role='admin' WHERE id=:i"), {"i": owner})
        self.accept()
        self.signup()
        admin = TestClient(fixture.app, base_url=fixture.ADMIN_ORIGIN)
        headers = {"Origin": fixture.ADMIN_ORIGIN}
        r = admin.post("/admin/entrar", headers=headers, data={"email": email, "password": fixture.PASSWORD}, follow_redirects=False)
        self.assertEqual(r.status_code, 303, r.text)
        mail = accounts.send_email.call_args.args[2]
        admin.post("/admin/verificar", headers=headers, data={"code": mail}, follow_redirects=False)
        page = admin.get("/admin/central/marketing")
        self.assertEqual(page.status_code, 200)
        self.assertIn("<h2>Origem</h2>", page.text)
        self.assertIn("lancamento", page.text)
        self.assertIn("reel1", page.text)
        self.assertIn("Visitas consentidas", page.text)
        with patch.dict(os.environ, {"PLANET_ORIGIN_TRACKING": ""}):
            self.assertIn("desligada", admin.get("/admin/central/marketing").text)

    def test_account_deletion_removes_origin_by_cascade(self):
        self.accept()
        account = self.signup()
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM accounts WHERE id=:i"), {"i": account})
        self.assertIsNone(self.origin_of(account))

    def test_migration_is_idempotent_and_additive(self):
        origin.init()
        origin.init()
        with get_engine().connect() as db:
            names = {r[0] for r in db.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"origin_visits_daily", "account_origin", "accounts"} <= names)


class Texts(unittest.TestCase):
    def test_twelve_languages_have_every_key_without_technology_names(self):
        self.assertEqual(len(LANGUAGES), 12)
        base = json.loads((LOCALES / "pt-BR.json").read_text(encoding="utf-8"))
        for lang in LANGUAGES:
            messages = json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))
            for key in KEYS:
                self.assertTrue(messages.get(key, "").strip(), (lang, key))
                self.assertIsNone(TECH.search(messages[key]), (lang, key))
                if lang != "pt-BR":
                    self.assertNotEqual(messages[key], base[key], (lang, key))
            self.assertIn("30", messages["origin.notice"], lang)

    def test_stylesheet_wraps_for_narrow_screens(self):
        css = (LOCALES.parent / "static" / "css" / "medicao.css").read_text(encoding="utf-8")
        self.assertIn("flex-wrap: wrap", css)
        self.assertIn("overflow-wrap", css)
        self.assertNotRegex(css, r"min-width:\s*\d{3,}px")


if __name__ == "__main__":
    unittest.main()


class ConsentRecordTest(unittest.TestCase):
    def test_choice_cookie_records_notice_version_and_day(self):
        from starlette.responses import Response
        from unittest import mock
        with mock.patch.dict("os.environ", {"PLANET_ORIGIN_TRACKING": "1"}):
            response = Response()
            origin.decide(response, None, False)
        header = response.headers.get("set-cookie", "")
        self.assertRegex(header, r"planet_origin_consent=0\.v1\.20[0-9]{6}")

    def test_buttons_have_equal_weight(self):
        for name in ("partials/origin_notice.html", "origin_preferences.html"):
            with open(f"plantia/templates/{name}", encoding="utf-8") as f:
                html = f.read()
            self.assertNotIn("btn-primary", html, name)
