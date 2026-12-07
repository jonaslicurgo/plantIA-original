"""Free plan right after sign-up; confirmed email before any paid plan or support message;
free-quota protection for unconfirmed accounts; client address behind the platform proxy."""

from io import BytesIO
import os
from itertools import count
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import text

import test_regression as fixture
from plantia import accounts, commercial, google_login
from plantia.api import commercial as commercial_api
from plantia.database import get_engine
from plantia.security import PURCHASE_ROUTES, client_ip
from plantia.services import ai_meter

VERIFY = {"PLANET_REQUIRE_VERIFIED_EMAIL": "1"}
COLORS = count(1)


def unique_photo():
    shade = next(COLORS)
    buffer = BytesIO()
    # Random pixels: distinct prepared images, so the identification cache never answers.
    Image.frombytes("RGB", (32, 32), os.urandom(32 * 32 * 3)).save(buffer, "JPEG")
    return {"file": (f"leaf-{shade}.jpg", buffer.getvalue(), "image/jpeg")}


def identification():
    return patch.object(fixture.GeminiService, "identificar", return_value=fixture.IdentificacionGemini(
        nombre_comun="Test fern", nombre_cientifico="Dryopteris filix-mas"))


class Base(unittest.TestCase):
    def setUp(self):
        for item in (patch.dict(os.environ, VERIFY), patch.object(accounts, "send_verification")):
            item.start()
            self.addCleanup(item.stop)
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM rate_windows"))
        self.addCleanup(self.empty_outbox)

    @staticmethod
    def empty_outbox():
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM verification_outbox"))

    def client(self, ip=None):
        if ip is None:
            return TestClient(fixture.app, base_url="https://testserver")
        # The platform proxy connects from a private address and appends the visitor's address.
        client = TestClient(fixture.app, base_url="https://testserver", client=("10.0.0.5", 50000))
        client.headers["X-Forwarded-For"] = ip
        return client

    def account(self, *, verified=False, ip=None):
        email = f"gate-{next(COLORS)}@example.com"
        api = self.client(ip)
        response = api.post("/api/auth/register", data={"email": email, "password": fixture.PASSWORD})
        self.assertEqual(response.status_code, 201, response.text)
        owner = response.json()["account_id"]
        if verified:
            with get_engine().begin() as db:
                db.execute(text("UPDATE accounts SET email_verified=1 WHERE id=:id"), {"id": owner})
        api.headers["Authorization"] = "Bearer " + response.json()["access_token"]
        return owner, api


