"""Políticas padronizadas e ausência de fornecedores/tecnologia nas páginas públicas, nos 12 idiomas."""

import json
import re
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

import test_regression as fixture
from plantia.i18n import LANGUAGES, catalog, legal_catalog

ROOT = Path(__file__).resolve().parents[1]
VENDORS = re.compile(r"\b(gemini|stripe|railway|resend|fastapi|sqlite|uvicorn|caddy|claude|openai|higgsfield)\b", re.I)
PUBLIC_KEYS = ("Analizando tu planta con Gemini…", "Gemini ha identificado tu planta.", "library.ai_summary",
               "privacy.processing", "support.mail.refund_succeeded", "commercial.change_updated",
               "commercial.change_payment_pending", "commercial.test_mode", "support.refund_invoice",
               "commercial.renewal_cancel_details", "commercial.terms_cancellation", "support.refund_info")


class PublicDisclosure(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(fixture.app, base_url="https://testserver")

    def test_legal_texts_name_no_vendor_and_keep_refund_policy_in_all_languages(self):
        self.assertEqual(len(LANGUAGES), 12)
        for lang in LANGUAGES:
            legal = legal_catalog(lang)
            body = json.dumps(legal, ensure_ascii=False)
            self.assertIsNone(VENDORS.search(body), lang)
            refunds = " ".join(p for _, p in legal["refunds"]["sections"])
            self.assertIn("49", refunds, lang)        # direito de arrependimento (CDC art. 49)
            self.assertIn("14", refunds, lang)        # prazo da União Europeia
            self.assertIn("PLANET-IA", refunds, lang)  # análise individual pela administração
            for key in PUBLIC_KEYS:
                self.assertIsNone(VENDORS.search(catalog(lang)[key]), (lang, key))

    def test_rendered_legal_pages_show_contact_and_no_vendor(self):
        for lang in LANGUAGES:
            self.client.cookies.set("planet_language", lang)
            for path in ("/termos", "/privacidade", "/cancelamento-e-reembolso"):
                page = self.client.get(path)
                self.assertEqual(page.status_code, 200, (lang, path))
                self.assertIn("mailto:planetia.contato@gmail.com", page.text, (lang, path))
                visible = re.sub(r"<script.*?</script>|<[^>]+>", " ", page.text, flags=re.S)
                self.assertIsNone(VENDORS.search(visible), (lang, path, VENDORS.search(visible)))
            if lang == "ar":
                self.assertIn('dir="rtl"', self.client.get("/termos").text)

    def test_sales_page_names_no_vendor_and_states_refund_policy(self):
        site = ROOT / "pagina-vendas" / "site"
        if not site.is_dir():
            self.skipTest("a página de vendas não faz parte desta branch")
        for name in ("index.html", "config.js", "i18n/ajustes.js"):
            source = re.sub(r"https://[a-z0-9.-]+\.up\.railway\.app", "", (site / name).read_text(encoding="utf-8"))
            self.assertIsNone(VENDORS.search(source), name)  # o endereço técnico do app sai com o domínio próprio
        fixes = (site / "i18n" / "ajustes.js").read_text(encoding="utf-8")
        self.assertEqual(fixes.count('"faq.a6"'), 12)
        self.assertEqual(fixes.count('"foot.contact"'), 12)


if __name__ == "__main__":
    unittest.main()


class LanguageFromSalesPage(unittest.TestCase):
    def test_lang_param_is_used_and_remembered(self):
        client = TestClient(fixture.app, base_url="https://testserver")
        page = client.get("/conta/entrar?lang=ja")
        self.assertEqual(page.status_code, 200)
        self.assertIn('lang="ja"', page.text)
        self.assertEqual(client.cookies.get("planet_language"), "ja")
        self.assertIn('lang="ja"', client.get("/conta/cadastro").text)

    def test_unknown_lang_param_is_ignored(self):
        client = TestClient(fixture.app, base_url="https://testserver")
        client.get("/conta/entrar?lang=xx")
        self.assertIsNone(client.cookies.get("planet_language"))


class CanonicalDomain(unittest.TestCase):
    def test_old_address_redirects_only_when_enabled(self):
        import os
        from unittest.mock import patch
        client = TestClient(fixture.app, base_url="https://antigo.example", follow_redirects=False)
        env = {"PLANET_PUBLIC_ORIGIN": "https://app-planet.example", "PLANET_CANONICAL_REDIRECT": "1"}
        with patch.dict(os.environ, env):
            page = client.get("/conta/entrar?lang=ja")
            self.assertEqual(page.status_code, 301)
            self.assertEqual(page.headers["location"], "https://app-planet.example/conta/entrar?lang=ja")
            self.assertEqual(client.get("/health").status_code, 200)
        with patch.dict(os.environ, {"PLANET_PUBLIC_ORIGIN": "https://app-planet.example"}):
            os.environ.pop("PLANET_CANONICAL_REDIRECT", None)
            self.assertEqual(client.get("/conta/entrar").status_code, 200)


class LegacyOrigin(unittest.TestCase):
    def test_old_address_forms_accepted_only_when_listed(self):
        import os
        from unittest.mock import patch
        client = TestClient(fixture.app, base_url="https://antigo.example")
        form = {"email": "ninguem@example.com", "password": "senha-errada-123"}
        headers = {"origin": "https://antigo.example"}
        with patch.dict(os.environ, {"PLANET_PUBLIC_ORIGIN": "https://app-planet.example"}):
            os.environ.pop("PLANET_LEGACY_ORIGINS", None)
            self.assertEqual(client.post("/conta/entrar", data=form, headers=headers).status_code, 403)
            os.environ["PLANET_LEGACY_ORIGINS"] = "https://antigo.example"
            self.assertNotEqual(client.post("/conta/entrar", data=form, headers=headers).status_code, 403)
            other = TestClient(fixture.app, base_url="https://outro.example")
            self.assertEqual(other.post("/conta/entrar", data=form, headers={"origin": "https://antigo.example"}).status_code, 403)
