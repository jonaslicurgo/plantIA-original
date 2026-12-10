"""Contextual translation checks for the 12 interface languages.

These tests guard against the word-by-word machine translations found in the
translation audit (e.g. "Abonada" -> "Subscriber", "Género" -> "Gender",
"alto" -> "contralto"). Words that are legitimately identical in two languages
(pt-BR "Página", "Características", "Gatos"…) are listed explicitly instead of
being blocked.
"""

import datetime as dt
import json
import re
import unittest
from pathlib import Path
from types import SimpleNamespace

from jinja2 import Environment, FileSystemLoader

from plantia.i18n import LANGUAGES, catalog, format_date

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "plantia" / "templates"
OTHERS = [code for code in LANGUAGES if code != "es"]

# Spanish-source strings that are spelled the same in another language on purpose.
LEGITIMATELY_EQUAL = {
    "pt-BR": {"Características", "Página", "← Anterior", "✂️ Podada", "✂️ Época de poda", "🐈 Gatos", "💧 Regada",
              "Aplicar", "Identificar", "Identificar planta", "Ordenar por", "Tipo", "Luz", "Temperatura", "Cuidados",
              "Vista previa", "% iluminada", "Ver ficha completa"},
    "it": {"Temperatura", "Tipo"},
}

# key -> {locale: [forbidden substrings]} : wrong senses found in the audit.
WRONG_SENSES = {
    "🧪 Abonada": {"en": ["Subscri"], "fr": ["Abonn"], "de": ["Abonn"], "it": ["Abbon"], "id": ["anggan"],
                  "hi": ["सब्सक्राइ"], "ar": ["مشترك"], "ja": ["購読"], "ko": ["구독"], "zh-Hans": ["订阅"]},
    "Abonada el 12 de junio": {"en": ["Subscri"], "fr": ["Abonn"], "de": ["Abonn"], "it": ["Iscritt"],
                               "id": ["anggan"], "hi": ["सदस्यता"], "ar": ["اشتراك"], "ja": ["購読"],
                               "ko": ["구독"], "zh-Hans": ["订阅"]},
    "Abonada el {fecha}": {"en": ["Subscri"], "fr": ["Abonn"], "de": ["Abonn"], "ja": ["購読"], "zh-Hans": ["订阅"]},
    "Aplicar": {"fr": ["Postuler"], "de": ["Bewerben"], "hi": ["आवेदन"], "ja": ["申し込"], "zh-Hans": ["申请"]},
    "Apply": {"fr": ["Postuler"], "de": ["Bewerben"], "hi": ["आवेदन"], "ja": ["申し込"], "zh-Hans": ["申请"]},
    "Género": {"en": ["Gender"], "fr": ["Sexe"], "de": ["Geschlecht"], "id": ["Kelamin"], "hi": ["लिंग"],
               "ja": ["性別"], "ko": ["성별"], "zh-Hans": ["性别"]},
    "Confianza": {"en": ["Trust"], "de": ["Vertrauen"], "ja": ["信頼"], "zh-Hans": ["信任"]},
    "Confianza:": {"en": ["Trust"], "de": ["Vertrauen"], "ja": ["信頼"], "zh-Hans": ["信任"]},
    "Luz": {"id": ["ringan"]},
    "Suelo": {"en": ["ground"], "pt-BR": ["chão"], "ja": ["地面"], "ko": ["땅"], "zh-Hans": ["地面"]},
    "Riego": {"en": ["Irrigation"], "ja": ["灌漑"], "ko": ["관개"]},
    "Maceta y sustrato": {"pt-BR": ["Pote"], "ja": ["基板"], "ko": ["냄비", "기판"]},
    "🌱 Nuevo sustrato": {"ja": ["基板"], "ko": ["기판"]},
    "Ver ficha completa": {"en": ["complete file"], "pt-BR": ["arquivo"], "fr": ["dossier"], "de": ["Datei"],
                           "ja": ["ファイル"], "ko": ["파일"], "zh-Hans": ["文件"]},
    "Limpiar": {"en": ["Clean"], "de": ["Sauber"], "it": ["Pulito"], "zh-Hans": ["干净"]},
    "Tipo": {"fr": ["Tapez"], "it": ["Digitare"], "id": ["Ketik"], "ar": ["اكتب"]},
    "Eliminar planta": {"fr": ["installation"], "de": ["Anlage"], "ja": ["プラント"]},
    "Plant deleted": {"de": ["Anlage"], "ja": ["プラント"], "hi": ["नष्ट"]},
    "Cuarto menguante": {"pt-BR": ["trimestre"], "fr": ["trimestre"], "de": ["Quartal"], "it": ["trimestre"],
                         "ja": ["四半期"], "ko": ["분기"], "zh-Hans": ["季度"]},
    "Back to home": {"fr": ["maison"], "de": ["Hause"], "it": ["casa"], "id": ["rumah"], "ja": ["家"],
                     "ko": ["집"], "zh-Hans": ["回到家"], "es": ["casa"]},
}

