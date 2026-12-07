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

    def test_new_account_receives_code(self):
        response = self.register()
        self.assertEqual(response.status_code, 202)
        self.assertEqual(FakeResend.sent, [[self.email]])

    def test_signing_up_again_while_unverified_sends_a_new_code_with_the_same_reply(self):
        first = self.register()
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM rate_windows"))
        second = self.register()
        self.assertEqual((first.status_code, second.status_code), (202, 202))
        self.assertEqual(first.text, second.text)
        self.assertEqual(FakeResend.sent, [[self.email], [self.email]])
        # The second code also works, with the password chosen first.
        with get_engine().connect() as db:
            owner = db.execute(text("SELECT id FROM accounts WHERE email=:e"), {"e": self.email}).scalar_one()
            active = db.execute(text("""SELECT count(*) FROM account_tokens WHERE account_id=:o
                AND purpose=:p"""), {"o": owner, "p": accounts.VERIFICATION_PURPOSE}).scalar_one()
        self.assertEqual(active, 2)

    def test_verified_account_gets_the_same_reply_and_no_email(self):
        self.register()
        with get_engine().begin() as db:
            db.execute(text("UPDATE accounts SET email_verified=1 WHERE email=:e"), {"e": self.email})
            db.execute(text("DELETE FROM rate_windows"))
        FakeResend.sent.clear()
        response = self.register()
        self.assertEqual(response.status_code, 202)
        self.assertEqual(FakeResend.sent, [])

    def test_repeated_sign_ups_stay_rate_limited(self):
        for _ in range(4):
            self.assertEqual(self.register().status_code, 202)
        self.assertEqual(len(FakeResend.sent), 2)

    def test_provider_rejection_is_logged_with_its_reason(self):
        FakeResend.status = 403
        FakeResend.body = b'{"message":"You can only send testing emails to your own email address"}'
        with self.assertLogs("plantia.verification_outbox", level="WARNING") as logs:
            self.assertEqual(self.register().status_code, 202)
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
