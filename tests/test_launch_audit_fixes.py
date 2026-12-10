"""Fixes from the launch audit.

1. Saving the plant notebook follows Post/Redirect/Get: the browser ends on the
   plant page, so reloading does not resend the form nor land on a 405 page.
2. The quota renewal date is shown in each language's date format, not ISO.
"""

import datetime as dt
from html import unescape
import re
import unittest

from sqlalchemy import text

import test_regression as fixture
from test_free_access_purchase_gate import Base, identification, unique_photo
from plantia import commercial
from plantia.database import get_engine
from plantia.i18n import LANGUAGES, catalog, format_date


def visible(page):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", page)))


class NotebookPostRedirectGet(Base):
    def setUp(self):
        super().setUp()
        self.owner, self.api = self.account(verified=True)
        with identification():
            response = self.api.post("/api/plantas/identificar", files=unique_photo())
        self.assertEqual(response.status_code, 200, response.text)
        self.plant = response.json()["id"]
        self.web = self.client()
        self.web.headers.update(fixture.ORIGIN)
        self.web.headers["Authorization"] = self.api.headers["Authorization"]

    def test_saving_notes_redirects_to_the_plant_page_with_a_notice(self):
        for origin in ("detalle", "index"):
            with self.subTest(origin=origin):
                note = f"Regada hoje ({origin})"
                response = self.web.post(f"/plantas/{self.plant}/notas", follow_redirects=False,
                                         data={"notas_usuario": note, "redirect": origin})
                self.assertEqual(response.status_code, 303)
                self.assertEqual(response.headers["location"],
                                 f"/plantas/{self.plant}?aviso=nota_salva#cuaderno-planta")
                page = self.web.get(response.headers["location"])
                self.assertEqual(page.status_code, 200)
                self.assertIn(catalog("pt-BR")["notice.nota_salva"], visible(page.text))
                self.assertIn(note, unescape(page.text))

    def test_another_account_cannot_save_notes(self):
        _, intruder = self.account(verified=True)
        intruder.headers.update(fixture.ORIGIN)
        response = intruder.post(f"/plantas/{self.plant}/notas", data={"notas_usuario": "x"}, follow_redirects=False)
        self.assertEqual(response.status_code, 404)
        with get_engine().connect() as db:
            notes = db.execute(text("SELECT notas_usuario FROM plantas WHERE id=:id"), {"id": self.plant}).scalar()
        self.assertNotEqual(notes, "x")

    def test_notice_is_translated_in_every_language(self):
        for code in LANGUAGES:
            value = catalog(code).get("notice.nota_salva")
            self.assertTrue(value and value != "notice.nota_salva", code)


class LocalizedRenewalDate(Base):
    def test_format_date_accepts_iso_strings(self):
        self.assertEqual(format_date("2027-01-01", "pt-BR"), "01/01/2027")
        self.assertEqual(format_date("2027-01-01", "en"), format_date(dt.date(2027, 1, 1), "en"))
        self.assertEqual(format_date("2027-01-01", "de"), "01.01.2027")
        self.assertEqual(format_date("2027-01-01", "ja"), "2027/01/01")
        self.assertEqual(format_date("", "pt-BR"), "")

    def test_subscription_page_and_quota_error_use_the_local_format(self):
        owner, api = self.account(verified=True)
        api.headers.update(fixture.ORIGIN)
        with get_engine().connect() as db:
            renews = commercial.allowance(db, owner)["renews_on"]
        local = format_date(renews, "pt-BR")
        page = visible(api.get("/assinatura").text)
        self.assertIn(local, page)
        self.assertNotIn(renews + " (UTC)", page)
        statuses = []
        for _ in range(4):
            with identification():
                response = api.post("/api/plantas/identificar", files=unique_photo())
            statuses.append(response.status_code)
        self.assertEqual(statuses, [200, 200, 200, 429])
        self.assertIn(local + " (UTC).", response.json()["detail"])
        self.assertNotIn(renews, response.json()["detail"])


if __name__ == "__main__":
    unittest.main()
