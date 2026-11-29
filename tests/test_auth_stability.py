"""Account recovery and browser session regressions on an isolated database."""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture


class AuthStability(unittest.TestCase):
    def setUp(self):
        self.api = TestClient(fixture.app, base_url="https://testserver")
        self.headers = fixture.ORIGIN
        with fixture.get_engine().begin() as db:
            db.execute(text("DELETE FROM rate_windows"))
        config = patch.dict("os.environ", {"PLANET_REQUIRE_VERIFIED_EMAIL": "1"})
        config.start()
        self.addCleanup(config.stop)

    def test_failed_resend_preserves_code_verification_sets_secure_session_and_logout_revokes_it(self):
        email = "stability-verification@example.com"
        data = {"email": email, "password": fixture.PASSWORD}
        sender_path = "plantia.accounts.send_verification"
        with patch(sender_path) as sender:
            self.assertEqual(self.api.post("/conta/cadastro", data=data, headers=self.headers).status_code, 202)
            code = sender.call_args.args[1]
        error = fixture.accounts.ResendDeliveryError("sender_domain_unverified", 403)
        with patch(sender_path, side_effect=error) as sender:
            self.assertEqual(self.api.post("/conta/reenviar", data={"email": email}, headers=self.headers).status_code, 202)
            rejected = sender.call_args.args[1]
        self.assertEqual(self.api.post("/conta/verificar", data={"token": rejected, "password": fixture.PASSWORD},
                                      headers=self.headers).status_code, 400)
        verified = self.api.post("/conta/verificar", data={"token": code, "password": fixture.PASSWORD},
                                 headers=self.headers, follow_redirects=False)
        self.assertEqual(verified.status_code, 303)
        self.assertEqual(verified.headers["location"], "/")
        self.assertIn("HttpOnly", verified.headers["set-cookie"])
        self.assertIn("Secure", verified.headers["set-cookie"])
        token = self.api.cookies.get("planet_session")
        self.assertEqual(self.api.get("/api/assinatura").status_code, 200)
        self.assertEqual(self.api.post("/conta/sair", headers=self.headers).status_code, 200)
        self.assertIsNone(fixture.accounts.account_for(token))
        self.assertEqual(self.api.get("/api/assinatura").status_code, 401)
        signed = self.api.post("/conta/entrar", data=data, headers=self.headers, follow_redirects=False)
        self.assertEqual(signed.status_code, 303)
        self.assertEqual(signed.headers["location"], "/")

    def test_password_recovery_survives_provider_rejection(self):
        email = "stability-recovery@example.com"
        fixture.accounts.register(email, fixture.PASSWORD)
        with patch.object(fixture.accounts, "send_recovery") as sender:
            self.api.post("/api/auth/recover", data={"email": email}, headers=self.headers)
            code = sender.call_args.args[1]
        error = fixture.accounts.ResendDeliveryError("authentication", 401)
        with patch.object(fixture.accounts, "send_recovery", side_effect=error):
            self.api.post("/api/auth/recover", data={"email": email}, headers=self.headers)
        response = self.api.post("/api/auth/reset", data={"token": code, "password": fixture.NEW_PASSWORD},
                                 headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(fixture.accounts.login(email, fixture.PASSWORD))
        self.assertIsNotNone(fixture.accounts.login(email, fixture.NEW_PASSWORD))