class FreeAccessAndPurchaseGate(Base):
    def test_web_sign_up_lands_signed_in_on_the_free_plan(self):
        api = self.client()
        response = api.post("/conta/cadastro", data={"email": "web-free@example.com", "password": fixture.PASSWORD},
                            headers=fixture.ORIGIN)
        self.assertEqual((response.status_code, response.url.path), (200, "/conta/verificar"))
        self.assertIn(fixture.catalog("pt-BR")["privacy.sent_later"], response.text)
        self.assertIn(fixture.catalog("pt-BR")["privacy.continue_free"], response.text)
        self.assertIn('value="web-free@example.com"', response.text)
        self.assertEqual(api.get("/", follow_redirects=False).status_code, 200)
        usage = api.get("/api/assinatura").json()["usage"]
        self.assertEqual((usage["tier"], usage["remaining"]), ("free", 3))

    def test_unconfirmed_account_identifies_plants_on_the_free_plan(self):
        _, api = self.account()
        with identification():
            response = api.post("/api/plantas/identificar", files=unique_photo())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(api.get("/api/assinatura").json()["usage"]["remaining"], 2)

    def test_every_purchase_route_waits_for_a_confirmed_email(self):
        _, api = self.account()
        calls = []
        record = lambda name: (lambda *args, **kwargs: calls.append(name) or "https://checkout.stripe.com/x")
        with patch.object(commercial_api.stripe, "checkout", record("card")), \
                patch.object(commercial_api.pix, "checkout", record("pix")), \
                patch.object(commercial_api.stripe, "resume_checkout", record("resume")), \
                patch.object(commercial_api.plan_changes, "quote", record("quote")), \
                patch.object(commercial_api.plan_changes, "confirm", record("confirm")):
            for path in sorted(PURCHASE_ROUTES):
                with self.subTest(path=path):
                    response = api.post(path, data={"price": 1, "quote": "x", "confirm": True},
                                        follow_redirects=False)
                    self.assertEqual(response.status_code, 303)
                    self.assertEqual(response.headers["location"], "/conta/verificar?motivo=compra")
        self.assertEqual(calls, [])
        chosen = api.get("/assinatura/escolher?plano=plus_monthly", follow_redirects=False)
        self.assertEqual(chosen.headers["location"], "/conta/verificar")
        page = api.get("/conta/verificar?motivo=compra")
        self.assertIn(fixture.catalog("pt-BR")["privacy.required_purchase"], page.text)

    def test_subscription_page_explains_the_block_and_offers_no_payment(self):
        _, api = self.account()
        data = api.get("/api/assinatura").json()
        self.assertTrue(data["purchase_blocked"])
        self.assertTrue(data["email_unverified"])
        self.assertTrue(data["prices"])
        for price in data["prices"]:
            self.assertEqual(price["checkout_issue"], "email_unverified")
            self.assertFalse(price["checkout"] or price["pix_checkout"] or price["can_change"])
        page = api.get("/assinatura")
        self.assertIn(fixture.catalog("pt-BR")["commercial.checkout_reason.email_unverified"], page.text)
        self.assertIn('href="/conta/verificar?motivo=compra"', page.text)
        self.assertNotIn('action="/assinatura/checkout"', page.text)
        self.assertNotIn('action="/assinatura/pix"', page.text)

    def test_confirmed_and_google_accounts_reach_payment(self):
        _, confirmed = self.account(verified=True)
        token, _ = google_login.sign_in("gate-google-subject", "gate-google@example.com")
        google = self.client()
        google.headers["Authorization"] = "Bearer " + token
        with patch.object(commercial_api.stripe, "checkout", return_value="https://checkout.stripe.com/ok") as card:
            for api in (confirmed, google):
                response = api.post("/assinatura/checkout", data={"price": 1}, follow_redirects=False)
                self.assertEqual(response.headers["location"], "https://checkout.stripe.com/ok")
        self.assertEqual(card.call_count, 2)

    def test_cancelling_and_managing_stay_open_to_unconfirmed_subscribers(self):
        _, api = self.account()
        with patch.object(commercial_api.stripe, "set_renewal", return_value="/assinatura") as renewal, \
                patch.object(commercial_api.stripe, "cancel_checkout", return_value="/assinatura"), \
                patch.object(commercial_api.pix, "cancel", return_value="/assinatura"):
            for path, data in (("/assinatura/renovacao", {"action": "cancel", "confirm": True}),
                               ("/assinatura/checkout/cancelar", {}), ("/assinatura/pix/cancelar", {})):
                with self.subTest(path=path):
                    response = api.post(path, data=data, follow_redirects=False)
                    self.assertNotEqual(response.headers.get("location"), "/conta/verificar?motivo=compra")
        renewal.assert_called_once()

    def test_support_messages_wait_for_a_confirmed_email(self):
        owner, api = self.account()
        response = api.post("/suporte", data={"name": "Cliente", "category": "account", "message": "Olá"},
                            follow_redirects=False)
        self.assertEqual(response.headers["location"], "/conta/verificar?motivo=compra")
        response = api.post("/api/suporte", data={"name": "Cliente", "category": "account", "message": "Olá"})
        self.assertEqual(response.status_code, 403)
        with get_engine().connect() as db:
            self.assertEqual(db.execute(text("SELECT count(*) FROM support_tickets WHERE owner=:o"),
                                        {"o": owner}).scalar_one(), 0)

    def test_without_verification_enabled_purchases_are_not_gated(self):
        _, api = self.account()
        with patch.dict(os.environ, {"PLANET_REQUIRE_VERIFIED_EMAIL": "0"}), \
                patch.object(commercial_api.stripe, "checkout", return_value="https://checkout.stripe.com/ok"):
            response = api.post("/assinatura/checkout", data={"price": 1}, follow_redirects=False)
        self.assertEqual(response.headers["location"], "https://checkout.stripe.com/ok")

    def test_confirming_later_unlocks_purchases(self):
        email = "gate-later@example.com"
        api = self.client()
        with patch.object(accounts, "send_verification") as sender:
            api.post("/conta/cadastro", data={"email": email, "password": fixture.PASSWORD}, headers=fixture.ORIGIN)
        code = sender.call_args.args[1]
        self.assertTrue(api.get("/api/assinatura").json()["email_unverified"])
        confirmed = api.post("/conta/verificar", data={"email": email, "password": fixture.PASSWORD, "token": code},
                             headers=fixture.ORIGIN, follow_redirects=False)
        self.assertEqual(confirmed.status_code, 303)
        self.assertFalse(api.get("/api/assinatura").json()["email_unverified"])


