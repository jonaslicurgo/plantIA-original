"""Account deletion for password and Google-only accounts, and what remains afterwards."""

from time import time, time_ns
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from plantia import accounts, commercial, google_login
from plantia.database import get_engine


def google_account(prefix="google-only"):
    email = f"{prefix}-{time_ns()}@example.com"
    token, owner = google_login.sign_in(f"sub-{time_ns()}", email)
    return owner, token, {"Authorization": f"Bearer {token}"}


def references(owner):
    """Every row that still points to the account, table by table."""
    found = {}
    with get_engine().connect() as db:
        for (table,) in db.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'"):
            columns = {row[1] for row in db.exec_driver_sql(f"PRAGMA table_info({table})")}
            for column in ("account_id", "owner", "owner_id") if table != "commercial_audit" else ():
                if column in columns and db.exec_driver_sql(
                        f"SELECT 1 FROM {table} WHERE {column}=? LIMIT 1", (owner,)).first():
                    found.setdefault(table, []).append(column)
        if db.execute(text("SELECT 1 FROM accounts WHERE id=:id"), {"id": owner}).first():
            found["accounts"] = ["id"]
    return found


class GoogleOnlyDeletion(unittest.TestCase):
    def setUp(self):
        self.api = TestClient(fixture.app, base_url="https://testserver")
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM rate_windows"))

    def delete(self, headers, **data):
        return self.api.post("/api/auth/delete", data={"confirm": True, **data}, headers=headers)

    def test_fresh_google_sign_in_deletes_without_password(self):
        owner, _, headers = google_account()
        now = int(time())
        with commercial.transaction() as db:
            # Data that must disappear with the account: a support ticket, a favorite, a Pix order.
            db.execute(text("""INSERT INTO support_tickets(id,owner,name,category,country,locale,status,created,updated)
                VALUES (:id,:owner,'Cliente','account','BR','pt-BR','open',:now,:now)"""),
                       {"id": f"PI-{owner:016X}", "owner": owner, "now": now})
            db.execute(text("INSERT INTO plus_credit_ledger(account_id,amount,created_at) VALUES (:owner,5,:now)"),
                       {"owner": owner, "now": now})
            db.execute(text("""INSERT INTO pix_orders(id,account_id,plan,amount,locale,created,state,next_check)
                VALUES (:id,:owner,'plus_monthly',1990,'pt-BR',:now,'expired',:now)"""),
                       {"id": f"{owner:032x}", "owner": owner, "now": now})
        self.assertNotEqual(references(owner), {})
        self.assertEqual(self.delete(headers).status_code, 200)
        self.assertEqual(references(owner), {})
        self.assertEqual(self.api.get("/api/assinatura", headers=headers).status_code, 401)

    def test_google_reauthentication_expires(self):
        owner, _, headers = google_account()
        with get_engine().begin() as db:
            db.execute(text("UPDATE account_tokens SET expires=:past WHERE account_id=:id AND purpose=:purpose"),
                       {"past": int(time()) - 1, "id": owner, "purpose": accounts.GOOGLE_REAUTH_PURPOSE})
        self.assertEqual(self.delete(headers).status_code, 403)
        self.assertNotEqual(references(owner), {})

    def test_reauthentication_belongs_to_the_google_session_only(self):
        owner, _, _ = google_account()
        with get_engine().begin() as db:
            other = accounts._issue(db, owner, "session", accounts.SESSION_AGE)
        self.assertEqual(self.delete({"Authorization": f"Bearer {other}"}).status_code, 403)
        self.assertNotEqual(references(owner), {})

    def test_password_accounts_still_need_their_password(self):
        email = f"password-{time_ns()}@example.com"
        accounts.register(email, fixture.PASSWORD)
        token = accounts.login(email, fixture.PASSWORD)
        headers = {"Authorization": f"Bearer {token}"}
        owner = accounts.account_for(token)
        self.assertEqual(self.delete(headers).status_code, 403)
        self.assertEqual(self.delete(headers, password=fixture.NEW_PASSWORD).status_code, 403)
        self.assertEqual(self.delete(headers, password=fixture.PASSWORD).status_code, 200)
        self.assertEqual(references(owner), {})

    def test_billing_linked_google_account_is_sent_to_support(self):
        owner, _, headers = google_account("google-billing")
        with commercial.transaction() as db:
            db.execute(text("INSERT INTO billing_customers VALUES (:owner,'stripe',:id)"),
                       {"owner": owner, "id": f"cus_delete{owner}"})
        self.assertEqual(self.delete(headers).status_code, 409)
        self.assertIn("accounts", references(owner))

    def test_privacy_page_guides_each_kind_of_account(self):
        _, _, google_headers = google_account()
        page = self.api.get("/privacidade", headers=google_headers).text
        self.assertIn(fixture.catalog("pt-BR")["privacy.google_reauth"], page)
        self.assertNotIn('name="password"', page)
        self.assertIn('href="/suporte"', page)
        owner, _, stale = google_account()
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM account_tokens WHERE account_id=:id AND purpose=:purpose"),
                       {"id": owner, "purpose": accounts.GOOGLE_REAUTH_PURPOSE})
        page = self.api.get("/privacidade", headers=stale).text
        self.assertIn(fixture.catalog("pt-BR")["privacy.google_reauth_needed"], page)
        self.assertIn('name="password"', page)
        self.assertNotIn('name="password" required', page)


if __name__ == "__main__":
    unittest.main()
