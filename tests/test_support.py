"""Admin host, real login flow with mocked email, ticket isolation and localization."""
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from plantia import accounts, commercial, support
from plantia.admin_auth import CHALLENGE
from plantia.security import ADMIN_COOKIE


class SupportTests(unittest.TestCase):
    def setUp(self):
        with commercial.transaction() as db:
            for table in ("rate_windows", "support_tickets", "support_templates", "support_contacts"):
                db.exec_driver_sql(f"DELETE FROM {table}")
        self.public = TestClient(fixture.app, base_url="https://testserver")
        self.admin = TestClient(fixture.app, base_url=fixture.ADMIN_ORIGIN)
        self.origin = {"Origin": fixture.ADMIN_ORIGIN}
        self.send = self.enterContext(patch.object(accounts, "send_email"))

    def member(self, name, role="member"):
        email = f"help-{name}@example.com"
        accounts.register(email, fixture.PASSWORD)
        token = accounts.login(email, fixture.PASSWORD)
        owner = accounts.account_for(token)
        with commercial.transaction() as db:
            db.execute(text("UPDATE accounts SET email_verified=1,commercial_role=:role WHERE id=:id"),
                       {"role": role, "id": owner})
        return email, owner, {"Authorization": f"Bearer {token}"}

    def admin_login(self, email):
        response = self.admin.post("/admin/entrar", headers=self.origin,
                                   data={"email": email, "password": fixture.PASSWORD}, follow_redirects=False)
        self.assertEqual(response.status_code, 303, response.text)
        code = self.send.call_args.args[2]
        self.assertIn(CHALLENGE, self.admin.cookies)
        self.assertNotIn(ADMIN_COOKIE, self.admin.cookies)
        return code

    def test_separate_host_requires_two_factors_and_revokes_permissions(self):
        email, owner, public = self.member("operator", "admin")
        self.assertNotIn("/admin/comercial", self.public.get("/assinatura", headers=public).text)
        self.assertEqual(self.public.get("/admin/comercial", headers=public).status_code, 404)
        self.assertEqual(self.admin.get("/assinatura").status_code, 404)
        signin = self.admin.get("/admin/entrar").text
        self.assertIn('data-password-toggle="', signin)
        self.assertIn('/static/js/password-visibility.js', signin)
        self.assertEqual(self.admin.get("/static/js/password-visibility.js").status_code, 200)
        self.assertEqual(self.admin.get("/admin/comercial", headers=public, follow_redirects=False).status_code, 303)
        self.assertEqual(self.admin.post("/admin/entrar", headers={"Origin":"https://testserver"},
                                        data={"email":email,"password":fixture.PASSWORD}).status_code, 403)
        code = self.admin_login(email)
        friend = TestClient(fixture.app, base_url=fixture.ADMIN_ORIGIN)
        self.assertEqual(friend.post("/admin/verificar", headers=self.origin, data={"code":code}).status_code, 403)
        saved_challenge = self.admin.cookies[CHALLENGE]
        accepted = self.admin.post("/admin/verificar", headers=self.origin, data={"code":code}, follow_redirects=False)
        self.assertEqual(accepted.status_code, 303)
        self.assertIn(ADMIN_COOKIE, self.admin.cookies)
        self.assertIn('class="admin-badge">ADMIN', self.admin.get("/admin/comercial").text)
        self.assertEqual(friend.post("/admin/verificar", headers={**self.origin, "Cookie":f"{CHALLENGE}={saved_challenge}"},
                                     data={"code":code}).status_code, 403)
        with commercial.transaction() as db:
            db.execute(text("UPDATE accounts SET commercial_role='member' WHERE id=:id"), {"id":owner})
        self.assertEqual(self.admin.get("/admin/comercial", follow_redirects=False).headers["location"], "/admin/entrar")

    def test_ticket_lifecycle_isolation_messages_email_and_audit(self):
        _, owner, customer = self.member("client")
        _, _, stranger = self.member("stranger")
        email, _, _ = self.member("responder", "admin")
        code = self.admin_login(email)
        self.admin.post("/admin/verificar", headers=self.origin, data={"code":code}, follow_redirects=False)
        for category in ("complaint", "suggestion"):
            created = self.public.post("/api/suporte", headers=customer, data={
                "category":category,"name":"Pessoa","country":"BR","message":"<script>private</script>"},
                files={"photo":fixture.photo()["file"]})
            self.assertEqual(created.status_code, 201, created.text)
            protocol = created.json()["protocol"]
            self.assertRegex(protocol, "^PI-[A-F0-9]{16}$")
            self.assertIn(protocol, self.send.call_args.args[2])
            self.assertNotIn("private", self.send.call_args.args[2])
            self.assertIn("Muito obrigado" if category == "suggestion" else "Lamentamos", self.send.call_args.args[2])
            path = "/api/suporte/" + protocol
            self.assertEqual(self.public.get(path, headers=stranger).status_code, 404)
            thread = self.public.get(path, headers=customer).json()
            self.assertEqual(len(thread["messages"]), 2)
            picture = path + "/foto/" + str(thread["messages"][0]["id"])
            self.assertEqual(self.public.get(picture, headers=stranger).status_code, 404)
            image = self.public.get(picture, headers=customer)
            self.assertEqual(image.headers["content-type"], "image/jpeg")
            self.assertEqual(image.headers["cache-control"], "private, no-store")
            html = self.public.get("/suporte/" + protocol, headers=customer).text
            self.assertIn("&lt;script&gt;", html)
            self.assertIn(protocol, self.admin.get(f"/admin/suporte?category={category}&locale=pt-BR&country=BR&owner={owner}").text)
            answer = self.admin.post(f"/admin/suporte/ficha/{protocol}/responder", headers=self.origin,
                                     data={"message":"Em análise","status":"working"}, follow_redirects=False)
            self.assertEqual(answer.status_code, 303)
            self.assertIn(protocol, self.send.call_args.args[2])
            self.assertGreater(self.public.get("/api/suporte/notificacoes", headers=customer).json()["unread"],0)
            self.assertEqual(self.public.get(path, headers=customer).json()["ticket"]["status"],"working")
            self.assertEqual(self.public.post(path + "/mensagem", headers=stranger, data={"message":"attack"}).status_code,404)
            self.assertEqual(self.public.post(path + "/mensagem", headers=customer, data={"message":"Obrigado"}).status_code,201)
            self.assertEqual(self.public.get(path, headers=customer).json()["ticket"]["status"],"pending")

    def test_templates_are_localized_in_all_languages_and_operator_editable(self):
        _, _, customer = self.member("locales")
        email, _, _ = self.member("writer", "admin")
        code = self.admin_login(email)
        self.admin.post("/admin/verificar", headers=self.origin, data={"code":code}, follow_redirects=False)
        page = "/admin/suporte/modelos"
        custom = {"category":"question","locale":"ar","message":"مرحبًا {nome_cliente}. {protocolo}"}
        self.assertEqual(self.admin.post(page, headers=self.origin, data=custom, follow_redirects=False).status_code,303)
        self.assertEqual(self.admin.post(page, headers=self.origin, data={**custom,"message":"{nome_cliente.__class__}"}).status_code,400)
        self.assertEqual(self.public.post(page, headers=customer, data=custom).status_code,404)
        for locale in fixture.LANGUAGES:
            catalog = fixture.catalog(locale)
            for category in support.CATEGORIES:
                self.assertTrue(support.valid_template(catalog["support.auto."+category]))
            html = self.public.get("/suporte", headers={**customer,"Accept-Language":locale}).text
            self.assertIn(catalog["support.title"], html)
            if locale == "ar":
                self.assertIn('dir="rtl"',html)
        created = self.public.post("/api/suporte", headers={**customer,"Accept-Language":"ar"},
                                   data={"category":"question","name":"أمل","message":"رسالة"})
        protocol = created.json()["protocol"]
        self.assertIn("مرحبًا أمل. " + protocol, self.send.call_args.args[2])
        self.assertTrue(support.valid_template(custom["message"]))


    def test_public_faq_channels_and_refund_ticket(self):
        form = {"category": "refund", "name": "QA", "message": "Pedido de teste"}
        for locale in fixture.LANGUAGES:
            page = self.public.get("/suporte", headers={"Accept-Language": locale})
            self.assertEqual(page.status_code, 200)
            self.assertIn(fixture.catalog(locale)["support.faq"], page.text)
            self.assertIn('href="/cancelamento-e-reembolso"', page.text)
            self.assertNotIn('id="support-request"', page.text)
            self.assertNotIn("https://wa.me/", page.text)
        self.assertEqual(self.public.post("/api/suporte", data=form).status_code, 401)
        self.assertEqual(self.public.get("/api/suporte").status_code, 401)
        _, _, headers = self.member("refund")
        saved = self.public.post("/api/suporte", headers=headers, data=form)
        self.assertEqual(saved.status_code, 201)
        protocol = saved.json()["protocol"]
        self.assertIn(protocol, self.send.call_args.args[2])
        self.assertEqual(self.public.get(f"/api/suporte/{protocol}", headers=headers).json()["ticket"]["category"], "refund")
        self.assertEqual(self.public.get(f"/api/suporte/{protocol}").status_code, 401)
        contact_path = "/admin/suporte/contato"
        self.assertEqual(self.public.post(contact_path, headers=headers, data={"whatsapp": "+12025550123"}).status_code, 404)
        email, _, _ = self.member("contacts", "admin")
        code = self.admin_login(email)
        self.admin.post("/admin/verificar", headers=self.origin, data={"code": code}, follow_redirects=False)
        self.assertEqual(self.admin.post(contact_path, headers=self.origin, data={"whatsapp": "javascript:foo"}).status_code, 400)
        self.assertEqual(self.admin.post(contact_path, headers=self.origin, data={"whatsapp": "+12025550123"},
                                         follow_redirects=False).status_code, 303)
        with patch.dict("os.environ", {"PLANET_SUPPORT_EMAIL": "support@example.com"}):
            visible = self.public.get("/suporte").text
        self.assertIn('href="https://wa.me/12025550123"', visible)
        self.assertIn('href="mailto:support@example.com"', visible)
        # Contato oficial: padrão do proprietário, editável no painel sem mudar código.
        from plantia import support as support_module
        with patch.dict("os.environ", {"PLANET_SUPPORT_EMAIL": ""}):
            self.assertIn('href="mailto:planetia.contato@gmail.com"', self.public.get("/suporte").text)
            self.assertIn("planetia.contato@gmail.com", self.public.get("/privacidade").text)
            with patch.dict("os.environ", {"PLANET_PRIVACY_CONTACT": "antigo@example.com"}):
                self.assertNotIn("antigo@example.com", self.public.get("/privacidade").text)
            for legal in ("/termos", "/cancelamento-e-reembolso"):
                self.assertIn('href="mailto:planetia.contato@gmail.com"', self.public.get(legal).text)
            self.assertEqual(self.admin.post(contact_path, headers=self.origin,
                                             data={"whatsapp": "+12025550123", "email": "nao-e-email"}).status_code, 400)
            self.assertEqual(self.admin.post(contact_path, headers=self.origin,
                                             data={"whatsapp": "+12025550123", "email": "Contato@Example.org"},
                                             follow_redirects=False).status_code, 303)
            self.assertIn('href="mailto:contato@example.org"', self.public.get("/suporte").text)
            self.assertIn('href="mailto:contato@example.org"', self.public.get("/termos").text)
            self.assertIn("contato@example.org", self.public.get("/privacidade").text)
            self.assertEqual(support_module.contact_email(), "contato@example.org")
            self.assertIn("contato@example.org", self.admin.get("/admin/suporte").text)
            self.admin.post(contact_path, headers=self.origin, data={"whatsapp": "", "email": "", "email_field": "1"}, follow_redirects=False)
            self.assertEqual(support_module.contact_email(), "planetia.contato@gmail.com")

    def test_spam_and_malformed_attachments_are_blocked_without_ai(self):
        _, owner, customer = self.member("attachment")
        fields = {"category":"bug","name":"Pessoa","message":"Falha no aplicativo"}
        with patch("plantia.services.gemini_service.GeminiService._get_client") as ai:
            invalid = self.public.post("/api/suporte", headers=customer, data=fields,
                                       files={"photo":("image.png",b"invalid bytes","image/png")})
            self.assertEqual(invalid.status_code, 400)
            excessive = self.public.post("/api/suporte", headers=customer, data=fields,
                                         files={"photo":("large.png",b"a"*(2*1024*1024+1),"image/png")})
            self.assertEqual(excessive.status_code, 413)
            for _ in range(3):
                self.assertEqual(self.public.post("/api/suporte", headers=customer, data=fields).status_code,201)
            self.assertEqual(self.public.post("/api/suporte", headers=customer, data=fields).status_code,429)
            ai.assert_not_called()
        with commercial.transaction() as db:
            self.assertEqual(db.execute(text("SELECT count(*) FROM ai_meter WHERE account_id=:id"),
                                        {"id":owner}).scalar(),0)

    def test_email_outbox_retries_and_stops_with_visible_failure(self):
        _, _, customer = self.member("outbox")
        self.send.side_effect = OSError("provider unavailable")
        response = self.public.post("/api/suporte", headers=customer,
                                    data={"category":"question","name":"QA","message":"QA"})
        self.assertEqual(response.status_code,201)
        ticket = response.json()["protocol"]
        for _ in range(5):
            with commercial.transaction() as db:
                db.execute(text("UPDATE support_mail SET due=0 WHERE ticket=:ticket"), {"ticket":ticket})
            support.notify_due()
        with commercial.transaction() as db:
            row = db.execute(text("SELECT attempts,due FROM support_mail WHERE ticket=:ticket"), {"ticket":ticket}).one()
        self.assertEqual(tuple(row),(6,-1))
        self.assertEqual(self.send.call_count,6)
        self.assertEqual(len({call.kwargs["idempotency_key"] for call in self.send.call_args_list}),1)
        support.notify_due()
        self.assertEqual(self.send.call_count,6)
