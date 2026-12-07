"""Launch usability: a clear next step after every operation and every error, in every language."""

from datetime import date
from html import unescape
import json
import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from plantia import accounts
from plantia.database import get_engine
from test_free_access_purchase_gate import VERIFY, identification, unique_photo

LOCALES = Path(__file__).resolve().parents[1] / "plantia" / "locales"
NOTICES = ("email_confirmado", "perfil_salvo", "cuidado_agendado", "cuidado_concluido", "cuidado_reagendado")


class LaunchUsability(unittest.TestCase):
    def setUp(self):
        for item in (patch.dict(os.environ, VERIFY), patch.object(accounts, "send_verification")):
            item.start()
            self.addCleanup(item.stop)
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM rate_windows"))
        self.messages = fixture.catalog("pt-BR")

    def web(self, email, *, verified=False):
        api = TestClient(fixture.app, base_url="https://testserver")
        api.headers.update(fixture.ORIGIN)
        self.assertEqual(api.post("/conta/cadastro", data={"email": email, "password": fixture.PASSWORD}).status_code, 200)
        if verified:
            with get_engine().begin() as db:
                db.execute(text("UPDATE accounts SET email_verified=1 WHERE email=:e"), {"e": email})
        return api

    def plant(self, api):
        with identification():
            response = api.post("/api/plantas/identificar", files=unique_photo())
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["id"]

    def test_confirming_the_email_shows_a_confirmation(self):
        email = "ux-confirm@example.com"
        api = self.web(email)
        code = accounts.send_verification.call_args.args[1]
        done = api.post("/conta/verificar", data={"email": email, "password": fixture.PASSWORD, "token": code},
                        follow_redirects=False)
        self.assertEqual(done.headers["location"], "/?aviso=email_confirmado")
        self.assertIn(self.messages["notice.email_confirmado"], api.get(done.headers["location"]).text)
        # Only known notices are shown; anything else in the address is ignored.
        page = api.get("/?aviso=%3Cscript%3Ealert(1)%3C/script%3E").text
        self.assertNotIn("flash-notice", page)
        self.assertNotIn("<script>alert", page)

    def test_garden_suggests_today_and_confirms_each_operation(self):
        api = self.web("ux-garden@example.com")
        plant = self.plant(api)
        page = api.get(f"/jardim/{plant}").text
        self.assertIn(f'name="due_on" value="{date.today().isoformat()}"', page)
        saved = api.post(f"/jardim/{plant}/tarefas", data={"kind": "water", "due_on": date.today().isoformat()})
        self.assertIn(self.messages["notice.cuidado_agendado"], saved.text)
        profile = api.post(f"/jardim/{plant}/perfil", data={"nickname": "Samambaia da sala", "location": "Sala"})
        self.assertIn(self.messages["notice.perfil_salvo"], profile.text)
        task = re.search(rf'/jardim/{plant}/tarefas/(\d+)/concluir', saved.text)[1]
        later = api.post(f"/jardim/{plant}/tarefas/{task}/reagendar", data={"due_on": "2030-01-02"})
        self.assertIn(self.messages["notice.cuidado_reagendado"], later.text)
        done = api.post(f"/jardim/{plant}/tarefas/{task}/concluir")
        self.assertIn(self.messages["notice.cuidado_concluido"], done.text)

    def test_errors_offer_the_way_back_to_the_section(self):
        api = self.web("ux-errors@example.com")
        page = api.get("/jardim/987654")
        self.assertEqual(page.status_code, 404)
        self.assertIn('href="/jardim"', page.text)
        self.assertIn('href="/"', page.text)
        missing = api.get("/pagina-que-nao-existe")
        self.assertIn(self.messages["Not Found"], unescape(missing.text))
        self.assertNotIn("Not Found", missing.text)

    def test_nothing_to_change_goes_to_the_plans_instead_of_an_error(self):
        api = self.web("ux-change@example.com")
        response = api.get("/assinatura/trocar", follow_redirects=False)
        self.assertEqual((response.status_code, response.headers["location"]), (303, "/assinatura#planos"))

    def test_sign_in_error_keeps_the_typed_email_but_never_the_password(self):
        api = TestClient(fixture.app, base_url="https://testserver")
        api.headers.update(fixture.ORIGIN)
        page = api.post("/conta/entrar", data={"email": "someone@example.com", "password": "wrong-password-1"})
        self.assertEqual(page.status_code, 401)
        self.assertIn('value="someone@example.com"', page.text)
        self.assertNotIn("wrong-password-1", page.text)

    def test_recovery_opens_the_code_step_directly(self):
        api = TestClient(fixture.app, base_url="https://testserver")
        api.headers.update(fixture.ORIGIN)
        with patch.dict(os.environ, {"PLANET_PUBLIC_ORIGIN": "https://testserver", "PLANET_RESEND_API_KEY": "re_x",
                                     "PLANET_RESEND_FROM": "PLANET-IA <a@example.com>"}), \
                patch.object(accounts, "send_recovery"):
            for email in ("nobody@example.com", "ux-recover@example.com"):
                page = api.post("/conta/recuperar", data={"email": email}).text
                self.assertIn('action="/conta/redefinir"', page)
                self.assertIn('name="token"', page)
                self.assertIn(self.messages["If the account exists, a recovery code will be sent"], unescape(page))

    def test_support_explains_why_the_form_is_missing(self):
        api = self.web("ux-support@example.com")
        page = unescape(api.get("/suporte").text)
        self.assertIn(self.messages["privacy.required_purchase"], page)
        self.assertIn('href="/conta/verificar?motivo=compra"', page)
        anonymous = unescape(TestClient(fixture.app, base_url="https://testserver").get("/suporte").text)
        self.assertIn(self.messages["Sign in to continue"], anonymous)

    def test_plant_search_has_an_accessible_name(self):
        api = self.web("ux-search@example.com")
        self.assertRegex(api.get("/plantas").text, r'<input type="search" name="q"[^>]*aria-label="[^"]+"')

    def test_every_language_has_the_new_messages_and_no_laptop_wording(self):
        for path in sorted(LOCALES.glob("*.json")):
            with self.subTest(locale=path.stem):
                messages = json.loads(path.read_text(encoding="utf-8"))
                for notice in NOTICES:
                    self.assertTrue(messages["notice." + notice].strip())
                for key in ("Ahora empieza tu cuaderno", ": registra lo que vaya pasando con ella.",
                            "Empieza tu cuaderno con la primera anotación", "Guardar en el cuaderno"):
                    self.assertNotRegex(messages[key], "노트북|ノートブック|notebook com|起動")
                for key in ("Not Found", "Invalid request", "Method Not Allowed", "Request blocked", "Too many requests"):
                    # Plain words with a next step, never a bare protocol status.
                    english = json.loads((LOCALES / "en.json").read_text(encoding="utf-8"))
                    self.assertNotIn(messages[key], {"Not Found", "Invalid request", "Method Not Allowed", "Request blocked"})
                    self.assertGreater(len(messages[key]), 12 if path.stem in ("ja", "ko", "zh-Hans") else 25, key)
                    self.assertGreater(len(english[key]), 25)


if __name__ == "__main__":
    unittest.main()
