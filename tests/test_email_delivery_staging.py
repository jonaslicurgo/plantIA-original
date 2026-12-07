"""Verification email on staging: re-registration, service logs and diagnostics.

Resend is simulated: no request leaves the process.
"""

import io
import json
import logging
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from plantia import accounts
from plantia.config import configure_service_logging
from plantia.database import get_engine

ENV = {"PLANET_REQUIRE_VERIFIED_EMAIL": "1", "PLANET_RESEND_API_KEY": "re_DoNotPrintThisKey",
       "PLANET_RESEND_FROM": "PLANET-IA <verify@mail.example.com>"}


class FakeResend:
    sent = []
    status = 200
    body = b'{"id":"fixture"}'

    def __init__(self, host, timeout=None):
        self.host = host

    def request(self, method, path, body=None, headers=None):
        if body is not None:
            FakeResend.sent.append(json.loads(body)["to"])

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
        self.assertIn(fixture.catalog("pt-BR")["auth.email_registered"], wrong.text)
        # Only the first sign-up sends a code; "resend" sends a new one.
        self.assertEqual(FakeResend.sent, [[self.email]])
        self.assertEqual(self.api.post("/conta/reenviar", data={"email": self.email}, headers=fixture.ORIGIN).status_code, 202)
        self.assertEqual(FakeResend.sent, [[self.email], [self.email]])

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
