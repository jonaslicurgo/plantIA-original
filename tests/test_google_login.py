"""Google auth flows with mocked Google transport and isolated application storage."""

from urllib.parse import parse_qs, urlsplit
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from plantia import google_login


CONFIG = {
    "PLANET_GOOGLE_CLIENT_ID": "fixture.apps.googleusercontent.com",
    "PLANET_GOOGLE_CLIENT_SECRET": "fixture-placeholder",
    "PLANET_PUBLIC_ORIGIN": "https://testserver",
    "PLANET_REQUIRE_VERIFIED_EMAIL": "1",
}


class GoogleLogin(unittest.TestCase):
    def setUp(self):
        self.api = TestClient(fixture.app, base_url="https://testserver")
        with fixture.get_engine().begin() as db:
            db.execute(text("DELETE FROM rate_windows"))
        config = patch.dict("os.environ", CONFIG)
        config.start()
        self.addCleanup(config.stop)

    def open_google(self, **kwargs):
        launch = self.api.request(kwargs.pop("method", "GET"), "/conta/google",
                                  follow_redirects=False, **kwargs)
        self.assertEqual(launch.status_code, 303, launch.text)
        url = urlsplit(launch.headers["location"])
        self.assertEqual(url.netloc, "accounts.google.com")
        params = parse_qs(url.query)
        self.assertEqual(params["code_challenge_method"], ["S256"])
        self.assertEqual(params["redirect_uri"], ["https://testserver/conta/google/callback"])
        return params["state"][0], params["nonce"][0]

    def callback(self, state, nonce, subject, email, **extra):
        data = dict(sub=subject, email=email, email_verified=True, nonce=nonce, **extra)
        with patch.object(google_login, "exchange", return_value="opaque-fixture"), \
             patch.object(google_login.id_token, "verify_oauth2_token", return_value=data):
            return self.api.get(google_login.CALLBACK, params={"state": state, "code": "test-code"},
                                follow_redirects=False)

    def test_web_create_reuse_and_require_state_cookie(self):
        for locale in fixture.LANGUAGES:
            for route in ("entrar", "cadastro"):
                page = self.api.get("/conta/" + route, headers={"Accept-Language": locale})
                self.assertIn('href="/conta/google"', page.text)
                self.assertIn(fixture.catalog(locale)["google.continue"], page.text)
        state, nonce = self.open_google()
        other = TestClient(fixture.app, base_url="https://testserver")
        self.assertEqual(other.get(google_login.CALLBACK, params={"state": state, "code": "test-code"}).status_code, 400)
        self.assertEqual(self.callback(state, nonce, "new-fixture", "google-new@example.com").status_code, 303)
        account_id = fixture.accounts.account_for(self.api.cookies.get("planet_session"))
        self.assertTrue(fixture.accounts.verified(account_id))
        self.assertEqual(self.callback(state, nonce, "new-fixture", "google-new@example.com").status_code, 400)
        state, nonce = self.open_google()
        self.assertEqual(self.callback(state, nonce, "new-fixture", "google-new@example.com").status_code, 303)
        self.assertEqual(fixture.accounts.account_for(self.api.cookies.get("planet_session")), account_id)

    def test_existing_account_requires_password_and_preserves_id(self):
        email = "google-existing@example.com"
        fixture.accounts.register(email, fixture.PASSWORD)
        token = fixture.accounts.login(email, fixture.PASSWORD)
        owner = fixture.accounts.account_for(token)
        fixture.grant_fixture_subscription(owner, "plus_monthly")
        state, nonce = self.open_google()
        with self.assertLogs("plantia.api.auth", "WARNING") as logs:
            collision = self.callback(state, nonce, "existing-fixture", email)
        self.assertEqual(collision.status_code, 400)
        self.assertIn("<details open>", collision.text)
        self.assertIn("reason=existing_account_requires_link", logs.output[0])
        self.assertNotIn(email, logs.output[0])
        self.assertFalse(fixture.accounts.verified(owner))
        denied = self.api.post("/conta/google", data={"email": email, "password": "incorrect-fixture"},
                               follow_redirects=False)
        self.assertEqual(denied.status_code, 400)
        link = self.open_google(method="POST", headers=fixture.ORIGIN,
                                data={"email": email, "password": fixture.PASSWORD})
        self.assertEqual(self.callback(*link, "existing-fixture", email).status_code, 303)
        self.assertEqual(fixture.accounts.account_for(self.api.cookies.get("planet_session")), owner)
        self.assertTrue(fixture.accounts.verified(owner))
        self.assertEqual(self.api.get("/api/assinatura").json()["usage"]["tier"], "plus")

    def test_alias_host_redirects_before_setting_state_cookie(self):
        alias = TestClient(fixture.app, base_url="https://alias.example.com")
        page = alias.get("/conta/entrar")
        self.assertIn('href="https://testserver/conta/google"', page.text)
        response = alias.get("/conta/google", follow_redirects=False)
        self.assertEqual(response.headers["location"], "https://testserver/conta/google")
        self.assertNotIn("set-cookie", response.headers)

    def test_exchange_logs_only_a_known_provider_reason(self):
        state, _ = self.open_google()
        with patch.object(google_login.requests, "post") as post, self.assertLogs("plantia.api.auth", "WARNING") as logs:
            reply = post.return_value.__enter__.return_value
            reply.status_code = 401
            reply.json.return_value = {"error": "invalid_client", "error_description": "private-fixture"}
            result = self.api.get(google_login.CALLBACK, params={"state": state, "code": "private-fixture"})
        self.assertEqual(result.status_code, 400)
        self.assertIn("step=callback reason=invalid_client", logs.output[0])
        self.assertNotIn("private-fixture", logs.output[0])

    def test_android_validates_nonce_verified_email_and_replay(self):
        for invalid in ("nonce", "email", None):
            flow = self.api.post("/api/auth/google/start").json()
            claims = {"sub": "android-fixture", "nonce": flow["nonce"], "email_verified": True,
                      "email": "google-android@example.com"}
            if invalid == "nonce":
                claims["nonce"] = "wrong"
            if invalid == "email":
                claims["email_verified"] = False
            data = {"state": flow["state"], "credential": "opaque-fixture"}
            with patch.object(google_login.id_token, "verify_oauth2_token", return_value=claims) as verify:
                result = self.api.post("/api/auth/google", data=data)
                self.assertEqual(result.status_code, 400 if invalid else 200, result.text)
                self.assertEqual(verify.call_args.kwargs["audience"], CONFIG["PLANET_GOOGLE_CLIENT_ID"])
                self.assertEqual(self.api.post("/api/auth/google", data=data).status_code, 400)
                if not invalid:
                    self.assertTrue(fixture.accounts.verified(result.json()["account_id"]))