NOTEBOOK_TEMPLATES = ["Regada el {fecha}", "Abonada el {fecha}", "Trasplantada el {fecha}", "Podada el {fecha}",
                      "Floreció el {fecha}", "Cambié el sustrato el {fecha}"]

# The plant is feminine in these languages: notebook entries must agree with it.
FEMININE = {
    "pt-BR": {"💧 Regada": "Regada", "🧪 Abonada": "Adubada", "🪴 Trasplantada": "Transplantada",
              "Regada el 4 de julio": "Regada", "Trasplantada el 20 de abril": "Transplantada",
              "Identificada el {fecha}": "Identificada"},
    "fr": {"💧 Regada": "Arrosée", "🧪 Abonada": "Fertilisée", "🪴 Trasplantada": "Rempotée",
           "Identificada el {fecha}": "Identifiée"},
    "it": {"💧 Regada": "Annaffiata", "🧪 Abonada": "Concimata", "🪴 Trasplantada": "Rinvasata",
           "Identificada el {fecha}": "Identificata"},
}

PLACEHOLDER = re.compile(r"\{\w+\}")


def spanish_source_keys():
    es, en = catalog("es"), catalog("en")
    return [key for key in es if es[key] == key and en.get(key) != key and "." not in key.split(" ")[0]]


class CatalogShapeTests(unittest.TestCase):
    def test_all_languages_have_the_same_keys_and_no_empty_values(self):
        reference = set(catalog("es"))
        for code in LANGUAGES:
            with self.subTest(code=code):
                self.assertEqual(set(catalog(code)), reference)
                self.assertFalse([k for k, v in catalog(code).items() if not str(v).strip()])

    def test_placeholders_survive_translation(self):
        for key, source in catalog("es").items():
            expected = sorted(PLACEHOLDER.findall(source))
            for code in OTHERS:
                with self.subTest(code=code, key=key):
                    self.assertEqual(sorted(PLACEHOLDER.findall(catalog(code)[key])), expected)


class ContextualMeaningTests(unittest.TestCase):
    def test_spanish_source_strings_are_translated(self):
        for code in OTHERS:
            allowed = LEGITIMATELY_EQUAL.get(code, set())
            untranslated = [k for k in spanish_source_keys() if catalog(code)[k] == k and k not in allowed]
            with self.subTest(code=code):
                self.assertEqual(untranslated, [])

    def test_known_wrong_senses_are_gone(self):
        for key, rules in WRONG_SENSES.items():
            for code, words in rules.items():
                value = catalog(code)[key]
                for word in words:
                    with self.subTest(code=code, key=key, word=word):
                        self.assertNotIn(word, value)

    def test_confidence_levels_are_real_words(self):
        for level in ("alto", "medio", "bajo"):
            for code in OTHERS:
                value = catalog(code)[level]
                with self.subTest(code=code, level=level):
                    self.assertNotEqual(value.lower(), level)
                    self.assertNotIn("contralto", value.lower())
                    self.assertNotIn("com.", value)
                    self.assertNotIn(value, {"ألتو", "आल्टो", "アルト", "알토", "中音", "梅迪奥", "巴霍", "바조", "バホ"})

    def test_notebook_entries_agree_with_the_feminine_plant(self):
        for code, expected in FEMININE.items():
            for key, word in expected.items():
                with self.subTest(code=code, key=key):
                    self.assertIn(word, catalog(code)[key])

    def test_interface_labels_keep_initial_capital(self):
        for code in ("en", "pt-BR", "es", "fr", "de", "it", "id"):
            for key in spanish_source_keys():
                value = catalog(code)[key].lstrip("←→ ").lstrip()
                first = next((c for c in value if c.isalpha()), "")
                if key[:1].isupper() and first:
                    with self.subTest(code=code, key=key):
                        self.assertTrue(first.isupper(), value)


