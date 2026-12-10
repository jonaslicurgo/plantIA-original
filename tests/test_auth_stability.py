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

    def test_signup_and_resend_report_invalid_fields_without_calling_resend(self):
        headers = {**self.headers, "Accept-Language": "pt-BR"}
        messages = fixture.catalog("pt-BR")
        cases = (
            ("/api/auth/register", {"email": "invalid", "password": fixture.PASSWORD}, "auth.invalid_email"),
            ("/api/auth/register", {"email": "signup-validation@example.com", "password": "short"}, "auth.password_length"),
            ("/api/auth/resend-verification", {"email": "invalid"}, "auth.invalid_email"),
        )
        with patch("plantia.accounts.send_verification") as sender:
            for path, data, key in cases:
                with self.subTest(path=path, key=key):
                    response = self.api.post(path, data=data, headers=headers)
                    self.assertEqual(response.status_code, 400)
                    self.assertEqual(response.json()["detail"], messages[key])
            sender.assert_not_called()

    def test_first_code_is_sent_at_signup_when_confirmation_is_only_required_later(self):
        # Production runs without PLANET_REQUIRE_VERIFIED_EMAIL: the first code must still go out.
        with patch.dict("os.environ", {"PLANET_REQUIRE_VERIFIED_EMAIL": ""}), \
                patch("plantia.accounts.send_verification") as sender, \
                patch("plantia.accounts.send_recovery") as recovery:
            for index, locale in enumerate(fixture.LANGUAGES):
                with self.subTest(locale=locale):
                    with fixture.get_engine().begin() as db:
                        db.execute(text("DELETE FROM rate_windows"))
                    email = f"first-code-{index}-{locale.lower()}@example.com"
                    headers = {**self.headers, "Accept-Language": locale}
                    sender.reset_mock()
                    result = self.api.post("/conta/cadastro", data={"email": email, "password": fixture.PASSWORD},
                                           headers=headers, follow_redirects=False)
                    self.assertEqual(result.headers["location"], "/conta/verificar?conta=nova&enviado=1")
                    sender.assert_called_once()
                    self.assertEqual((sender.call_args.args[0], sender.call_args.args[2]), (email, locale))
                    code = sender.call_args.args[1]
                    page = self.api.get("/conta/verificar?conta=nova&enviado=1", headers=headers).text
                    self.assertIn(fixture.catalog(locale)["privacy.sent_later"].split("{")[0][:20], page)
                    # A second signup attempt or reload never sends a duplicate code.
                    self.api.post("/conta/cadastro", data={"email": email, "password": fixture.PASSWORD},
                                  headers=headers, follow_redirects=False)
                    sender.assert_called_once()
                    self.api.cookies.clear()
                    self.assertEqual(self.api.post("/conta/reenviar", data={"email": email}, headers=headers).status_code, 202)
                    self.assertEqual(sender.call_count, 2)
                    verified = self.api.post("/conta/verificar", headers=headers, follow_redirects=False,
                                             data={"email": email, "password": fixture.PASSWORD, "token": code})
                    self.assertEqual(verified.status_code, 303)
                    self.api.cookies.clear()
                    self.assertEqual(self.api.post("/conta/recuperar", data={"email": email}, headers=headers).status_code, 200)
                    self.assertEqual(recovery.call_args.args[0], email)
                    self.assertEqual(recovery.call_args.args[2], locale)
                    self.api.cookies.clear()

    def test_delayed_first_email_can_verify_after_successful_resends(self):
        email = "verification-delayed-first@example.com"
        data = {"email": email, "password": fixture.PASSWORD}
        with patch("plantia.accounts.send_verification") as sender:
            result = self.api.post("/conta/cadastro", data=data, headers=self.headers, follow_redirects=False)
            self.assertEqual((result.status_code, result.headers["location"]), (303, "/conta/verificar?conta=nova&enviado=1"))
            original = sender.call_args.args[1]
            self.assertEqual(self.api.post("/conta/reenviar", data={"email": email},
                                           headers=self.headers).status_code, 202)
            newest = sender.call_args.args[1]
            # Signing in no longer depends on the email: no new code is sent.
            self.assertEqual(self.api.post("/conta/entrar", data=data, headers=self.headers,
                                           follow_redirects=False).status_code, 303)
            self.assertEqual(sender.call_count, 2)
        self.assertNotEqual(original, newest)
        result = self.api.post("/conta/verificar", data={**data, "email": " " + email.upper() + " ",
                                                        "token": original},
                               headers=self.headers, follow_redirects=False)
        self.assertEqual(result.status_code, 303)
        self.assertEqual(result.headers["location"], "/?aviso=email_confirmado")
        usage = self.api.get("/api/assinatura").json()["usage"]
        self.assertEqual((usage["tier"], usage["remaining"]), ("free", 3))
        self.assertEqual(self.api.post("/conta/verificar", data={**data, "token": newest},
                                       headers=self.headers).status_code, 400)

    def test_failed_resend_preserves_code_verification_sets_secure_session_and_logout_revokes_it(self):
        email = "stability-verification@example.com"
        data = {"email": email, "password": fixture.PASSWORD}
        self.assertEqual(self.api.get("/assinatura/escolher?plano=plus_annual", follow_redirects=False).status_code, 303)
        sender_path = "plantia.accounts.send_verification"
        with patch(sender_path) as sender:
            self.assertEqual(self.api.post("/conta/cadastro", data=data, headers=self.headers).status_code, 200)
            code = sender.call_args.args[1]
        self.assertRegex(code, r"^[0-9]{6}$")
        with fixture.get_engine().connect() as db:
            stored = db.execute(text("SELECT digest, expires FROM account_tokens WHERE purpose='verify6' AND account_id=(SELECT id FROM accounts WHERE email=:email)"), {"email": email}).first()
        self.assertEqual(len(stored.digest), 64)
        self.assertNotEqual(stored.digest, fixture.accounts.digest(code))
        from time import time
        self.assertIn(stored.expires - int(time()), range(895, 901))
        error = fixture.accounts.ResendDeliveryError("sender_domain_unverified", 403)
        with patch(sender_path, side_effect=error) as sender:
            self.assertEqual(self.api.post("/conta/reenviar", data={"email": email}, headers=self.headers).status_code, 202)
            rejected = sender.call_args.args[1]
        self.assertEqual(self.api.post("/conta/verificar", data={"email": email, "token": rejected, "password": fixture.PASSWORD},
                                      headers=self.headers).status_code, 400)
        verified = self.api.post("/conta/verificar", data={"email": email, "token": code, "password": fixture.PASSWORD},
                                 headers=self.headers, follow_redirects=False)
        self.assertEqual(verified.status_code, 303)
        self.assertEqual(verified.headers["location"], "/assinatura?plano=plus_annual&aviso=email_confirmado#planos")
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

    def test_verified_legacy_account_signs_in_after_schema_initialization_without_email(self):
        email = "stability-legacy-verified@example.com"
        password = "legacy-pass"
        self.assertTrue(fixture.accounts.register(email, password))
        with fixture.get_engine().begin() as db:
            db.execute(text("UPDATE accounts SET email_verified=1 WHERE email=:email"), {"email": email})
        fixture.accounts.initialize_accounts()
        with patch.object(fixture.accounts, "send_verification") as sender:
            response = self.api.post("/conta/entrar", data={"email": email, "password": password},
                                     headers=self.headers, follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/")
        self.assertEqual(self.api.get("/api/assinatura").status_code, 200)
        sender.assert_not_called()

    def test_unconfirmed_login_gets_a_free_session_without_sending_email(self):
        email = "stability-pending-login@example.com"
        password = "legacy-pass"
        self.assertTrue(fixture.accounts.register(email, password))
        data = {"email": email, "password": password}
        with patch.object(fixture.accounts, "send_verification") as sender:
            signed = self.api.post("/conta/entrar", data=data, headers=self.headers, follow_redirects=False)
            api = TestClient(fixture.app, base_url="https://testserver").post("/api/auth/login", data=data)
        sender.assert_not_called()
        self.assertEqual((signed.status_code, signed.headers["location"]), (303, "/"))
        self.assertEqual(api.status_code, 200)
        usage = self.api.get("/api/assinatura").json()["usage"]
        self.assertEqual((usage["tier"], usage["remaining"]), ("free", 3))
        page = self.api.get("/conta/verificar")
        self.assertIn(f'value="{email}"', page.text)
        self.assertIn('href="/"', page.text)

    def test_code_from_an_interrupted_delivery_still_confirms_later(self):
        email = "stability-interrupted-delivery@example.com"
        password = fixture.PASSWORD
        self.assertTrue(fixture.accounts.register(email, password))
        orphan = fixture.accounts.issue_verification(email)
        data = {"email": email, "password": password}
        self.assertEqual(self.api.post("/conta/entrar", data=data, headers=self.headers,
                                       follow_redirects=False).status_code, 303)
        fixture.accounts.initialize_accounts()
        confirmed = self.api.post("/conta/verificar", data={**data, "token": orphan},
                                  headers=self.headers, follow_redirects=False)
        self.assertEqual(confirmed.status_code, 303)
        session = self.api.cookies.get("planet_session")
        fixture.accounts.initialize_accounts()
        self.assertIsNotNone(fixture.accounts.account_for(session))
        self.assertTrue(fixture.accounts.verified(fixture.accounts.account_for(session)))

    def test_resend_transport_retry_reuses_key_and_message(self):
        error = fixture.accounts.ResendDeliveryError("connection_timeout")
        with patch.object(fixture.accounts, "send_email", side_effect=[error, None]) as sender:
            fixture.accounts.send_verification("retry@example.com", "012345", "pt-BR")
        first, second = sender.call_args_list
        self.assertEqual(first, second)
        self.assertTrue(first.kwargs["idempotency_key"].startswith("planet-verification-"))

    def test_verification_is_bound_to_email_and_limits_attempts(self):
        email = "attempt-limit@example.com"
        fixture.accounts.register(email, fixture.PASSWORD)
        code = fixture.accounts.issue_verification(email)
        with self.subTest("wrong email"):
            response = self.api.post("/api/auth/verify", data={"email": "unrelated@example.com",
                                     "token": code, "password": fixture.PASSWORD})
            self.assertEqual(response.status_code, 400)
        for _ in range(6):
            response = self.api.post("/api/auth/verify", data={"email": email,
                                     "token": code, "password": "wrong-password"})
            self.assertEqual(response.status_code, 400)
        response = self.api.post("/api/auth/verify", data={"email": email,
                                 "token": code, "password": fixture.PASSWORD})
        self.assertEqual(response.status_code, 429)
        self.assertFalse(fixture.accounts.verified(fixture.accounts.account_for(fixture.accounts.login(email, fixture.PASSWORD))))

    def test_rate_cleanup_preserves_active_windows_of_different_lengths(self):
        with patch("plantia.accounts.time.time", return_value=1_800_000_001), \
             patch("plantia.accounts.secrets.randbelow", return_value=0):
            self.assertTrue(fixture.accounts.allow_request("fixture:long", 1, 900))
            self.assertTrue(fixture.accounts.allow_request("fixture:short", 1, 60))
            self.assertFalse(fixture.accounts.allow_request("fixture:long", 1, 900))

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
