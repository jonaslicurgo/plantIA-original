"""Internal campaign measurement (UTM): automatic, no banner, no cookie, opt-out in the privacy preferences."""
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
KEYS = ("privacy_prefs.title", "privacy_prefs.intro", "origin.title", "origin.auto_notice", "origin.status.on",
        "origin.status.off", "origin.turn_on", "origin.turn_off")
SCREENS = ("/conta/cadastro", "/conta/entrar", "/instalar", "/assinatura")
LOCALES = Path(__file__).resolve().parents[1] / "plantia" / "locales"
TECH = re.compile(r"\b(gemini|stripe|railway|resend|fastapi|sqlite|google|facebook|meta|pixel|analytics|utm|claude|openai)\b", re.I)


class OriginBase(unittest.TestCase):
    on = True

    def setUp(self):
        for item in (patch.dict(os.environ, {"PLANET_ORIGIN_TRACKING": "" if self.on else "0"}),
                     patch.object(accounts, "send_verification"), patch.object(accounts, "send_email")):
            item.start()
            self.addCleanup(item.stop)
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM rate_windows"))
            db.execute(text("DELETE FROM origin_visits_daily"))
            db.execute(text("DELETE FROM account_origin"))
        self.client = TestClient(fixture.app, base_url="https://testserver")
        self.client.headers.update(fixture.ORIGIN)

    def signup(self, client=None, name="o", query=""):
        """The web form posts to the address of the sign-up page, campaign included."""
        email = f"{name}-{time.time_ns()}@example.com"
        r = (client or self.client).post("/conta/cadastro" + (f"?{query}" if query else ""),
                                         data={"email": email, "password": fixture.PASSWORD}, follow_redirects=False)
        self.assertEqual(r.status_code, 303, r.text)
        self.last = r
        with get_engine().connect() as db:
            return db.execute(text("SELECT id FROM accounts WHERE email=:e"), {"e": email}).scalar()

    def from_campaign(self, client=None):
        """Sales page CTA -> plan choice -> sign-up page -> account, as a visitor does it."""
        c = client or self.client
        r = c.get(f"/assinatura/escolher?plano=free&{UTM}", follow_redirects=False)
        page = c.get(r.headers["location"])
        action = re.search(r'<form method="post" action="/conta/cadastro\?([^"]*)"', page.text)
        self.assertIsNotNone(action, "campaign carried by the sign-up form")
        return self.signup(c, query=action.group(1).replace("&amp;", "&"))

    def origin_of(self, account):
        with get_engine().connect() as db:
            return db.execute(text("SELECT * FROM account_origin WHERE account_id=:i"), {"i": account}).mappings().first()

    def visits(self):
        with get_engine().connect() as db:
            return db.execute(text("SELECT COALESCE(SUM(visits),0) FROM origin_visits_daily")).scalar()

    def turn_off(self, client=None):
        return (client or self.client).post("/medicao-origem", data={"choice": "off"}, follow_redirects=False)


class Disabled(OriginBase):
    on = False

    def test_switched_off_changes_nothing(self):
        for path in ("/", "/conta/cadastro", "/privacidade"):
            page = self.client.get(f"{path}?{UTM}")
            self.assertNotIn("planet_origin", page.headers.get("set-cookie", ""))
        self.assertEqual(self.client.post("/medicao-origem", data={"choice": "off"}).status_code, 404)
        self.assertEqual(self.client.get(f"/assinatura/escolher?plano=free&{UTM}", follow_redirects=False)
                         .headers["location"], "/conta/cadastro")
        account = self.signup(query=UTM)
        self.assertIsNone(self.origin_of(account))
        self.assertEqual(self.visits(), 0)

    def test_owner_report_says_it_is_off(self):
        self.assertFalse(origin.enabled())
        with get_engine().connect() as db:
            self.assertEqual(origin.report(db, 0, int(time.time()) + 10, set())["rows"], [])