class NotebookAndDateTests(unittest.TestCase):
    def render_notebook(self, code):
        env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=True)
        messages = catalog(code)
        planta = SimpleNamespace(id=7, notas_usuario="")
        return env.get_template("partials/cuaderno_planta.html").render(
            planta=planta, origen="detalle", compact=False, focus_cuaderno=False,
            tr=lambda key: messages.get(key, key))

    def test_quick_add_lines_are_written_in_the_selected_language(self):
        for code in LANGUAGES:
            html = self.render_notebook(code)
            templates = re.findall(r'data-journal-template="([^"]+)"', html)
            with self.subTest(code=code):
                self.assertEqual(len(templates), 6)
                self.assertTrue(all(t.count("{fecha}") == 1 for t in templates))
                expected = [catalog(code)[k] for k in NOTEBOOK_TEMPLATES]
                self.assertEqual([t.replace("&#39;", "'") for t in templates], expected)
                if code != "es":
                    self.assertNotIn("Regada el", html)
                    self.assertNotIn(" el {fecha}", html)

    def test_notebook_dates_use_the_page_language(self):
        script = (ROOT / "plantia" / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("Intl.DateTimeFormat(document.documentElement.lang", script)

    def test_dates_follow_each_language(self):
        moment = dt.datetime(2026, 12, 3, 9, 5)
        expected = {"en": "Dec 3, 2026", "pt-BR": "03/12/2026", "es": "03/12/2026", "fr": "03/12/2026",
                    "de": "03.12.2026", "it": "03/12/2026", "id": "03/12/2026", "hi": "03/12/2026",
                    "ar": "03/12/2026", "ja": "2026/12/03", "ko": "2026. 12. 3.", "zh-Hans": "2026/12/03"}
        self.assertEqual(set(expected), set(LANGUAGES))
        for code, text in expected.items():
            with self.subTest(code=code):
                self.assertEqual(format_date(moment, code), text)
                self.assertEqual(format_date(moment, code, True), text + " · 09:05")
        self.assertEqual(format_date(None, "en"), "")

    def test_templates_no_longer_hardcode_day_month_year(self):
        for name in ("detalle.html", "historial.html"):
            source = (TEMPLATES / name).read_text(encoding="utf-8")
            with self.subTest(name=name):
                self.assertNotIn("%d/%m/%Y", source)
                self.assertIn("format_date(", source)
        self.assertIn('tr("Identificada el {fecha}")', (TEMPLATES / "detalle.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()


class RenderedPagesTests(unittest.TestCase):
    """The real pages, rendered by the app for a saved plant, in several languages."""

    def test_plant_sheet_notebook_and_list_follow_the_selected_language(self):
        import os
        from html import unescape
        from unittest.mock import patch

        from fastapi.testclient import TestClient
        from sqlalchemy import text

        import test_regression as fixture
        from plantia import accounts
        from plantia.database import get_engine
        from test_free_access_purchase_gate import VERIFY, identification, unique_photo

        for item in (patch.dict(os.environ, VERIFY), patch.object(accounts, "send_verification")):
            item.start()
            self.addCleanup(item.stop)
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM rate_windows"))
        api = TestClient(fixture.app, base_url="https://testserver")
        api.headers.update(fixture.ORIGIN)
        self.assertEqual(api.post("/conta/cadastro", data={"email": "i18n-context@example.com",
                                                          "password": fixture.PASSWORD}).status_code, 200)
        with identification():
            created = api.post("/api/plantas/identificar", files=unique_photo())
        self.assertEqual(created.status_code, 200, created.text)
        plant = created.json()["id"]
        today = dt.date.today()
        for code in ("en", "fr", "pt-BR", "ja", "ar"):
            api.cookies.set("planet_language", code)
            messages = catalog(code)
            sheet = unescape(api.get(f"/plantas/{plant}").text)
            listing = unescape(api.get("/plantas").text)
            with self.subTest(code=code):
                self.assertIn(messages["Identificada el {fecha}"].split("{fecha}")[0].strip(), sheet)
                self.assertIn(format_date(today, code), listing)
                for key in NOTEBOOK_TEMPLATES:
                    self.assertIn(f'data-journal-template="{messages[key]}"', sheet)
                self.assertIn(messages["🧪 Abonada"], sheet)
                self.assertIn(messages["Familia"], sheet)
                self.assertNotIn("Regada el {fecha}", sheet)
                self.assertNotIn("Identificada el", sheet)
