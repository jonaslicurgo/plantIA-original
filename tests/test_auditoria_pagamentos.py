"""Auditoria financeira (T19): regressões de pagamentos, tudo simulado.

Nenhuma chamada sai do processo: toda resposta do processador de pagamentos é
simulada com `patch.object(stripe, "send")`. Nenhuma cobrança real nem Sandbox.

Testes marcados com `expectedFailure` reproduzem falhas reais encontradas na
auditoria (ver PAGAMENTOS.md); quando a correção for aplicada, o teste passa a
"unexpected success" e a marca deve ser removida.
Decisão de 16/12 (coordenador): A1, A2 e A3 mudam regras comerciais aprovadas (o
administrador decide acesso em disputas e reembolsos feitos fora do app; a promoção do
Premium é regra comercial). Ficam como PROPOSTA ao proprietário; não corrigir sem autorização.
"""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from threading import Barrier
from time import sleep, time, time_ns
import unittest
from itertools import count
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import text

import test_regression as fixture
from test_stripe_modes import TEST, signature
from plantia import commercial, refunds
from plantia.services import ai_meter, pix, stripe_billing as stripe

SEQ = count(1)
DAY = 86400


def new_account(prefix):
    email = f"{prefix}-{time_ns()}@example.com"
    fixture.accounts.register(email, fixture.PASSWORD)
    token = fixture.accounts.login(email, fixture.PASSWORD)
    return fixture.accounts.account_for(token), {"Authorization": f"Bearer {token}"}


def provider_price(identifier, amount, interval="month", currency="brl"):
    return {"id": identifier, "active": True, "livemode": False, "currency": currency, "unit_amount": amount,
            "product": "prod_" + identifier[6:], "recurring": {"interval": interval, "interval_count": 1}}


class Base(unittest.TestCase):
    """Conta própria, cliente do processador e um preço Plus mapeado (simulado)."""

    plan, amount = "plus_monthly", 1990

    def setUp(self):
        n = next(SEQ)
        self.owner, self.headers = new_account("auditoria")
        self.api = TestClient(fixture.app, base_url="https://testserver")
        self.customer = f"cus_aud{self.owner}x{n}"
        self.sub_id = f"sub_aud{self.owner}x{n}"
        self.offer = provider_price(f"price_aud{self.owner}x{n}", self.amount)
        with commercial.transaction() as db:
            db.execute(text("DELETE FROM rate_windows"))
            self.previous = db.execute(text("""SELECT id FROM commercial_prices
                WHERE market='BR' AND plan=:plan AND enabled=1"""), {"plan": self.plan}).scalar_one()
            commercial.put_price(db, self.owner, "BR", self.plan, "BRL", self.amount, self.offer["id"])
            self.mapping = db.execute(text("SELECT id FROM commercial_prices WHERE stripe_price=:p"),
                                      {"p": self.offer["id"]}).scalar_one()
            db.execute(text("INSERT INTO billing_customers VALUES (:o,'stripe',:c)"),
                       {"o": self.owner, "c": self.customer})
        self.addCleanup(self.restore)
        env = patch.dict(os.environ, TEST)
        env.start()
        self.addCleanup(env.stop)

    def restore(self):
        with commercial.transaction() as db:
            db.execute(text("DELETE FROM checkout_pending WHERE account_id=:o"), {"o": self.owner})
            db.execute(text("DELETE FROM commercial_prices WHERE id=:id"), {"id": self.mapping})
            db.execute(text("UPDATE commercial_prices SET enabled=1 WHERE id=:id"), {"id": self.previous})

    def snapshot(self, status="active", period=None, price=None, quantity=1):
        return {"id": self.sub_id, "customer": self.customer, "livemode": False, "status": status,
                "cancel_at_period_end": False,
                "items": {"data": [{"price": price or self.offer, "quantity": quantity,
                                    "current_period_end": period or int(time()) + 20 * DAY}]}}

    def plan_now(self):
        with commercial.transaction() as db:
            return commercial.active_plan(db, self.owner)

    def deliver(self, state, event_id):
        with patch.object(stripe, "send", return_value=state) as send:
            stripe.webhook({"id": event_id, "type": "customer.subscription.updated",
                            "data": {"object": {"id": state["id"]}}})
        return send


