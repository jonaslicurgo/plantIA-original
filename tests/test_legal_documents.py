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
