"""Verification email on staging: re-registration, service logs and diagnostics.

Resend is simulated: no request leaves the process.
"""

import html
import io
import json
import logging
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from plantia import accounts, google_login
from plantia.config import configure_service_logging
from plantia.database import get_engine

ENV = {"PLANET_REQUIRE_VERIFIED_EMAIL": "1", "PLANET_RESEND_API_KEY": "re_DoNotPrintThisKey",
       "PLANET_RESEND_FROM": "PLANET-IA <verify@mail.example.com>"}


class FakeResend:
    sent = []
    payloads = []
    status = 200
    body = b'{"id":"fixture"}'

    def __init__(self, host, timeout=None):
        self.host = host

    def request(self, method, path, body=None, headers=None):
        if body is not None:
            FakeResend.sent.append(json.loads(body)["to"])
            FakeResend.payloads.append(json.loads(body))

    def getresponse(self):
        outer = self

        class Response:
            status = outer.status

            def read(self, size=-1):
                return outer.body

            def close(self):
                pass
        return Response()

    def close(self):
        pass


class Registration(unittest.TestCase):
    def setUp(self):
        FakeResend.sent, FakeResend.status, FakeResend.body = [], 200, b'{"id":"fixture"}'
        FakeResend.payloads = []
        for item in (patch.dict(os.environ, ENV), patch.object(accounts, "HTTPSConnection", FakeResend)):
            item.start()
            self.addCleanup(item.stop)
        self.api = TestClient(fixture.app, base_url="https://testserver")
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM rate_windows"))
        self.email = f"cadastro-{os.urandom(4).hex()}@example.com"

    def register(self):
        return self.api.post("/conta/cadastro", data={"email": self.email, "password": fixture.PASSWORD})

    def test_new_account_receives_code_and_a_free_session(self):
        response = self.api.post("/conta/cadastro", data={"email": self.email, "password": fixture.PASSWORD},
                                 follow_redirects=False)
        self.assertEqual((response.status_code, response.headers["location"]), (303, "/conta/verificar?conta=nova&enviado=1"))
        self.assertEqual(FakeResend.sent, [[self.email]])
        self.assertIn("planet_session", response.cookies)
        usage = self.api.get("/api/assinatura").json()["usage"]
        self.assertEqual((usage["tier"], usage["remaining"]), ("free", 3))

    def test_signing_up_again_signs_in_with_the_right_password_only(self):
        self.register()
        fresh = TestClient(fixture.app, base_url="https://testserver")
        again = fresh.post("/conta/cadastro", data={"email": self.email, "password": fixture.PASSWORD},
                           follow_redirects=False)
        self.assertEqual((again.status_code, again.headers["location"]), (303, "/"))
        wrong = TestClient(fixture.app, base_url="https://testserver").post(
            "/conta/cadastro", data={"email": self.email, "password": fixture.NEW_PASSWORD})
        self.assertEqual(wrong.status_code, 409)
        self.assertIn(fixture.catalog("pt-BR")["auth.email_registered"], html.unescape(wrong.text))
        # The first sign-up sends the code; the wrong-password attempt sends the
        # "you already have an account" notice, which carries no code.
        self.assertEqual(FakeResend.sent, [[self.email], [self.email]])
        self.assertEqual(FakeResend.payloads[1]["subject"],
                         "PLANET-IA · " + fixture.catalog("pt-BR")["auth.exists_subject"])
        self.assertEqual(self.api.post("/conta/reenviar", data={"email": self.email}, headers=fixture.ORIGIN).status_code, 202)
        self.assertEqual(len(FakeResend.sent), 3)

    def test_verified_account_signs_in_and_gets_no_email(self):
        self.register()
        with get_engine().begin() as db:
            db.execute(text("UPDATE accounts SET email_verified=1 WHERE email=:e"), {"e": self.email})
        FakeResend.sent.clear()
        response = TestClient(fixture.app, base_url="https://testserver").post(
            "/conta/cadastro", data={"email": self.email, "password": fixture.PASSWORD}, follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(FakeResend.sent, [])

    def test_sign_ups_from_one_network_are_limited(self):
        statuses = []
        for index in range(accounts.REGISTRATIONS_PER_IP_HOUR + 1):
            # Behind the platform proxy, which appends the visitor's public address.
            client = TestClient(fixture.app, base_url="https://testserver", client=("10.0.0.5", 50000))
            client.headers["X-Forwarded-For"] = "9.9.9.40"
            statuses.append(client.post("/conta/cadastro", data={
                "email": f"limit-{index}-{self.email}", "password": fixture.PASSWORD}).status_code)
        self.assertEqual(statuses, [200] * accounts.REGISTRATIONS_PER_IP_HOUR + [429])
        with get_engine().connect() as db:
            created = db.execute(text("SELECT count(*) FROM accounts WHERE email LIKE :e"),
                                 {"e": f"limit-%-{self.email}"}).scalar_one()
        self.assertEqual(created, accounts.REGISTRATIONS_PER_IP_HOUR)
        # Another visitor behind the same proxy is not affected.
        other = TestClient(fixture.app, base_url="https://testserver", client=("10.0.0.5", 50000))
        other.headers["X-Forwarded-For"] = "9.9.9.41"
        self.assertEqual(other.post("/conta/cadastro", data={
            "email": f"other-{self.email}", "password": fixture.PASSWORD}).status_code, 200)

    def test_unidentified_addresses_fall_back_to_the_service_limit(self):
        # If the proxy hid every visitor, a per-address limit would throttle everyone.
        for index in range(accounts.REGISTRATIONS_PER_IP_HOUR + 2):
            self.assertEqual(TestClient(fixture.app, base_url="https://testserver").post("/conta/cadastro", data={
                "email": f"hidden-{index}-{self.email}", "password": fixture.PASSWORD}).status_code, 200)
        with get_engine().begin() as db:
            db.execute(text("UPDATE rate_windows SET hits=:limit WHERE bucket='register-service'"),
                       {"limit": accounts.REGISTRATIONS_SERVICE_HOUR})
        self.assertEqual(TestClient(fixture.app, base_url="https://testserver").post("/conta/cadastro", data={
            "email": f"hidden-last-{self.email}", "password": fixture.PASSWORD}).status_code, 429)

    def test_resend_stays_rate_limited(self):
        self.register()
        for _ in range(3):
            self.assertEqual(self.api.post("/conta/reenviar", data={"email": self.email}, headers=fixture.ORIGIN).status_code, 202)
        self.assertEqual(len(FakeResend.sent), 3)

    def test_provider_rejection_is_logged_with_its_reason(self):
        FakeResend.status = 403
        FakeResend.body = b'{"message":"You can only send testing emails to your own email address"}'
        with self.assertLogs("plantia.verification_outbox", level="WARNING") as logs:
            self.assertEqual(self.register().status_code, 200)
        self.assertTrue(any("outcome=test_sender_recipient_restricted" in line for line in logs.output))
        self.assertFalse(any(self.email in line or "re_" in line for line in logs.output))


class ExistingAccountSignUp(unittest.TestCase):
    """Signing up with an address that already has an account."""

    def setUp(self):
        FakeResend.sent, FakeResend.payloads, FakeResend.status, FakeResend.body = [], [], 200, b'{"id":"fixture"}'
        for item in (patch.dict(os.environ, ENV), patch.object(accounts, "HTTPSConnection", FakeResend)):
            item.start()
            self.addCleanup(item.stop)
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM rate_windows"))
        self.email = f"existente-{os.urandom(4).hex()}@example.com"
        accounts.register(self.email, fixture.PASSWORD)
        with get_engine().begin() as db:
            db.execute(text("UPDATE accounts SET email_verified=1 WHERE email=:e"), {"e": self.email})
        self.messages = fixture.catalog("pt-BR")

    def attempt(self, path="/conta/cadastro", password=fixture.NEW_PASSWORD):
        return TestClient(fixture.app, base_url="https://testserver").post(
            path, data={"email": self.email, "password": password}, headers={"Accept-Language": "pt-BR"})

    def verification_codes(self):
        with get_engine().connect() as db:
            return db.execute(text("""SELECT count(*) FROM account_tokens t JOIN accounts a ON a.id=t.account_id
                WHERE a.email=:e AND t.purpose=:p"""), {"e": self.email, "p": accounts.VERIFICATION_PURPOSE}).scalar_one()

    def test_page_guides_to_the_existing_account_and_sends_a_notice_without_code(self):
        with patch.object(google_login, "client_id", return_value="fixture.apps.googleusercontent.com"):
            response = self.attempt()
        self.assertEqual(response.status_code, 409)
        page = html.unescape(response.text)
        for key in ("auth.email_registered", "auth.exists_notice_sent", "auth.login_button",
                    "Recover password", "google.continue"):
            self.assertIn(self.messages[key], page)
        self.assertIn('href="/conta/entrar"', page)
        self.assertIn('href="/conta/recuperar"', page)
        self.assertIn('/conta/google"', page)
        self.assertNotIn('action="/conta/cadastro"', page)
        self.assertNotIn(self.messages["privacy.sent"], page)
        self.assertNotIn(self.messages["privacy.sent_later"], page)
        self.assertEqual(FakeResend.sent, [[self.email]])
        notice = FakeResend.payloads[0]
        self.assertEqual(notice["subject"], "PLANET-IA · " + self.messages["auth.exists_subject"])
        self.assertIn("https://testserver/conta/entrar", notice["text"])
        self.assertIn("https://testserver/conta/recuperar", notice["text"])
        self.assertEqual(notice.get("reply_to"), "planetia.contato@gmail.com")
        self.assertNotRegex(notice["text"], r"\b[0-9]{6}\b")
        self.assertEqual(self.verification_codes(), 0)

    def test_notice_is_limited_and_the_page_stops_claiming_it(self):
        self.assertIn(self.messages["auth.exists_notice_sent"], html.unescape(self.attempt().text))
        for _ in range(3):
            again = self.attempt()
            self.assertEqual(again.status_code, 409)
            self.assertIn(self.messages["auth.email_registered"], html.unescape(again.text))
            self.assertNotIn(self.messages["auth.exists_notice_sent"], html.unescape(again.text))
        self.assertEqual(len(FakeResend.sent), accounts.ACCOUNT_NOTICE_PER_EMAIL_HOUR)

    def test_no_notice_for_suspended_accounts_or_without_a_provider(self):
        with get_engine().begin() as db:
            db.execute(text("UPDATE accounts SET suspended=1 WHERE email=:e"), {"e": self.email})
        self.assertNotIn(self.messages["auth.exists_notice_sent"], self.attempt().text)
        with get_engine().begin() as db:
            db.execute(text("UPDATE accounts SET suspended=0 WHERE email=:e"), {"e": self.email})
        with patch.dict(os.environ, {"PLANET_RESEND_API_KEY": ""}):
            response = self.attempt()
        self.assertEqual(response.status_code, 409)
        self.assertNotIn(self.messages["auth.exists_notice_sent"], response.text)
        self.assertEqual(FakeResend.sent, [])

    def test_api_reply_lists_the_ways_back(self):
        response = self.attempt("/api/auth/register")
        self.assertEqual(response.status_code, 409)
        body = response.json()
        self.assertEqual((body["code"], body["login_url"], body["recover_url"], body["notice_sent"]),
                         ("email_registered", "/conta/entrar", "/conta/recuperar", True))
        self.assertEqual(body["detail"], self.messages["auth.email_registered"])
        self.assertIsNone(body["google_url"])

    def test_right_password_still_signs_in_and_a_new_address_still_gets_a_code(self):
        signed = self.attempt(password=fixture.PASSWORD)
        self.assertEqual(signed.url.path, "/")
        self.assertEqual(FakeResend.sent, [])
        fresh = f"novo-{os.urandom(4).hex()}@example.com"
        created = TestClient(fixture.app, base_url="https://testserver").post(
            "/conta/cadastro", data={"email": fresh, "password": fixture.PASSWORD})
        self.assertIn(self.messages["privacy.sent_later"], created.text)
        self.assertEqual(FakeResend.sent, [[fresh]])
        self.assertRegex(FakeResend.payloads[0]["text"], r"\b[0-9]{6}\b")

    def test_every_language_renders_the_page_and_the_notice(self):
        from plantia.i18n import LANGUAGES
        self.assertEqual(len(LANGUAGES), 12)
        for locale in LANGUAGES:
            with self.subTest(locale=locale):
                with get_engine().begin() as db:
                    db.execute(text("DELETE FROM rate_windows"))
                FakeResend.payloads = []
                response = TestClient(fixture.app, base_url="https://testserver").post(
                    "/conta/cadastro", data={"email": self.email, "password": fixture.NEW_PASSWORD},
                    cookies={"planet_language": locale})
                messages = fixture.catalog(locale)
                page = html.unescape(response.text)
                self.assertIn(messages["auth.login_button"], page)
                self.assertIn(messages["auth.exists_notice_sent"], page)
                self.assertEqual(FakeResend.payloads[-1]["subject"], "PLANET-IA · " + messages["auth.exists_subject"])


class ResendThrottle(unittest.TestCase):
    def test_throttled_resend_says_to_wait_instead_of_promising_a_code(self):
        with patch.dict(os.environ, ENV), patch.object(accounts, "HTTPSConnection", FakeResend):
            with get_engine().begin() as db:
                db.execute(text("DELETE FROM rate_windows"))
            api = TestClient(fixture.app, base_url="https://testserver")
            email = f"aguarde-{os.urandom(4).hex()}@example.com"
            replies = [api.post("/conta/reenviar", data={"email": email}).text for _ in range(3)]
        messages = fixture.catalog("pt-BR")
        self.assertIn(messages["privacy.sent"], replies[0])
        self.assertNotIn(messages["privacy.sent"], replies[2])
        self.assertIn(messages["privacy.wait_resend"], replies[2])


class ServiceLogging(unittest.TestCase):
    def test_info_outcomes_reach_the_service_log_once(self):
        logger = logging.getLogger("plantia")
        state = (logger.level, logger.propagate, list(logger.handlers))
        try:
            configure_service_logging()
            configure_service_logging()
            handlers = [h for h in logger.handlers if getattr(h, "_planet_service", False)]
            self.assertEqual(len(handlers), 1)
            stream = io.StringIO()
            handlers[0].setStream(stream)
            logging.getLogger("plantia.verification_outbox").info(
                "PLANET-IA verification outcome=provider_accepted request=x http_status=-")
            self.assertIn("outcome=provider_accepted", stream.getvalue())
        finally:
            logger.level, logger.propagate = state[0], state[1]
            logger.handlers[:] = state[2]


class Diagnostics(unittest.TestCase):
    def test_email_report_names_settings_without_values(self):
        from scripts.payment_diagnostics import email_report
        with patch.dict(os.environ, ENV), get_engine().connect() as db:
            report = email_report(db)
        self.assertTrue(report["configured"])
        self.assertEqual(report["sender_domain"], "mail.example.com")
        self.assertFalse(report["resend_test_sender"])
        self.assertNotIn("DoNotPrintThisKey", json.dumps(report))
        with patch.dict(os.environ, {"PLANET_RESEND_FROM": "onboarding@resend.dev", "PLANET_RESEND_API_KEY": ""}), \
                get_engine().connect() as db:
            report = email_report(db)
        self.assertTrue(report["resend_test_sender"])
        self.assertEqual(report["missing"], ["PLANET_RESEND_API_KEY"])
        self.assertFalse(report["configured"])


class EmailCheck(unittest.TestCase):
    GOOD = {**ENV, "PLANET_PUBLIC_ORIGIN": "https://staging.example.com", "RAILWAY_PUBLIC_DOMAIN": "staging.example.com"}

    def test_settings_report_names_each_misconfiguration_without_values(self):
        from scripts.email_check import settings_report
        self.assertEqual(settings_report(self.GOOD)["problems"], [])
        cases = {
            "aspas": {"PLANET_RESEND_FROM": '"PLANET-IA <verify@mail.example.com>"'},
            "re_": {"PLANET_RESEND_API_KEY": " 're_abc' "},
            "resend.dev": {"PLANET_RESEND_FROM": "onboarding@resend.dev"},
            "difere": {"PLANET_PUBLIC_ORIGIN": "https://other.example.com"},
            "https": {"PLANET_PUBLIC_ORIGIN": "http://staging.example.com"},
            "não é 1": {"PLANET_REQUIRE_VERIFIED_EMAIL": "0"},
        }
        for marker, change in cases.items():
            report = settings_report({**self.GOOD, **change})
            self.assertTrue(any(marker in item for item in report["problems"]), (marker, report))
            self.assertNotIn("DoNotPrintThisKey", json.dumps(report))

    def test_domain_status_and_test_send(self):
        from scripts import email_check
        FakeResend.status, FakeResend.body = 200, json.dumps(
            {"data": [{"name": "mail.example.com", "status": "pending", "region": "us-east-1"}]}).encode()
        FakeResend.sent = []
        with patch.dict(os.environ, self.GOOD), patch.object(email_check, "HTTPSConnection", FakeResend), \
                patch.object(accounts, "HTTPSConnection", FakeResend), \
                patch("sys.stdout", new_callable=io.StringIO) as out:
            code = email_check.main(["--send", "dest@example.com"])
        report = json.loads(out.getvalue())
        self.assertEqual(code, 1)
        self.assertIn("Domínio mail.example.com na Resend com status pending", report["problems"])
        self.assertEqual(report["test_email"], {"sent": True, "reason": "provider_accepted"})
        self.assertEqual(FakeResend.sent, [["dest@example.com"]])
        FakeResend.status, FakeResend.body = 401, b'{"name":"restricted_api_key"}'
        with patch.object(email_check, "HTTPSConnection", FakeResend):
            self.assertIn("só de envio", email_check.resend_domains("re_x")["reason"])


if __name__ == "__main__":
    unittest.main()