class WebhookForgery(Base):
    def post(self, body, header):
        return self.api.post("/api/stripe/webhook", content=body, headers={"Stripe-Signature": header})

    def event(self, **extra):
        return json.dumps({"id": f"evt_aud{next(SEQ)}", "type": "customer.subscription.updated", "livemode": False,
                           "data": {"object": {"id": self.sub_id}}, **extra}).encode()

    def test_unsigned_or_wrongly_signed_webhook_never_grants_access(self):
        body = self.event()
        with patch.object(stripe, "send", return_value=self.snapshot()) as send:
            self.assertEqual(self.post(body, "").status_code, 400)
            self.assertEqual(self.post(body, "t=1,v1=" + "0" * 64).status_code, 400)
            self.assertEqual(self.post(body, signature(body, "whsec_attacker")).status_code, 400)
            send.assert_not_called()
        self.assertEqual(self.plan_now(), "free")

    def test_replayed_signature_outside_tolerance_is_rejected(self):
        import hashlib
        import hmac
        body = self.event()
        stamp = str(int(time()) - 3600)
        digest = hmac.new(b"whsec_test_fixture", stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
        with patch.object(stripe, "send", return_value=self.snapshot()) as send:
            self.assertEqual(self.post(body, f"t={stamp},v1={digest}").status_code, 400)
            send.assert_not_called()

    def test_tampered_body_after_signing_is_rejected(self):
        body = self.event()
        header = signature(body, "whsec_test_fixture")
        with patch.object(stripe, "send", return_value=self.snapshot()):
            self.assertEqual(self.post(body.replace(b"customer.subscription.updated", b"customer.subscription.created"),
                                       header).status_code, 400)

    def test_signed_event_body_is_never_trusted_the_provider_state_decides(self):
        # Envelope claims "active"; the provider (source of truth) says incomplete.
        body = self.event()
        claimed = json.loads(body)
        claimed["data"]["object"].update(status="active", current_period_end=int(time()) + 30 * DAY)
        body = json.dumps(claimed).encode()
        with patch.object(stripe, "send", return_value=self.snapshot("incomplete")):
            self.assertEqual(self.post(body, signature(body, "whsec_test_fixture")).status_code, 200)
        self.assertEqual(self.plan_now(), "free")

    def test_live_mode_event_is_rejected_by_test_endpoint(self):
        body = self.event(livemode=True)
        self.assertEqual(self.post(body, signature(body, "whsec_test_fixture")).status_code, 400)


class AccessDecisions(Base):
    def test_active_subscription_grants_then_duplicate_event_is_not_reprocessed(self):
        state = self.snapshot()
        send = self.deliver(state, "evt_audDup1")
        self.assertEqual(send.call_count, 1)
        self.assertEqual(self.plan_now(), self.plan)
        again = self.deliver(self.snapshot("canceled"), "evt_audDup1")  # same id, different provider state
        again.assert_not_called()
        self.assertEqual(self.plan_now(), self.plan)

    def test_stale_snapshot_cannot_overwrite_newer_state(self):
        newer = commercial.SubscriptionSnapshot(
            provider="stripe", external_id=self.sub_id, account_id=self.owner, plan=self.plan, status="canceled",
            period_end=int(time()) + DAY, cancel_pending=False, currency="BRL", amount=self.amount, market="BR",
            checked_at=time_ns())
        older = newer.model_copy(update={"status": "active", "checked_at": newer.checked_at - 10**9})
        with commercial.transaction() as db:
            commercial.apply_subscription(db, newer)
            self.assertFalse(commercial.apply_subscription(db, older))
        self.assertEqual(self.plan_now(), "free")

    def test_unknown_price_or_quantity_never_grants_paid_access(self):
        rogue = provider_price("price_audRogue", 100)
        self.deliver(self.snapshot(price=rogue), "evt_audRogue1")
        self.assertEqual(self.plan_now(), "free")
        self.deliver(self.snapshot(quantity=3), "evt_audQty1")
        self.assertEqual(self.plan_now(), "free")

    def test_price_amount_mismatch_with_catalog_never_grants_access(self):
        cheap = dict(self.offer, unit_amount=1)  # same id, other amount: _same_price must fail
        self.deliver(self.snapshot(price=cheap), "evt_audCheap1")
        self.assertEqual(self.plan_now(), "free")

    def test_failed_or_unpaid_states_remove_access_and_period_end_is_enforced(self):
        for index, status in enumerate(("past_due", "unpaid", "incomplete", "paused", "canceled", "incomplete_expired")):
            self.deliver(self.snapshot(status), f"evt_audSt{index}")
            self.assertEqual(self.plan_now(), "free", status)
        self.deliver(self.snapshot("active", period=int(time()) - 5), "evt_audEnd1")
        self.assertEqual(self.plan_now(), "free")

    def test_subscription_of_another_customer_cannot_be_attached(self):
        other, _ = new_account("auditoria-outro")
        state = self.snapshot()
        self.deliver(state, "evt_audOwn1")
        hijack = dict(state, customer="cus_audOther" + str(other))
        with commercial.transaction() as db:
            db.execute(text("INSERT INTO billing_customers VALUES (:o,'stripe',:c)"),
                       {"o": other, "c": hijack["customer"]})
        with self.assertRaises(stripe.InvalidEvent):
            self.deliver(hijack, "evt_audOwn2")
        with commercial.transaction() as db:
            self.assertEqual(commercial.active_plan(db, other), "free")

    def test_provider_outage_leaves_state_unchanged_and_event_retryable(self):
        self.deliver(self.snapshot(), "evt_audOut0")
        with patch.object(stripe, "send", side_effect=stripe.BillingError):
            with self.assertRaises(stripe.BillingError):
                stripe.webhook({"id": "evt_audOut1", "type": "customer.subscription.deleted",
                                "data": {"object": {"id": self.sub_id}}})
        self.assertEqual(self.plan_now(), self.plan)
        with commercial.transaction() as db:  # not recorded as seen: Stripe's retry is processed
            self.assertIsNone(db.execute(text("SELECT 1 FROM billing_events WHERE event_id='evt_audOut1'")).scalar())
        self.deliver(self.snapshot("canceled"), "evt_audOut1")
        self.assertEqual(self.plan_now(), "free")

    def test_cancel_at_period_end_keeps_access_until_period_end(self):
        state = self.snapshot()
        state["cancel_at_period_end"] = True
        self.deliver(state, "evt_audCancel1")
        self.assertEqual(self.plan_now(), self.plan)
        with commercial.transaction() as db:
            self.assertEqual(commercial.current_subscription(db, self.owner)["cancel_pending"], 1)

    def test_duplicate_invoice_is_counted_once(self):
        invoice = {"id": "in_audDup" + str(self.owner), "customer": self.customer, "amount_paid": 1990,
                   "currency": "brl", "subscription": self.sub_id}
        for event_id in ("evt_audInv1", "evt_audInv2"):
            stripe.record_invoice(invoice, self.sub_id, {"id": event_id, "created": int(time())})
        with commercial.transaction() as db:
            self.assertEqual(db.execute(text("SELECT count(*) FROM card_invoices WHERE invoice_id=:i"),
                                        {"i": invoice["id"]}).scalar(), 1)


class CheckoutManipulation(Base):
    def provider(self, created):
        def send(path, data=None, idempotency=None, **_):
            if path == "/prices/" + self.offer["id"]:
                return self.offer
            if path.startswith("/subscriptions?"):
                return {"data": [], "has_more": False}
            if path == "/checkout/sessions":
                created.append(data)
                return {"id": "cs_aud" + str(self.owner), "url": "https://checkout.stripe.com/c/pay/cs_aud"}
            raise AssertionError(path)
        return send

    def test_server_decides_price_currency_and_plan_client_extras_are_ignored(self):
        created = []
        with patch.object(stripe, "send", side_effect=self.provider(created)):
            response = self.api.post("/assinatura/checkout", headers=self.headers, follow_redirects=False,
                                     data={"price": self.mapping, "amount": 1, "unit_amount": 1, "currency": "usd",
                                           "plan": "annual", "coupon": "FREE100", "discounts[0][coupon]": "FREE100",
                                           "mode": "payment", "success_url": "https://evil.example"})
        self.assertEqual(response.status_code, 303, response.text)
        sent = created[0]
        self.assertEqual(sent["line_items[0][price]"], self.offer["id"])
        self.assertEqual(sent["mode"], "subscription")
        self.assertEqual(sent["payment_method_types[0]"], "card")
        self.assertNotIn("discounts[0][coupon]", sent)
        self.assertTrue(sent["success_url"].endswith("/assinatura") and "evil" not in json.dumps(sent))
        self.assertFalse(any(k.startswith("line_items[0][price_data]") for k in sent))

    def test_unknown_disabled_or_unmapped_price_id_is_refused_without_provider_call(self):
        with commercial.transaction() as db:
            unmapped = db.execute(text("""SELECT id FROM commercial_prices WHERE enabled=1
                AND stripe_price IS NULL LIMIT 1""")).scalar()
        with patch.object(stripe, "send") as send:
            for price in (999999, self.previous, unmapped or 999998):
                response = self.api.post("/assinatura/checkout", headers=self.headers, follow_redirects=False,
                                         data={"price": price})
                self.assertIn(response.status_code, {409, 503}, price)
            send.assert_not_called()
        self.assertEqual(self.plan_now(), "free")

    def test_fake_checkout_return_does_not_grant_access(self):
        for query in ("?session_id=cs_test_fake&status=complete", "?success=true&plan=annual&paid=1",
                      "?checkout=success&redirect_status=succeeded"):
            with patch.object(stripe, "send") as send:
                self.api.get("/assinatura" + query, headers=self.headers)
                self.api.get("/api/assinatura" + query, headers=self.headers)
                send.assert_not_called()
        self.assertEqual(self.plan_now(), "free")

    def test_paying_account_cannot_open_a_second_card_checkout(self):
        self.deliver(self.snapshot(), "evt_audDbl1")
        with patch.object(stripe, "send") as send:
            response = self.api.post("/assinatura/checkout", headers=self.headers, follow_redirects=False,
                                     data={"price": self.mapping})
            self.assertEqual(response.status_code, 409)
            send.assert_not_called()

    def test_pix_amount_comes_from_the_server_catalog_only(self):
        with commercial.transaction() as db:
            tampered = db.execute(text("""SELECT id FROM commercial_prices WHERE market='INTL' AND enabled=1
                LIMIT 1""")).scalar()
        with patch.object(stripe, "send") as send, patch.object(pix, "enabled", return_value=True):
            response = self.api.post("/assinatura/pix", headers=self.headers, follow_redirects=False,
                                     data={"price": tampered, "amount": 1})
            self.assertIn(response.status_code, {409, 503})
            send.assert_not_called()


class Quota(unittest.TestCase):
    """Contagem por servidor, sem corrida: BEGIN IMMEDIATE protege a reserva."""

    def test_concurrent_free_requests_never_exceed_the_limit(self):
        owner, _ = new_account("auditoria-cota")
        with commercial.transaction() as db:
            limit = commercial.rules(db).free_limit
        gate = Barrier(12)

        def attempt(_):
            gate.wait()
            try:
                with ai_meter.measure(owner, "identify"):
                    sleep(0.2)
                return "ok"
            except HTTPException as error:
                return error.status_code

        with ThreadPoolExecutor(12) as pool:
            results = list(pool.map(attempt, range(12)))
        self.assertEqual(results.count("ok"), limit, results)
        self.assertTrue(all(r in {"ok", 429} for r in results), results)

    def test_credits_are_not_spent_twice_under_concurrency(self):
        owner, _ = new_account("auditoria-credito")
        with commercial.transaction() as db:
            db.execute(text("""INSERT INTO subscriptions VALUES ('stripe',:id,:o,'plus_monthly','active',:end,0,'BRL',1990,'BR',:now)"""),
                       {"id": f"sub_audCr{owner}", "o": owner, "end": int(time()) + DAY, "now": time_ns()})
            commercial.add_credits(db, owner, 2)
            limit = commercial.rules(db).plus_limit
            # Plus window already consumed: only the 2 credits remain.
            db.execute(text("""INSERT INTO first_plus_allowances VALUES (:o,0)
                ON CONFLICT(account_id) DO UPDATE SET last_prior_usage_id=0"""), {"o": owner})
            now = int(time())
            for _ in range(limit):
                db.execute(text("""INSERT INTO ai_meter(account_id,feature,created_at,state)
                    VALUES (:o,'diagnosis',:now,'success')"""), {"o": owner, "now": now})
        gate = Barrier(8)

        def attempt(_):
            gate.wait()
            try:
                with ai_meter.measure(owner, "diagnosis"):
                    sleep(0.2)
                return "ok"
            except HTTPException as error:
                return error.status_code

        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(attempt, range(8)))
        self.assertLessEqual(results.count("ok"), 2, results)
        with commercial.transaction() as db:
            self.assertGreaterEqual(commercial.credit_balance(db, owner), 0)

    def test_client_cannot_influence_usage_counters(self):
        owner, headers = new_account("auditoria-contador")
        api = TestClient(fixture.app, base_url="https://testserver")
        before = api.get("/api/assinatura", headers=headers).json()["usage"]
        after = api.get("/api/assinatura?used=0&limit=99999&plan=monthly", headers=headers).json()["usage"]
        self.assertEqual((before["plan"], before["limit"]), (after["plan"], after["limit"]))
        self.assertEqual(after["plan"], "free")


