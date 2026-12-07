"""Sandbox plan changes, with provider requests simulated at the adapter boundary."""

import re
from html import unescape
from time import time
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from plantia import commercial
from plantia.services import stripe_billing as stripe
from test_stripe_modes import LIVE, TEST


def commercial_timestamp(value):
    from plantia.api.commercial import _timestamp
    return _timestamp(value)


class PlanChanges(unittest.TestCase):
    def test_immediate_proration_pending_payment_schedule_and_release(self):
        self.exercise_changes("test", TEST)

    def test_live_proration_pending_payment_schedule_and_release(self):
        self.exercise_changes("live", LIVE)

    def exercise_changes(self, mode, config):
        live = mode == "live"
        sub_id = "sub_changeFixture" + mode
        customer_id = "cus_changeFixture" + mode
        client = TestClient(fixture.app, base_url="https://testserver")
        email = f"plan-change-fixture-{mode}@example.com"
        self.assertTrue(fixture.accounts.register(email, fixture.PASSWORD))
        token = fixture.accounts.login(email, fixture.PASSWORD)
        owner = fixture.accounts.account_for(token)
        headers = {"Authorization": f"Bearer {token}"}
        other_email = f"plan-change-other-{mode}@example.com"
        self.assertTrue(fixture.accounts.register(other_email, fixture.PASSWORD))
        other_token = fixture.accounts.login(other_email, fixture.PASSWORD)
        other = {"Authorization": f"Bearer {other_token}"}
        now = int(time())
        first_end = now + 86400
        plans = {"plus_monthly": 1990, "plus_annual": 14990, "monthly": 3990, "annual": 19990}
        rows = {}
        with commercial.transaction() as db:
            db.execute(text("DELETE FROM rate_windows"))
            db.execute(text("INSERT INTO billing_customers VALUES (:owner,'stripe',:customer)"),
                       {"owner": owner, "customer": customer_id})
            commercial.apply_subscription(db, commercial.SubscriptionSnapshot(
                provider="stripe", external_id=sub_id, account_id=owner, plan="plus_monthly",
                status="active", period_end=first_end, cancel_pending=False, currency="BRL",
                amount=1990, market="BR", checked_at=1))
            previous = db.execute(text("SELECT id FROM commercial_prices WHERE market='BR' AND enabled=1")).scalars().all()
            for plan, amount in plans.items():
                price_id = "price_sw" + plan.replace("_", "")
                commercial.put_price(db, owner, "BR", plan, "BRL", amount, price_id)
                row = db.execute(text("SELECT id FROM commercial_prices WHERE stripe_price=:price"),
                                 {"price": price_id}).scalar_one()
                rows[plan] = (row, price_id)

        def restore():
            with commercial.transaction() as db:
                for _, identifier in rows.values():
                    db.execute(text("DELETE FROM commercial_prices WHERE stripe_price=:price"), {"price": identifier})
                for identifier in previous:
                    db.execute(text("UPDATE commercial_prices SET enabled=1 WHERE id=:id"), {"id": identifier})
        self.addCleanup(restore)
        item = {"id": "si_changeFixture", "quantity": 1, "price": {
                    "id": rows["plus_monthly"][1], "unit_amount": 1990, "currency": "brl", "livemode": live,
                    "recurring": {"interval": "month", "interval_count": 1}},
                "current_period_start": now - 600, "current_period_end": first_end}
        state = {"id": sub_id, "customer": customer_id, "livemode": live,
                 "status": "active", "items": {"data": [item]}, "schedule": None}
        schedule = {"id": "sub_sched_changeFixture", "subscription": state["id"],
                    "customer": state["customer"], "status": "active", "livemode": live,
                    "phases": [{"start_date": item["current_period_start"]}]}
        mutations = []

        def send(path, data=None, idempotency=None):
            if path.startswith("/prices/"):
                plan = next(plan for plan, row in rows.items() if row[1] == path.rsplit("/", 1)[-1])
                return {"active": True, "currency": "brl", "unit_amount": plans[plan], "livemode": live,
                        "recurring": {"interval_count": 1, "interval": "year" if "annual" in plan else "month"}}
            if path == "/invoices/create_preview":
                return {"amount_due": 1700, "currency": "brl", "total_discount_amounts": [{"amount": 0}],
                        "lines": {"data": [{"amount": -290, "parent": {"subscription_item_details": {"proration": True}}}]}}
            if data is not None:
                self.assertTrue(idempotency.startswith(f"planet-{mode}-"))
                mutations.append((path, data, idempotency))
            if path == "/subscriptions/" + sub_id:
                if data is not None:
                    self.assertEqual(data["payment_behavior"], "pending_if_incomplete")
                    self.assertEqual(data["proration_behavior"], "always_invoice")
                    return {**state, "pending_update": {"expires_at": now + 600}}
                return state
            if path == "/subscription_schedules":
                state["schedule"] = schedule["id"]
                return schedule
            if path.endswith("/release"):
                state["schedule"] = None
                return {"status": "released"}
            if path.startswith("/subscription_schedules/"):
                if data is not None:
                    self.assertEqual(data["phases[1][start_date]"], first_end)
                    self.assertEqual(data["phases[1][items][0][price]"], rows["plus_monthly"][1])
                    self.assertEqual(data["phases[0][discounts][0][discount]"], "di_introFixture")
                    self.assertNotIn("phases[1][discounts][0][discount]", data)
                    schedule.update(metadata={"planet_plan_change": "1"},
                                    phases=[schedule["phases"][0], {"start_date": first_end, "items": [
                                        {"price": data["phases[1][items][0][price]"], "quantity": 1}]}])
                return schedule
            self.fail(path)

        route = "/assinatura/trocar"

        def preview(plan):
            response = client.post(route + "/previsualizar", headers=headers, data={"price": rows[plan][0]})
            self.assertEqual(response.status_code, 200, response.text)
            return unescape(re.search('name="quote" value="([^"]+)"', response.text)[1])

        with patch.dict(os.environ, config), patch.object(stripe, "send", side_effect=send):
            self.assertTrue(stripe.ready())
            cards = client.get("/assinatura", headers=headers).text
            # One button per plan card; no separate "change plan" page to go through.
            self.assertNotIn('href="/assinatura/trocar"', cards)
            self.assertIn(fixture.catalog("pt-BR")["commercial.card_current"], cards)
            targets = re.findall(
                r'action="/assinatura/trocar/previsualizar">\s*<input type="hidden" name="price" value="(\d+)"',
                cards,
            )
            self.assertEqual({int(target) for target in targets}, {rows[plan][0] for plan in plans if plan != "plus_monthly"})
            self.assertNotIn('action="/assinatura/checkout"', cards)
            selected = client.get("/assinatura/escolher?plano=annual", headers=headers, follow_redirects=False)
            self.assertEqual(selected.headers["location"], "/assinatura?plano=annual#planos")
            target = client.get(selected.headers["location"], headers=headers).text
            self.assertEqual(target.count('action="/assinatura/trocar/previsualizar"'), 1)
            self.assertIn(f'name="price" value="{rows["annual"][0]}"', target)
            self.assertNotIn('action="/assinatura/checkout"', target)
            same = client.get("/assinatura?plano=plus_monthly", headers=headers).text
            self.assertNotIn('action="/assinatura/trocar/previsualizar"', same)
            self.assertNotIn('action="/assinatura/checkout"', same)
            old_link = client.get(route, headers=headers, follow_redirects=False)
            self.assertEqual((old_link.status_code, old_link.headers["location"]), (303, "/assinatura#planos"))
            quote = preview("monthly")
            confirm = {"quote": quote, "confirm": True}
            self.assertEqual(client.post(route + "/confirmar", headers=other, data=confirm).status_code, 409)
            self.assertEqual(client.post(route + "/confirmar", headers=headers, data={"quote": quote}).status_code, 400)
            if live:
                with patch.dict(os.environ, {"PLANET_STRIPE_LIVE_ENABLED": "0"}):
                    self.assertEqual(client.post(route + "/confirmar", headers=headers, data=confirm).status_code, 503)
                self.assertFalse(mutations)
            response = client.post(route + "/confirmar", headers=headers, data=confirm, follow_redirects=False)
            self.assertEqual(response.headers["location"], "/assinatura?aviso=troca_pendente")
            page = client.get(response.headers["location"], headers=headers).text
            self.assertIn(fixture.catalog("pt-BR")["notice.troca_pendente"], page)
            self.assertEqual(client.get("/api/assinatura", headers=headers).json()["usage"]["tier"], "plus")
            annual = preview("plus_annual")
            upgraded = client.post(route + "/confirmar", headers=headers,
                                   data={"quote": annual, "confirm": True}, follow_redirects=False)
            self.assertEqual(upgraded.headers["location"], "/assinatura?aviso=troca_pendente")
            self.assertEqual(mutations[-1][1]["billing_cycle_anchor"], "now")
            item["price"] = {"id": rows["annual"][1], "unit_amount": 19990, "currency": "brl", "livemode": live,
                             "recurring": {"interval": "year", "interval_count": 1}}
            schedule["phases"][0]["discounts"] = [{"discount": "di_introFixture"}]
            summary = unescape(client.post(route + "/previsualizar", headers=headers,
                                           data={"price": rows["plus_monthly"][0]}).text)
            labels = fixture.catalog("pt-BR")
            for key in ("change_new_plan", "change_price_label", "change_when", "change_charge_now",
                        "change_no_charge", "change_keep", "change_confirm"):
                self.assertIn(labels["commercial." + key], summary)
            self.assertIn(labels["commercial.plan.plus_monthly"], summary)
            self.assertIn(f'datetime="{commercial_timestamp(first_end)}"', summary)
            deferred = preview("plus_monthly")
            scheduled = client.post(route + "/confirmar", headers=headers,
                                    data={"quote": deferred, "confirm": True}, follow_redirects=False)
            self.assertEqual(scheduled.headers["location"], "/assinatura?aviso=troca_agendada")
            page = unescape(client.get(scheduled.headers["location"], headers=headers).text)
            self.assertIn(labels["notice.troca_agendada"], page)
            self.assertIn('id="troca-agendada"', page)
            self.assertIn(labels["commercial.change_scheduled_title"], page)
            self.assertIn('action="/assinatura/trocar/desfazer"', page)
            # While a change waits, other plans explain how to undo it instead of failing later.
            self.assertNotIn('action="/assinatura/trocar/previsualizar"', page)
            self.assertIn(labels["commercial.checkout_reason.change_scheduled"], page)
            self.assertEqual(client.post(route + "/desfazer", headers=other, data={"confirm": True}).status_code, 409)
            undone = client.post(route + "/desfazer", headers=headers, data={"confirm": True}, follow_redirects=False)
            self.assertEqual((undone.status_code, undone.headers["location"]), (303, "/assinatura?aviso=troca_desfeita"))
            page = client.get(undone.headers["location"], headers=headers).text
            self.assertIn(labels["notice.troca_desfeita"], page)
            self.assertNotIn('id="troca-agendada"', page)
            self.assertIsNone(state["schedule"])
