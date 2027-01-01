"""Evaluation access: Premium without charge, for listed and confirmed member accounts only."""

from datetime import timedelta
from time import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from plantia import commercial, evaluation, funnel
from plantia.api import owner as central
from plantia.i18n import LANGUAGES, catalog
from plantia.services import ai_meter
from plantia.services import stripe_billing as stripe


class EvaluationAccess(unittest.TestCase):
    def setUp(self):
        self.api = TestClient(fixture.app, base_url="https://testserver")
        self.addCleanup(evaluation.load)

    def account(self, name, verified=True):
        email = f"evaluation-{name}@example.com"
        fixture.accounts.register(email, fixture.PASSWORD)
        with commercial.transaction() as db:
            db.execute(text("UPDATE accounts SET email_verified=:v WHERE email=:e"),
                       {"v": int(verified), "e": email})
        token = fixture.accounts.login(email, fixture.PASSWORD)
        headers = {"Authorization": f"Bearer {token}", "Accept-Language": "pt-BR", **fixture.ORIGIN}
        return email, fixture.accounts.account_for(token), headers

    def listed(self, value):
        with patch.dict("os.environ", {"PLANET_EVALUATION_ACCOUNTS": value}):
            evaluation.load()

    def day(self, offset):
        return (evaluation.today() + timedelta(days=offset)).isoformat()

    def state(self, owner):
        with commercial.transaction() as db:
            usage = commercial.allowance(db, owner)
            role = commercial.role(db, owner)
            rows = db.execute(text("SELECT count(*) FROM subscriptions WHERE account_id=:i"), {"i": owner}).scalar()
        return usage, role, rows

    def test_valid_entry_is_premium_without_subscription_or_role(self):
        email, owner, _ = self.account("valid")
        self.listed(f" {email.upper()} : {self.day(30)} ")
        usage, role, rows = self.state(owner)
        self.assertEqual((usage["plan"], usage["tier"], usage["limit"]), ("evaluation", "premium", None))
        self.assertEqual((role, rows), ("member", 0))
        self.assertEqual(ai_meter.available_features(owner), {f: True for f in commercial.FEATURES})
        for feature in commercial.FEATURES:
            ai_meter.check_access(owner, feature)
        self.listed(f"{email}:{self.day(0)}")  # the date itself is still valid
        self.assertEqual(self.state(owner)[0]["tier"], "premium")

    def test_free_when_unverified_expired_removed_or_not_member(self):
        email, owner, _ = self.account("unverified", verified=False)
        self.listed(f"{email}:{self.day(30)}")
        self.assertEqual(self.state(owner)[0]["plan"], "free")
        email, owner, headers = self.account("expired")
        for value in (f"{email}:{self.day(-1)}", ""):
            self.listed(value)
            self.assertEqual(self.state(owner)[0]["plan"], "free")
            page = self.api.get("/assinatura", headers=headers)
            self.assertEqual(page.status_code, 200)
            self.assertNotIn("Acesso de avaliação", page.text)
        self.listed(f"{email}:{self.day(30)}")
        with commercial.transaction() as db:
            db.execute(text("UPDATE accounts SET commercial_role='admin' WHERE id=:i"), {"i": owner})
        self.assertEqual(self.state(owner)[0]["plan"], "free")

    def test_invalid_entries_are_ignored_and_logged_without_the_email(self):
        email, owner, _ = self.account("invalid")
        for value in (email, f"{email}:", f"{email}:31/12/2027", f"{email}:2027-02-30",
                      f"{email}:{self.day(121)}"):
            with self.subTest(value=value), self.assertLogs("plantia.evaluation", "WARNING") as logs:
                self.listed(value)
            self.assertNotIn(email, "".join(logs.output))
            self.assertEqual(self.state(owner)[0]["plan"], "free")
        self.listed(f"broken,{email}:{self.day(120)}")
        self.assertEqual(self.state(owner)[0]["plan"], "evaluation")

    def test_paid_subscription_comes_first(self):
        email, owner, _ = self.account("paid")
        self.listed(f"{email}:{self.day(30)}")
        fixture.grant_fixture_subscription(owner, "plus_monthly")
        self.assertEqual(self.state(owner)[0]["plan"], "plus_monthly")
        with commercial.transaction() as db:
            self.assertIsNone(commercial.evaluation_until(db, owner))

    def test_subscription_page_offers_nothing_and_purchases_are_refused(self):
        email, owner, headers = self.account("page")
        self.listed(f"{email}:{self.day(30)}")
        shown = (evaluation.today() + timedelta(days=30)).strftime("%d/%m/%Y")
        with patch.object(stripe, "send") as provider:
            body = self.api.get("/assinatura?plano=monthly", headers=headers).text
            self.assertIn(f"Acesso de avaliação até {shown}", body)
            for absent in ("/assinatura/checkout", "/assinatura/pix", "/assinatura/trocar", "/assinatura/portal",
                           "/assinatura/renovacao", 'id="planos"', 'name="market"'):
                self.assertNotIn(absent, body)
            data = self.api.get("/api/assinatura", headers=headers).json()
            self.assertEqual((data["prices"], data["portal"], data["subscription"]), ([], False, None))
            for path, form in (("checkout", {"price": 1}), ("pix", {"price": 1}), ("portal", {}),
                               ("renovacao", {"action": "cancel", "confirm": "true"}),
                               ("trocar/previsualizar", {"price": 1})):
                response = self.api.post("/assinatura/" + path, data=form, headers=headers, follow_redirects=False)
                self.assertEqual(response.status_code, 403, path)
            self.assertIn(f"Acesso de avaliação até {shown}", self.api.get("/minha-conta", headers=headers).text)
            self.assertNotIn("/assinatura/escolher?plano=monthly", self.api.get("/inicio", headers=headers).text)
        provider.assert_not_called()
        self.assertEqual(self.state(owner)[2], 0)
        for locale in LANGUAGES:
            self.assertIn("{data}", catalog(locale)["commercial.evaluation_until"], locale)
            page = self.api.get("/assinatura", headers={**headers, "Accept-Language": locale})
            self.assertEqual(page.status_code, 200, locale)
            self.assertNotIn("commercial.evaluation", page.text, locale)

    def test_left_out_of_funnel_and_financial_counts_even_after_expiry(self):
        email, owner, _ = self.account("metrics")
        today = funnel.period("", "")[1]

        def counts():
            with commercial.transaction() as db:
                report = funnel.report(db, today, today)["total"]
                view = central.overview(db)
            return report["signups"], report["identified"], report["purchases"], view["users"], view["new_users"], view["mrr"]

        before = counts()
        with commercial.transaction() as db:
            db.execute(text("INSERT INTO account_first_identification VALUES (:i,:n)"), {"i": owner, "n": int(time())})
        counted = counts()
        for offset in (30, -1):
            self.listed(f"{email}:{self.day(offset)}")
            signups, identified, purchases, users, new_users, mrr = counts()
            self.assertEqual((signups, identified, users, new_users),
                             (counted[0] - 1, counted[1] - 1, counted[3] - 1, counted[4] - 1))
            self.assertEqual((purchases, mrr), (before[2], before[5]))

    def test_admin_panel_lists_it_read_only(self):
        email, owner, _ = self.account("listed")
        _, admin, headers = self.account("operator")
        with commercial.transaction() as db:
            db.execute(text("UPDATE accounts SET commercial_role='admin' WHERE id=:i"), {"i": admin})
        self.listed(f"{email}:{self.day(30)}")
        with patch.dict("os.environ", {"PLANET_ADMIN_ORIGIN": ""}):
            body = self.api.get("/admin/comercial", headers=headers).text
        shown = (evaluation.today() + timedelta(days=30)).strftime("%d/%m/%Y")
        self.assertIn(f"{email} · Avaliação (até {shown})", body)


if __name__ == "__main__":
    unittest.main()