class KnownGaps(Base):
    """Falhas reais da auditoria: esperam correção (expectedFailure)."""

    premium = "monthly"

    @unittest.expectedFailure
    def test_ACHADO_chargeback_deve_revogar_o_acesso(self):
        """Disputa de cartão registrada, mas acesso Premium/Plus continua ativo até o fim do período."""
        self.deliver(self.snapshot(), "evt_audDisp0")
        self.assertEqual(self.plan_now(), self.plan)
        responses = {
            "/disputes/dp_aud1": {"id": "dp_aud1", "livemode": False, "charge": "ch_aud1", "amount": 1990,
                                  "currency": "brl", "reason": "fraudulent", "status": "needs_response"},
            "/charges/ch_aud1": {"id": "ch_aud1", "livemode": False, "customer": self.customer,
                                 "payment_intent": "pi_aud1"},
        }
        with patch.object(stripe, "send", side_effect=lambda path, *a, **k: responses[path]):
            refunds.dispute_event({"id": "evt_audDisp1", "type": "charge.dispute.created",
                                   "data": {"object": {"id": "dp_aud1"}}})
        self.assertEqual(self.plan_now(), "free")

    @unittest.expectedFailure
    def test_ACHADO_reembolso_feito_fora_do_aplicativo_deve_revogar_cartao(self):
        """charge.refunded de cartão é ignorado (só Pix é tratado): assinatura segue ativa e renovando."""
        self.deliver(self.snapshot(), "evt_audRef0")
        event = {"id": "evt_audRef1", "type": "charge.refunded",
                 "data": {"object": {"id": "ch_audRef", "payment_intent": "pi_audRef", "customer": self.customer,
                                     "amount": 1990, "amount_refunded": 1990, "refunded": True}}}
        with patch.object(pix, "reconciliation_enabled", return_value=True), patch.object(stripe, "send"):
            pix.webhook(event)
            stripe.webhook(event)
        self.assertEqual(self.plan_now(), "free")

    @unittest.expectedFailure
    def test_ACHADO_oferta_de_lancamento_nao_deveria_repetir_para_a_mesma_conta(self):
        """Premium 3 primeiros ciclos a R$29,90: nada impede nova assinatura promocional após cancelar."""
        premium = provider_price("price_audIntro" + str(self.owner), 3990)
        coupon = {"id": "audIntro", "valid": True, "livemode": False, "amount_off": 1000, "currency": "brl",
                  "duration": "repeating", "duration_in_months": 3, "applies_to": {"products": [premium["product"]]}}
        with commercial.transaction() as db:
            commercial.put_price(db, self.owner, "BR", "monthly", "BRL", 3990, premium["id"])
            mapping = db.execute(text("SELECT id FROM commercial_prices WHERE stripe_price=:p"),
                                 {"p": premium["id"]}).scalar_one()
            # Cancelled earlier Premium (promotion already used by this account).
            db.execute(text("""INSERT INTO subscriptions VALUES ('stripe','sub_audOld',:o,'monthly','canceled',:end,0,
                'BRL',3990,'BR',:now)"""), {"o": self.owner, "end": int(time()) - 40 * DAY, "now": time_ns()})
        self.addCleanup(self.drop_premium, mapping)
        created = []

        def send(path, data=None, idempotency=None, **_):
            if path == "/prices/" + premium["id"]:
                return premium
            if path.startswith("/coupons/audIntro"):
                return coupon
            if path.startswith("/subscriptions?"):
                return {"data": [], "has_more": False}
            if path == "/checkout/sessions":
                created.append(data)
                return {"id": "cs_audIntro", "url": "https://checkout.stripe.com/c/pay/cs_audIntro"}
            raise AssertionError(path)

        with patch.dict(os.environ, {"PLANET_STRIPE_PREMIUM_INTRO_COUPON": "audIntro"}), \
                patch.object(stripe, "send", side_effect=send):
            self.api.post("/assinatura/checkout", headers=self.headers, follow_redirects=False,
                          data={"price": mapping, "accept_intro": "true"})
        self.assertFalse(any("discounts[0][coupon]" in sent for sent in created))

    def drop_premium(self, mapping):
        with commercial.transaction() as db:
            db.execute(text("DELETE FROM subscriptions WHERE external_id='sub_audOld'"))
            db.execute(text("DELETE FROM commercial_prices WHERE id=:id"), {"id": mapping})
            db.execute(text("""UPDATE commercial_prices SET enabled=1 WHERE market='BR' AND plan='monthly'
                AND stripe_price IS NULL"""))


if __name__ == "__main__":
    unittest.main()
