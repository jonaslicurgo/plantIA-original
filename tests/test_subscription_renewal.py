"""Exercise staging renewal actions without requesting real Stripe mutations."""

from time import time
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from plantia import commercial
from plantia.i18n import legal_catalog
from plantia.services import stripe_billing
from test_stripe_modes import LIVE


class SubscriptionRenewal(unittest.TestCase):
    def test_confirmation_ownership_safe_cancellation_and_resumption(self):
        client = TestClient(fixture.app, base_url="https://testserver")
        email = "renewal-staging@example.com"
        self.assertTrue(fixture.accounts.register(email, fixture.PASSWORD))
        token = fixture.accounts.login(email, fixture.PASSWORD)
        owner = fixture.accounts.account_for(token)
        headers = {"Authorization": f"Bearer {token}"}
        new_id = "sub_renewalFixture"
        end = int(time()) + 86400
        with commercial.transaction() as db:
            db.execute(text("DELETE FROM rate_windows"))
            db.execute(text("INSERT INTO billing_customers VALUES (:owner,'stripe','cus_renewalFixture')"),
                       {"owner": owner})
            commercial.apply_subscription(db, commercial.SubscriptionSnapshot(
                provider="stripe", external_id=new_id, account_id=owner, plan="plus_monthly",
                status="active", period_end=end, cancel_pending=False, currency="BRL",
                amount=1990, market="BR", checked_at=1))
        other_email = "renewal-isolated@example.com"
        self.assertTrue(fixture.accounts.register(other_email, fixture.PASSWORD))
        other_token = fixture.accounts.login(other_email, fixture.PASSWORD)
        other = {"Authorization": f"Bearer {other_token}"}
        state = {"id": new_id, "customer": "cus_renewalFixture", "livemode": False, "status": "active",
                 "cancel_at_period_end": False}
        mutations = []

        def stripe(path, data=None, idempotency=None):
            self.assertEqual(path, "/subscriptions/" + new_id)
            if data is not None:
                mutations.append(data)
                self.assertTrue(idempotency.startswith(f"planet-{stripe_billing.mode()}-renewal-"))
                self.assertEqual(set(data), {"cancel_at_period_end"})
                state["cancel_at_period_end"] = data["cancel_at_period_end"] == "true"
            return state.copy()

        with patch.object(stripe_billing, "ready", return_value=True), \
             patch.object(stripe_billing, "send", side_effect=stripe):
            path = "/assinatura/renovacao"
            cancel = {"action": "cancel", "confirm": True}
            resume = {"action": "resume", "confirm": True}
            self.assertEqual(client.post(path, data=cancel).status_code, 401)
            self.assertEqual(client.post(path, data=cancel, headers=other).status_code, 409)
            self.assertEqual(client.post(path, data={"action": "cancel"}, headers=headers).status_code, 400)
            for locale in fixture.LANGUAGES:
                localized = {**headers, "Accept-Language": locale}
                public = client.get("/termos", headers={"Accept-Language": locale})
                self.assertEqual(public.status_code, 200)
                self.assertIn(legal_catalog(locale)["terms"]["sections"][1][1], public.text)
                page = client.get("/assinatura", headers=localized).text
                self.assertIn('action="/assinatura/renovacao"', page)
                self.assertIn(fixture.catalog(locale)["commercial.cancel_no_future_charges"], page)
                self.assertNotIn(fixture.catalog(locale)["commercial.renewal_cancel_details"], page)
                self.assertNotIn(fixture.catalog(locale)["commercial.portal_manage_only"], page)

            self.assertEqual(client.post(path, data=cancel, headers=headers, follow_redirects=False).status_code, 303)
            self.assertEqual(client.post(path, data=cancel, headers=headers, follow_redirects=False).status_code, 303)
            self.assertEqual(client.get("/api/assinatura", headers=headers).json()["usage"]["tier"], "plus")
            self.assertEqual(client.post(path, data=resume, headers=headers, follow_redirects=False).status_code, 303)
            self.assertEqual(mutations, [{"cancel_at_period_end": "true"}, {"cancel_at_period_end": "false"}])
            state["customer"] = "cus_wrongFixture"
            self.assertEqual(client.post(path, data=cancel, headers=headers).status_code, 409)
            state["customer"] = "cus_renewalFixture"
            with patch.dict(os.environ, LIVE):
                # A test-mode subscription must never be modified by the live operation.
                self.assertEqual(client.post(path, data=cancel, headers=headers).status_code, 409)
                self.assertEqual(len(mutations), 2)
                state["livemode"] = True
                self.assertEqual(client.post(path, data=cancel, headers=headers, follow_redirects=False).status_code, 303)
                self.assertEqual(client.post(path, data=resume, headers=headers, follow_redirects=False).status_code, 303)
            self.assertEqual(mutations, [{"cancel_at_period_end": value} for value in ("true", "false") * 2])