class Enabled(OriginBase):
    def test_on_by_default_without_any_setting(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PLANET_ORIGIN_TRACKING", None)
            self.assertTrue(origin.enabled())
        for value in ("0", "false", "off", "no"):
            with patch.dict(os.environ, {"PLANET_ORIGIN_TRACKING": value}):
                self.assertFalse(origin.enabled(), value)

    def test_no_notice_banner_or_consent_text_on_the_screens(self):
        for lang in LANGUAGES:
            messages = json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))
            for path in SCREENS:
                page = self.client.get(f"{path}?{UTM}&lang={lang}")
                for marker in ("medicao-aviso", 'action="/medicao-origem"', 'action="/publicidade"',
                               messages["origin.auto_notice"][:40], messages["ads.notice"][:40]):
                    self.assertNotIn(marker, page.text, (lang, path, marker))

    def test_campaign_link_counts_and_reaches_the_account_without_cookies(self):
        r = self.client.get(f"/assinatura/escolher?plano=free&{UTM}", follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertTrue(r.headers["location"].startswith("/conta/cadastro?utm_source=instagram"))
        self.assertEqual(self.visits(), 0)           # the redirect itself is not counted
        account = self.from_campaign()
        self.assertEqual(self.visits(), 1)           # the sign-up page, once per arrival
        row = self.origin_of(account)
        self.assertEqual((row["source"], row["medium"], row["campaign"], row["content"], row["ref"]),
                         ("instagram", "social", "lancamento", "reel1", "amigo"))
        self.assertEqual(row["first_visit"], origin.today())
        self.assertNotIn("planet_origin", " ".join(self.client.cookies.keys()))
        with get_engine().connect() as db:
            columns = {c[1] for c in db.exec_driver_sql("PRAGMA table_info(account_origin)")}
            visit_columns = {c[1] for c in db.exec_driver_sql("PRAGMA table_info(origin_visits_daily)")}
        for forbidden in ("ip", "user_agent", "agent", "email", "token"):
            self.assertFalse(any(forbidden in c for c in columns | visit_columns), forbidden)

    def test_without_campaign_nothing_is_recorded(self):
        self.client.get("/conta/cadastro")
        self.assertEqual(self.visits(), 0)
        self.assertIsNone(self.origin_of(self.signup()))

    def test_opting_out_stops_and_erases(self):
        account = self.from_campaign()
        self.assertIsNotNone(self.origin_of(account))
        r = self.turn_off()                          # signed in by the sign-up cookie
        self.assertEqual(r.status_code, 303)
        self.assertEqual(r.headers["location"], "/preferencias-privacidade")
        self.assertIn("planet_origin_consent=0.v2.", r.headers.get("set-cookie", ""))
        self.assertIsNone(self.origin_of(account))
        before = self.visits()
        self.client.get(f"/conta/cadastro?{UTM}")
        self.assertEqual(self.visits(), before)
        self.assertNotIn("utm_source", self.client.get(f"/assinatura/escolher?plano=free&{UTM}",
                                                       follow_redirects=False).headers["location"])
        self.assertIsNone(self.origin_of(self.signup(query=UTM)))
        page = self.client.get("/preferencias-privacidade?lang=pt-BR")
        self.assertIn("desativou", page.text)
        r = self.client.post("/medicao-origem", data={"choice": "on"}, follow_redirects=False)
        self.assertIn("planet_origin_consent=", r.headers.get("set-cookie", ""))
        self.assertIn("Max-Age=0", r.headers.get("set-cookie", ""))

    def test_cookie_of_the_earlier_version_is_deleted(self):
        self.client.cookies.set("planet_origin", "utm_source=x&d=2026-12-01")
        cookies = self.client.get("/").headers.get_list("set-cookie")
        self.assertTrue(any(c.startswith('planet_origin=""') and "Max-Age=0" in c for c in cookies))

    def test_preferences_page_in_the_footer_in_all_languages(self):
        for lang in LANGUAGES:
            messages = json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))
            page = self.client.get(f"/privacidade?lang={lang}")
            self.assertIn('href="/preferencias-privacidade"', page.text, lang)
            self.assertIn(messages["privacy_prefs.title"], page.text, lang)
            prefs = self.client.get(f"/preferencias-privacidade?lang={lang}")
            self.assertEqual(prefs.status_code, 200)
            self.assertIn(messages["origin.title"], prefs.text, lang)
            self.assertIn(messages["origin.status.on"], prefs.text, lang)
        self.assertIn('dir="rtl"', self.client.get("/preferencias-privacidade?lang=ar").text)
        for old in ("/medicao-origem", "/publicidade"):
            r = self.client.get(old, follow_redirects=False)
            self.assertEqual((r.status_code, r.headers["location"]), (303, "/preferencias-privacidade"))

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
        self.assertIn('action="/conta/cadastro?utm_campaign=ok"', page.text)
        r = self.client.post("/medicao-origem", data={"choice": "off", "next": "//evil.example"}, follow_redirects=False)
        self.assertEqual(r.headers["location"], "/")
        self.assertEqual(self.client.post("/medicao-origem", data={"choice": "maybe"}).status_code, 422)
        row = self.origin_of(self.signup(TestClient(fixture.app, base_url="https://testserver", headers=fixture.ORIGIN),
                                         query="utm_source=%3Cx%3E&utm_campaign=ok"))
        self.assertEqual((row["source"], row["campaign"]), ("", "ok"))

    def test_no_third_party_script_is_added(self):
        page = self.client.get(f"/conta/cadastro?{UTM}").text
        self.assertNotIn("dataLayer", page)
        self.assertNotIn("analytics.tiktok.com", page)

    def test_report_crosses_user_origin_and_active_subscription(self):
        fresh = lambda: TestClient(fixture.app, base_url="https://testserver", headers=fixture.ORIGIN)
        a, b = self.from_campaign(fresh()), self.from_campaign(fresh())
        plain = self.signup(TestClient(fixture.app, base_url="https://testserver", headers=fixture.ORIGIN))
        fixture.grant_fixture_subscription(a, "plus_monthly")
        now = int(time.time())
        with get_engine().connect() as db:
            active = {r["account_id"] for r in __import__("plantia.api.owner", fromlist=["_active"])._active(db, now)}
            data = origin.report(db, now - 3600, now + 3600, active)
        self.assertIn(a, active)
        self.assertNotIn(plain, active)
        self.assertEqual(data["totals"], {"visits": 2, "signups": 2, "subscribers": 1})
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
        self.from_campaign()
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
        with patch.dict(os.environ, {"PLANET_ORIGIN_TRACKING": "0"}):
            self.assertIn("desligada", admin.get("/admin/central/marketing").text)

    def test_account_deletion_removes_origin_by_cascade(self):
        account = self.from_campaign()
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
            for gone in ("origin.notice", "origin.accept", "origin.footer_link", "ads.footer_link"):  # ads.signup_optin: caixa facultativa do cadastro (21/12)
                self.assertNotIn(gone, messages, (lang, gone))

    def test_privacy_policy_explains_the_internal_measurement_in_twelve_languages(self):
        for path in sorted((LOCALES / "legal").glob("*.json")):
            sections = json.loads(path.read_text(encoding="utf-8"))["privacy"]["sections"]
            titles = [t for t, _ in sections]
            internal = [b for t, b in sections if "TikTok" not in t and "utm_campaign" in b]
            self.assertEqual(len(internal), 1, path.name)
            self.assertIn("LGPD", internal[0], path.name)           # legitimate interest, art. 7 IX
            self.assertRegex(internal[0], r"\(f\)|lit\. f", path.name)  # GDPR art. 6(1)(f), local notation
            self.assertLess(titles.index(next(t for t, b in sections if b == internal[0])),
                            titles.index(next(t for t in titles if "TikTok" in t)), path.name)

    def test_stylesheet_wraps_for_narrow_screens(self):
        css = (LOCALES.parent / "static" / "css" / "medicao.css").read_text(encoding="utf-8")
        self.assertIn("flex-wrap: wrap", css)
        self.assertIn("overflow-wrap", css)
        self.assertNotRegex(css, r"min-width:\s*\d{3,}px")


class ConsentRecordTest(unittest.TestCase):
    def test_opt_out_cookie_records_version_and_day(self):
        from starlette.responses import Response
        response = Response()
        request = type("R", (), {"state": type("S", (), {"account_id": None})()})()
        origin.decide(response, request, False)
        self.assertRegex(response.headers.get("set-cookie", ""), r"planet_origin_consent=0\.v2\.20[0-9]{6}")

    def test_buttons_have_equal_weight(self):
        with open("plantia/templates/privacy_preferences.html", encoding="utf-8") as f:
            self.assertNotIn("btn-primary", f.read())


if __name__ == "__main__":
    unittest.main()