class FreeQuotaProtection(Base):
    def identify(self, api):
        with identification():
            return api.post("/api/plantas/identificar", files=unique_photo())

    def test_unconfirmed_accounts_share_a_daily_pool_per_address(self):
        limit = accounts.UNVERIFIED_AI_PER_IP_DAY
        results = []
        for _ in range(limit // 3 + 1):
            owner, api = self.account(ip="9.9.9.7")
            results.extend(self.identify(api).status_code for _ in range(3))
        self.assertEqual(results[:limit], [200] * limit)
        self.assertEqual(set(results[limit:]), {403})
        blocked = self.identify(api)
        self.assertEqual(blocked.json()["verify_url"], "/conta/verificar")
        self.assertEqual(blocked.json()["detail"], fixture.catalog("pt-BR")["commercial.verify_to_continue"])
        # The refused attempts did not use the account's own free quota.
        self.assertEqual(api.get("/api/assinatura").json()["usage"]["remaining"], 3)
        # Another address is not affected; a confirmed email lifts the pool.
        _, other = self.account(ip="80.80.80.80")
        self.assertEqual(self.identify(other).status_code, 200)
        with get_engine().begin() as db:
            db.execute(text("UPDATE accounts SET email_verified=1 WHERE id=:id"), {"id": owner})
        self.assertEqual(self.identify(api).status_code, 200)

    def test_unidentified_address_skips_the_per_address_pool_only(self):
        owner, _ = self.account()
        token = accounts.CLIENT_IP.set("10.0.0.5")
        self.addCleanup(accounts.CLIENT_IP.reset, token)
        for _ in range(accounts.UNVERIFIED_AI_PER_IP_DAY + 2):
            with commercial.transaction() as db:
                ai_meter._unverified_free_guard(db, owner)
        with get_engine().connect() as db:
            buckets = db.execute(text("SELECT bucket FROM rate_windows WHERE bucket LIKE 'free-unverified:%'")).scalars().all()
        self.assertEqual(buckets, ["free-unverified:service"])

    def test_service_wide_ceiling_and_exemptions(self):
        owner, _ = self.account()
        token = accounts.CLIENT_IP.set("9.9.9.44")
        self.addCleanup(accounts.CLIENT_IP.reset, token)
        with commercial.transaction() as db:
            for _ in range(accounts.UNVERIFIED_AI_SERVICE_HOUR):
                accounts.hit_window(db, "free-unverified:service", accounts.UNVERIFIED_AI_SERVICE_HOUR, 3600)
        with commercial.transaction() as db, self.assertRaises(HTTPException) as refused:
            ai_meter._unverified_free_guard(db, owner)
        self.assertEqual(refused.exception.detail, "commercial.verify_to_continue")
        # Paying subscribers and confirmed accounts never touch the pool.
        fixture.grant_fixture_subscription(owner, "plus_monthly")
        with commercial.transaction() as db:
            ai_meter._unverified_free_guard(db, owner)
        confirmed, _ = self.account(verified=True)
        with commercial.transaction() as db:
            ai_meter._unverified_free_guard(db, confirmed)


class ClientAddress(unittest.TestCase):
    def request(self, peer, forwarded=None):
        headers = {"x-forwarded-for": forwarded} if forwarded is not None else {}
        return SimpleNamespace(client=SimpleNamespace(host=peer), headers=headers)

    def test_proxy_header_is_trusted_only_from_a_private_peer(self):
        cases = [
            (("8.8.8.8", "1.1.1.1"), "8.8.8.8"),                       # direct public client: header ignored
            (("10.1.2.3", None), "10.1.2.3"),                           # no header
            (("100.64.0.9", "9.9.9.9"), "9.9.9.9"),             # platform proxy
            (("10.1.2.3", "1.0.0.1, 9.9.9.9"), "9.9.9.9"),  # forged left entry ignored
            (("10.1.2.3", "9.9.9.9, 10.9.9.9"), "9.9.9.9"),      # inner private hop skipped
            (("10.1.2.3", "not-an-ip, 10.0.0.1"), "10.1.2.3"),          # nothing usable
            (("testclient", "9.9.9.9"), "testclient"),
        ]
        for (peer, forwarded), expected in cases:
            with self.subTest(peer=peer, forwarded=forwarded):
                self.assertEqual(client_ip(self.request(peer, forwarded)), expected)


if __name__ == "__main__":
    unittest.main()
