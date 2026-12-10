"""Owner centre on the admin host, admin access guidance, logo entry and My account."""
import io
import time
import unittest
import zipfile
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from plantia import accounts, commercial
from plantia.api.owner import finance, _period
from plantia.services.ai_meter import failure_code
from plantia.services.gemini_service import GeminiUnavailable
from plantia.database import get_engine

SECTIONS = ("/admin/central", "/admin/central/financeiro", "/admin/central/custos", "/admin/central/comercial",
            "/admin/central/marketing", "/admin/central/suporte", "/admin/central/tecnico")


class OwnerCentral(unittest.TestCase):
    def setUp(self):
        with commercial.transaction() as db:
            db.exec_driver_sql("DELETE FROM rate_windows")
            db.exec_driver_sql("DELETE FROM owner_expenses")
        self.public = TestClient(fixture.app, base_url="https://testserver")
        self.admin = TestClient(fixture.app, base_url=fixture.ADMIN_ORIGIN)
        self.origin = {"Origin": fixture.ADMIN_ORIGIN}
        self.send = self.enterContext(patch.object(accounts, "send_email"))

    def member(self, name, role="member", verified=True):
        email = f"owner-{name}-{time.time_ns()}@example.com"
        self.assertTrue(accounts.register(email, fixture.PASSWORD))
        token = accounts.login(email, fixture.PASSWORD)
        owner = accounts.account_for(token)
        with commercial.transaction() as db:
            db.execute(text("UPDATE accounts SET email_verified=:v,commercial_role=:role WHERE id=:id"),
                       {"v": int(verified), "role": role, "id": owner})
        return email, owner, token

    def sign_in(self, email, client=None):
        client = client or self.admin
        response = client.post("/admin/entrar", headers=self.origin,
                               data={"email": email, "password": fixture.PASSWORD}, follow_redirects=False)
        self.assertEqual(response.status_code, 303, response.text)
        verified = client.post("/admin/verificar", headers=self.origin,
                               data={"code": self.send.call_args.args[2]}, follow_redirects=False)
        self.assertEqual(verified.headers["location"], "/admin/central")
        return client

    def test_staff_panel_offers_its_own_install_shortcut(self):
        email, _, _ = self.member("install", "admin")
        page = self.sign_in(email).get("/admin/central").text
        self.assertIn("nav-install-admin", page)
        self.assertIn("Adicionar à tela inicial", page)
        self.assertIn("/static/pwa/admin.webmanifest", page)
        self.assertNotIn("/static/pwa/manifest.webmanifest", page)
        # Members of the public never get the staff shortcut.
        self.assertNotIn("nav-install-admin", self.public.get("/").text)

    def test_unconfirmed_admin_gets_guidance_without_revealing_roles(self):
        email, _, _ = self.member("unconfirmed", "admin", verified=False)
        blocked = self.admin.post("/admin/entrar", headers=self.origin,
                                  data={"email": email, "password": fixture.PASSWORD})
        wrong = self.admin.post("/admin/entrar", headers=self.origin,
                                data={"email": email, "password": "wrong-password-123"})
        self.assertEqual((blocked.status_code, wrong.status_code), (403, 403))
        self.assertIn("e-mail confirmado", blocked.text)
        # Same message whatever the reason, so the page never confirms who is staff.
        self.assertEqual(blocked.text.count("form-error"), wrong.text.count("form-error"))
        self.assertIn("/minha-conta", blocked.text)
        self.send.assert_not_called()

    def test_sections_roles_and_isolation(self):
        email, _, _ = self.member("admin", "admin")
        auditor, _, _ = self.member("auditor", "auditor")
        self.assertEqual(self.public.get("/admin/central").status_code, 404)
        self.assertEqual(self.admin.get("/admin/central", follow_redirects=False).headers["location"], "/admin/entrar")
        client = self.sign_in(email)
        for path in SECTIONS:
            page = client.get(path)
            self.assertEqual(page.status_code, 200, path)
            self.assertIn("Voltar ao aplicativo", page.text)
            self.assertIn('href="/admin/central/financeiro"', page.text)
        self.assertEqual(client.get("/", follow_redirects=False).headers["location"], "/admin/central")
        reader = self.sign_in(auditor, TestClient(fixture.app, base_url=fixture.ADMIN_ORIGIN))
        self.assertNotIn('action="/admin/central/despesas"', reader.get("/admin/central/financeiro").text)
        self.assertEqual(reader.post("/admin/central/despesas", headers=self.origin, data={
            "kind": "fixa", "category": "railway", "description": "x", "amount": "1,00", "due": "2026-12-01"}).status_code, 403)

    def test_finance_never_counts_fees_twice_and_exports(self):
        email, owner, _ = self.member("finance", "admin")
        client = self.sign_in(email)
        now = int(time.time())
        with commercial.transaction() as db:
            db.execute(text("""INSERT INTO pix_orders(id,account_id,plan,amount,locale,created,state,next_check)
                VALUES ('pix_owner_fixture',:owner,'plus_monthly',1990,'pt-BR',:now,'paid',0)"""), {"owner": owner, "now": now})
        def remove():
            with commercial.transaction() as db:
                db.execute(text("DELETE FROM pix_orders WHERE id='pix_owner_fixture'"))
        self.addCleanup(remove)
        today = time.strftime("%Y-%m-%d", time.localtime(now - 3 * 3600))
        for category, amount, paid in (("stripe", "1,00", True), ("outros", "5,00", False), ("publicidade", "2,50", True)):
            saved = client.post("/admin/central/despesas", headers=self.origin, follow_redirects=False, data={
                "kind": "variavel", "category": category, "description": f"teste {category}", "amount": amount,
                "due": today, "paid": paid, "campaign": "Lançamento" if category == "publicidade" else ""})
            self.assertEqual(saved.status_code, 303, saved.text)
        with get_engine().connect() as db:
            start, end, *_ = _period(today, today)
            result = finance(db, start, end)
        self.assertGreaterEqual(result["gross_real"], 1990)
        self.assertEqual(result["fees"], 100)
        self.assertEqual(result["net"], result["gross"] - result["refunds"] - result["disputes"] - 100)
        self.assertEqual(result["operating"], 750)  # fees are not deducted again
        self.assertEqual(result["result"], result["net"] - 750)
        self.assertEqual((result["paid"], result["pending"]), (350, 500))
        page = client.get(f"/admin/central/marketing?de={today}&ate={today}").text
        self.assertIn("Lançamento", page)
        expense = result["expenses"][0]["id"]
        self.assertEqual(client.post(f"/admin/central/despesas/{expense}", headers=self.origin, follow_redirects=False,
                                     data={"action": "excluir"}).status_code, 303)
        exported = client.get(f"/admin/central/financeiro/exportar.xlsx?de={today}&ate={today}")
        self.assertEqual(exported.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(exported.content)) as book:
            self.assertIn("xl/worksheets/sheet3.xml", book.namelist())
            self.assertIn("Faturamento bruto", book.read("xl/worksheets/sheet1.xml").decode())
        audit = client.get("/admin/central/tecnico", headers={"Accept-Language": "pt-BR"}).text
        self.assertIn('title="expense.create">Despesa cadastrada<', audit)  # readable, original code kept
        self.assertNotIn(fixture.PASSWORD, audit)
        english = client.get("/admin/central/tecnico", headers={"Accept-Language": "en"}).text
        self.assertIn('title="expense.create">Expense added<', english)

    def test_technical_page_explains_switches_and_ai_failures(self):
        email, owner, _ = self.member("tech", "admin")
        client = self.sign_in(email)
        self.assertEqual(failure_code(ValueError("private text")), "ValueError")
        class ServerError(Exception):
            code = 503
        try:
            try:
                raise ServerError("secret detail")
            except ServerError as exc:
                raise GeminiUnavailable("Error al identificar") from exc
        except GeminiUnavailable as wrapped:
            self.assertEqual(failure_code(wrapped), "ServerError:503")
        now = int(time.time())
        with commercial.transaction() as db:
            for state, code in (("failed", "botany.inconclusive"), ("technical_failure", "ServerError:503"),
                                ("technical_failure", None)):
                db.execute(text("""INSERT INTO ai_meter(account_id,feature,created_at,state,error_code,provider_calls)
                    VALUES (:owner,'identify',:now,:state,:code,3)"""), {"owner": owner, "now": now, "state": state, "code": code})
        page = client.get("/admin/central/tecnico").text
        for expected in ("Motivo", "Foto sem identificação segura", "Provedor de IA sobrecarregado",
                         "Registro anterior ao detalhamento", "Pix"):
            self.assertIn(expected, page)
        self.assertNotIn("secret detail", page)

    def test_logo_leads_staff_to_admin_and_customers_home(self):
        _, _, staff = self.member("logo-staff", "admin")
        _, _, customer = self.member("logo-customer")
        staff_home = self.public.get("/minha-conta", headers={"Authorization": f"Bearer {staff}"}).text
        customer_home = self.public.get("/minha-conta", headers={"Authorization": f"Bearer {customer}"}).text
        self.assertIn(f'href="{fixture.ADMIN_ORIGIN}/admin/entrar" class="logo"', staff_home)
        self.assertIn('href="/" class="logo"', customer_home)

    def test_my_account_changes_password_and_ends_other_sessions(self):
        email, owner, token = self.member("account")
        other = accounts.login(email, fixture.PASSWORD)
        headers = {"Authorization": f"Bearer {token}"}
        page = self.public.get("/minha-conta", headers=headers)
        self.assertEqual(page.status_code, 200)
        self.assertIn(email, page.text)
        self.assertIn(fixture.catalog("pt-BR")["account.privacy"], page.text)
        wrong = self.public.post("/minha-conta/senha", headers=headers,
                                 data={"current_password": "not-the-password", "new_password": "Another-password-42"})
        self.assertEqual(wrong.status_code, 403)
        short = self.public.post("/minha-conta/senha", headers=headers,
                                 data={"current_password": fixture.PASSWORD, "new_password": "short"})
        self.assertEqual(short.status_code, 400)
        changed = self.public.post("/minha-conta/senha", headers=headers, follow_redirects=False,
                                   data={"current_password": fixture.PASSWORD, "new_password": "Another-password-42"})
        self.assertEqual(changed.headers["location"], "/minha-conta?aviso=senha_alterada")
        self.assertIsNone(accounts.account_for(other))
        self.assertEqual(accounts.account_for(token), owner)
        self.assertIsNotNone(accounts.login(email, "Another-password-42"))
        with get_engine().connect() as db:
            self.assertIsNotNone(db.execute(text("SELECT created_at FROM accounts WHERE id=:id"), {"id": owner}).scalar())

    def test_new_texts_exist_in_every_language(self):
        from plantia.i18n import LANGUAGES
        keys = {k for k in fixture.catalog("pt-BR") if k.startswith("account.")} | {"notice.senha_alterada"}
        self.assertGreaterEqual(len(keys), 19)
        for code in LANGUAGES:
            self.assertTrue(keys <= fixture.catalog(code).keys(), code)


if __name__ == "__main__":
    unittest.main()
