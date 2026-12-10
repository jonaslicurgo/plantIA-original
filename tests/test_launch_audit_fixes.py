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



class CardRevenueUsesChargedAmounts(Base):
    """The financial panel counts what Stripe charged, once per invoice, and keeps
    local-currency charges (Adaptive Pricing) out of the R$ total."""

    def invoice(self, owner, number, amount, currency="brl", paid_at=None):
        return {"id": f"in_audit{owner}x{number}", "customer": f"cus_audit{owner}", "amount_paid": amount,
                "currency": currency, "status_transitions": {"paid_at": paid_at or 1_800_000_000 + number},
                "parent": {"subscription_details": {"subscription": f"sub_audit{owner}"}}}

    def deliver(self, owner, number, amount, currency="brl", event=None):
        from unittest.mock import patch
        from plantia.services import stripe_billing
        body = {"id": event or f"evt_audit{owner}x{number}", "type": "invoice.paid", "created": 1_800_000_000,
                "data": {"object": self.invoice(owner, number, amount, currency)}}
        with patch.object(stripe_billing, "sync_subscription"):
            stripe_billing.webhook(body)

    def test_promotion_proration_duplicates_and_foreign_currency(self):
        from plantia.api import owner as panel
        owner, _ = self.account(verified=True)
        with commercial.transaction() as db:
            db.execute(text("INSERT INTO billing_customers VALUES (:owner,'stripe',:id)"),
                       {"owner": owner, "id": f"cus_audit{owner}"})
            db.execute(text("""INSERT INTO subscriptions(account_id,provider,external_id,plan,status,period_end,
                cancel_pending,currency,amount,market,checked_at)
                VALUES (:owner,'stripe',:sub,'monthly','active',1900000000,0,'BRL',3990,'BR',1)"""),
                       {"owner": owner, "sub": f"sub_audit{owner}"})
        self.deliver(owner, 1, 2990)                 # Premium promotion month
        self.deliver(owner, 2, 1999)                 # proportional upgrade
        self.deliver(owner, 2, 1999, event=f"evt_audit{owner}dup")  # same invoice delivered again
        self.deliver(owner, 3, 358, currency="usd")  # customer abroad, Adaptive Pricing
        with get_engine().connect() as db:
            fin = panel.finance(db, 1_800_000_000, 1_800_000_100)
        mine = [r for r in fin["payments"] if r["account_id"] == owner]
        self.assertEqual(sorted((r["amount"], r["currency"], r["origin"]) for r in mine),
                         [(358, "USD", "real"), (1999, "BRL", "real"), (2990, "BRL", "real")])
        self.assertEqual(fin["gross_real"], 2990 + 1999)
        self.assertEqual(dict(fin["foreign"]), {"USD": 358})



class IdentificationConfidenceIsCalibrated(unittest.TestCase):
    def result(self, confidence, *candidates):
        from plantia.schemas.planta import IdentificacionGemini
        return IdentificacionGemini(nombre_comun="Sálvia", nombre_cientifico="Salvia guaranitica", confianza=confidence,
                                    candidatos=[{"nombre_cientifico": n, "confianza": c} for n, c in candidates])

    def test_a_plausible_look_alike_caps_high_confidence(self):
        from plantia.services.gemini_service import calibrar_confianza
        self.assertEqual(calibrar_confianza(self.result("alto", ("Salvia guaranitica", "alto"),
                                                        ("Salvia officinalis", "medio"))).confianza, "medio")
        # The same species repeated, or only unlikely rivals, keep the model's confidence.
        self.assertEqual(calibrar_confianza(self.result("alto", ("Salvia guaranitica L.", "alto"),
                                                        ("Salvia officinalis", "bajo"))).confianza, "alto")
        self.assertEqual(calibrar_confianza(self.result("medio", ("Salvia officinalis", "alto"))).confianza, "medio")

    def test_prompt_asks_to_rule_out_congeners(self):
        from plantia.services.gemini_service import PROMPT
        self.assertIn("mismo género", PROMPT)
        self.assertIn("especie parecida más probable", PROMPT)


if __name__ == "__main__":
    unittest.main()
