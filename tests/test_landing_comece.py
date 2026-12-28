"""Versão curta da página de vendas (/comece/): 12 idiomas, origem do anúncio preservada e sem fornecedores."""

import json
import re
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parents[1] / "pagina-vendas" / "site"
LANGS = ("pt-BR", "en", "es", "fr", "de", "it", "ja", "ko", "zh-Hans", "hi", "id", "ar")
VENDORS = re.compile(r"\b(gemini|stripe|railway|resend|fastapi|sqlite|uvicorn|caddy|claude|openai|higgsfield)\b", re.I)


def assigned(name, marker):
    source = (SITE / "i18n" / name).read_text(encoding="utf-8")
    return source[source.index(marker) + len(marker):]


@unittest.skipUnless((SITE / "comece").is_dir(), "versão curta ausente nesta árvore")
class LandingComece(unittest.TestCase):
    def setUp(self):
        self.page = (SITE / "comece" / "index.html").read_text(encoding="utf-8")
        self.own = json.loads(assigned("comece.js", "window.PLANET_I18N_COMECE = ").rstrip().rstrip(";"))

    def test_every_text_exists_in_the_12_languages(self):
        self.assertEqual(set(self.own), set(LANGS))
        for lang in LANGS:
            self.assertEqual(set(self.own[lang]), set(self.own["pt-BR"]), lang)
            self.assertTrue(all(self.own[lang].values()), lang)
        keys = set(re.findall(r'data-i18n(?:-alt)?="([^"]+)"', self.page)) | {"plans.prem.m.terms", "plans.legal"}
        fixes = (SITE / "i18n" / "ajustes.js").read_text(encoding="utf-8")
        for lang in LANGS[1:]:
            source = (SITE / "i18n" / f"{lang}.js").read_text(encoding="utf-8")
            for key in keys - set(self.own[lang]):
                self.assertTrue(f'"{key}"' in source or f'"{key}"' in fixes, (lang, key))

    def test_button_and_campaign_parameters(self):
        self.assertIn('data-app="/experimentar"', self.page)
        self.assertIn('data-app="/conta/entrar"', self.page)
        self.assertIn('startsWith("utm_")', self.page)
        for name in ("fbclid", "ttclid"):
            self.assertIn(f'"{name}"', self.page)
        self.assertIn('<script src="/ads.js"></script>', self.page)
        self.assertNotIn("<video", self.page)

    def test_consent_notice_in_12_languages_and_no_pixel_before_the_choice(self):
        texts = json.loads(assigned("publicidade.js", "window.PLANET_ADS_I18N = ").rstrip().rstrip(";"))
        self.assertEqual(set(texts), set(LANGS))
        for lang in LANGS:
            self.assertEqual(set(texts[lang]), {"link", "label", "text", "policy", "accept", "reject"}, lang)
            self.assertTrue(all(texts[lang].values()), lang)
            self.assertIsNone(VENDORS.search(json.dumps(texts[lang], ensure_ascii=False)), lang)
        script = (SITE / "ads.js").read_text(encoding="utf-8")
        self.assertIn('if (choice === true) load();', script)
        self.assertIn('else ask();', script)
        self.assertIn('if (accepted) load(); else forget();', script)

    def test_names_no_vendor(self):
        for source in (self.page, json.dumps(self.own, ensure_ascii=False)):
            self.assertIsNone(VENDORS.search(source))


if __name__ == "__main__":
    unittest.main()
