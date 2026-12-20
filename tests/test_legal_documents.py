"""Public, localized legal drafts keep their original routes."""

import unittest
from html import unescape

from fastapi.testclient import TestClient

import test_regression as fixture
from plantia.i18n import legal_catalog


class LegalDocuments(unittest.TestCase):
    def test_three_public_policies_in_all_twelve_languages(self):
        client = TestClient(fixture.app, base_url="https://testserver")
        paths = {"terms": "/termos", "privacy": "/privacidade", "refunds": "/cancelamento-e-reembolso"}
        for locale in fixture.LANGUAGES:
            messages = legal_catalog(locale)
            for policy, route in paths.items():
                with self.subTest(locale=locale, policy=policy):
                    response = client.get(route, headers={"Accept-Language": locale}, follow_redirects=False)
                    self.assertEqual(response.status_code, 200)
                    body = unescape(response.text)
                    self.assertIn(messages["draft"], body)
                    self.assertIn(messages[policy]["title"], body)
                    for heading, paragraph in messages[policy]["sections"]:
                        self.assertIn(heading, body)
                        self.assertIn(paragraph, body)
                    for link in set(paths.values()) - {route}:
                        self.assertIn(f'href="{link}"', response.text)
                    if locale == "ar":
                        self.assertIn('<html lang="ar" dir="rtl">', response.text)


class SellerIdentity(unittest.TestCase):
    """Decreto 7.962/2013 art. 2º: fornecedor identificado; dados só por variáveis de ambiente (nunca no repositório)."""
    ENV = {"PLANET_SELLER_NAME": "Empresa Teste <b>X</b>", "PLANET_SELLER_CNPJ": "00.000.000/0001-00",
           "PLANET_SELLER_ADDRESS": "Rua Exemplo, 1, Cidade/UF"}

    def setUp(self):
        self.client = TestClient(fixture.app, base_url="https://testserver")

    def test_nothing_shown_without_the_three_values(self):
        from unittest.mock import patch
        for env in ({}, {**self.ENV, "PLANET_SELLER_CNPJ": "123"}, {**self.ENV, "PLANET_SELLER_ADDRESS": ""}):
            with self.subTest(env=env), patch.dict("os.environ", {k: "" for k in self.ENV} | env):
                for path in ("/termos", "/"):
                    self.assertNotIn("seller-identity", self.client.get(path, follow_redirects=False).text)

    def test_shown_escaped_in_legal_pages_and_footer_in_twelve_languages(self):
        from unittest.mock import patch
        with patch.dict("os.environ", self.ENV):
            for locale in fixture.LANGUAGES:
                for path in ("/termos", "/privacidade", "/cancelamento-e-reembolso"):
                    with self.subTest(locale=locale, path=path):
                        text = self.client.get(path, headers={"Accept-Language": locale}).text
                        self.assertEqual(text.count('class="seller-identity"'), 2)  # no documento e no rodapé
                        self.assertIn("CNPJ 00.000.000/0001-00", text)
                        self.assertIn("Empresa Teste &lt;b&gt;X&lt;/b&gt;", text)
                        self.assertNotIn("<b>X</b>", text)
                        self.assertIn("planetia.contato@gmail.com", text)
