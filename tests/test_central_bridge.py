"""Ponte com a Central de Vendas IA: desligada por padrão, fila persistente, HMAC, privacidade e resiliência.

Usa um servidor HTTP falso local; nenhuma chamada externa."""
import hashlib
import hmac
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from sqlalchemy import text

import test_regression as fixture  # noqa: F401 - prepara o banco isolado
from plantia import central_bridge as bridge
from plantia.database import get_engine

SECRET = "segredo-de-teste-ponte"
BUSINESS = "11111111-1111-1111-1111-111111111111"


class Fake(BaseHTTPRequestHandler):
    calls = []
    status = 200

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        Fake.calls.append({"path": self.path, "raw": raw, "headers": dict(self.headers)})
        self.send_response(Fake.status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def log_message(self, *args):
        pass


class Bridge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        Fake.calls, Fake.status = [], 200
        env = patch.dict(os.environ, {"PLANET_CENTRAL_URL": f"http://127.0.0.1:{self.server.server_port}",
                                      "PLANET_CENTRAL_SECRET": SECRET, "PLANET_CENTRAL_BUSINESS_ID": BUSINESS,
                                      "PLANET_CENTRAL_TOKEN": "tok-teste", "PLANET_CENTRAL_NO_THREAD": "1"})
        env.start()
        self.addCleanup(env.stop)
        bridge.init()
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM central_outbox"))

    def test_off_by_default_and_inert(self):
        with patch.dict(os.environ, {"PLANET_CENTRAL_URL": ""}):
            self.assertFalse(bridge.enabled())
            self.assertIsNone(bridge.on_signup(1, {"ref": "abc"}))
        self.assertEqual(bridge.stats(), {})

    def test_signup_is_signed_idempotent_and_has_no_personal_data(self):
        bridge.on_signup(42, {"ref": "parceiro1", "utm_source": "instagram", "utm_content": "reel1"})
        bridge.on_signup(42, {"ref": "parceiro1", "utm_source": "instagram", "utm_content": "reel1"})  # repetido
        self.assertEqual(bridge.drain(), 2)  # evento de afiliados + métrica (duplicata ignorada)
        paths = [c["path"] for c in Fake.calls]
        self.assertEqual(paths[0], f"/api/b/{BUSINESS}/affiliates/events")
        call = Fake.calls[0]
        stamp, signature = call["headers"]["X-Timestamp"], call["headers"]["X-Signature"]
        expected = hmac.new(SECRET.encode(), stamp.encode() + b"." + call["raw"], hashlib.sha256).hexdigest()
        self.assertEqual(signature, expected)
        body = json.loads(call["raw"])
        self.assertEqual(body["eventType"], "signup")
        self.assertEqual(body["attribution"], {"code": "parceiro1", "source": "link"})
        self.assertTrue(body["accountRef"].startswith("a_") and "42" not in body["accountRef"])
        self.assertNotIn("@", call["raw"].decode())
        self.assertEqual(paths[1], f"/api/b/{BUSINESS}/dashboard/events")
        self.assertIn("Bearer tok-teste", Fake.calls[1]["headers"]["Authorization"])
        self.assertEqual(json.loads(Fake.calls[1]["raw"])["conteudo"], "reel1")

    def test_referral_code_goes_to_referrals_with_pseudonymous_email(self):
        bridge.on_signup(7, {"ref": "u-abcd1234"})
        bridge.drain()
        paths = {c["path"].split(f"/api/b/{BUSINESS}/")[1] for c in Fake.calls}
        self.assertIn("referrals/register", paths)
        body = json.loads(next(c["raw"] for c in Fake.calls if c["path"].endswith("referrals/register")))
        self.assertTrue(body["refereeEmail"].endswith("@pseudonimo.invalid"))
        affiliate = json.loads(next(c["raw"] for c in Fake.calls if c["path"].endswith("affiliates/events")))
        self.assertNotIn("attribution", affiliate)

    def test_email_only_when_opted_in_for_self_referral_check(self):
        with get_engine().begin() as db:
            db.execute(text("INSERT OR IGNORE INTO accounts(id,email,password) VALUES (901,'optin@example.com','x')"))
        bridge.on_signup(901, {"ref": "parceiro1"})
        self.assertNotIn(b"optin@example.com", b"".join(c["raw"] for c in self.__class__.sent_after(self)))
        with patch.dict(os.environ, {"PLANET_CENTRAL_SEND_EMAIL": "1"}):
            bridge.on_signup(901, {"ref": "parceiro1"})
        # segundo envio é duplicata (mesmo id): o e-mail só aparece se o evento for novo
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM central_outbox"))
        with patch.dict(os.environ, {"PLANET_CENTRAL_SEND_EMAIL": "1"}):
            bridge.on_signup(901, {"ref": "parceiro1"})
        bridge.drain()
        self.assertTrue(any(b"optin@example.com" in c["raw"] for c in Fake.calls))

    @staticmethod
    def sent_after(test):
        bridge.drain()
        return Fake.calls

    def test_without_token_bearer_jobs_are_skipped(self):
        with patch.dict(os.environ, {"PLANET_CENTRAL_TOKEN": ""}):
            bridge.on_signup(9, {})
            bridge.drain()
        self.assertEqual([c["path"].rsplit("/", 2)[-2:] for c in Fake.calls], [["affiliates", "events"]])

    def test_central_down_never_raises_and_retries_then_delivers(self):
        Fake.status = 503
        bridge.on_signup(5, {})
        bridge.drain()
        self.assertEqual(bridge.stats().get("pending"), 2)
        with get_engine().begin() as db:
            db.execute(text("UPDATE central_outbox SET due=0"))
        Fake.status = 200
        bridge.drain()
        self.assertEqual(bridge.stats(), {"done": 2})

    def test_connection_failure_does_not_raise(self):
        with patch.dict(os.environ, {"PLANET_CENTRAL_URL": "http://127.0.0.1:9"}):
            bridge.on_signup(6, {})
            bridge.drain()
        self.assertEqual(bridge.stats().get("pending"), 2)

    def test_client_error_is_dead_not_retried(self):
        Fake.status = 400
        bridge.on_signup(8, {})
        bridge.drain()
        self.assertEqual(bridge.stats().get("dead"), 2)

    def test_order_per_account_is_preserved(self):
        bridge._enqueue("a", "g1", bridge._checkout_paid("x"))
        bridge._enqueue("b", "g1", bridge._checkout_paid("y"))
        first = bridge._claim()
        self.assertEqual(first["id"], "a")
        self.assertIsNone(bridge._claim())  # "b" espera "a" terminar

    def test_stripe_events_map_to_commission_flow(self):
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM card_invoices"))
            db.execute(text("DELETE FROM billing_customers WHERE account_id=900"))
            db.execute(text("INSERT OR IGNORE INTO accounts(id,email,password) VALUES (900,'ponte@example.com','x')"))
            db.execute(text("INSERT INTO billing_customers(account_id,provider,external_id) VALUES (900,'stripe','cus_ponte')"))
            db.execute(text("INSERT INTO card_invoices VALUES ('in_1',900,'sub_1','evt_a',2990,'BRL',1000)"))
        paid = {"id": "evt_a", "type": "invoice.paid", "created": 1000,
                "data": {"object": {"id": "in_1", "billing_reason": "subscription_create"}}}
        bridge.on_stripe_event(paid)
        bridge.on_stripe_event(paid)  # reentrega do processador: sem duplicar
        bridge.on_stripe_event({"id": "evt_r", "type": "charge.refunded", "created": 1100, "data": {"object": {
            "customer": "cus_ponte", "invoice": "in_1", "refunded": True, "amount_refunded": 2990, "currency": "brl"}}})
        bridge.on_stripe_event({"id": "evt_c", "type": "customer.subscription.deleted", "created": 1200,
                                "data": {"object": {"id": "sub_1", "customer": "cus_ponte"}}})
        bridge.drain()
        events = [json.loads(c["raw"]) for c in Fake.calls if c["path"].endswith("affiliates/events")]
        kinds = [e["eventType"] for e in events]
        self.assertEqual(kinds, ["subscription_started", "invoice_paid", "refund_issued", "subscription_canceled"])
        self.assertEqual(events[1]["externalEventId"], "inv:in_1")
        self.assertEqual(events[1]["amountMinor"], 2990)
        self.assertEqual(events[2]["refExternalEventId"], "inv:in_1")
        self.assertEqual(events[2]["currency"], "BRL")
        # indicação e recuperação de carrinho só com o token de operador
        self.assertTrue(any(c["path"].endswith("referrals/event") for c in Fake.calls))
        self.assertTrue(any(c["path"].endswith("comm/checkouts/paid") for c in Fake.calls))

    def test_revenue_card_and_pix_once_each_refund_and_other_currency_left_out(self):
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM card_invoices"))
            db.execute(text("DELETE FROM billing_customers WHERE account_id=900"))
            db.execute(text("INSERT OR IGNORE INTO accounts(id,email,password) VALUES (900,'ponte@example.com','x')"))
            db.execute(text("INSERT INTO billing_customers(account_id,provider,external_id) VALUES (900,'stripe','cus_ponte')"))
            db.execute(text("INSERT INTO card_invoices VALUES ('in_r1',900,'sub_9','evt_9',1990,'BRL',2000)"))
            db.execute(text("INSERT INTO card_invoices VALUES ('in_usd',900,'sub_9','evt_8',499,'USD',2100)"))
            have_pix = db.execute(text("SELECT 1 FROM sqlite_master WHERE name='pix_orders'")).scalar()
            if have_pix:
                db.execute(text("""INSERT INTO pix_orders(id,account_id,plan,amount,locale,created,state,next_check)
                    VALUES ('pix_r1',900,'premium',4990,'pt-BR',2200,'paid',0)"""))
        paid = {"id": "evt_9", "type": "invoice.paid", "created": 2000,
                "data": {"object": {"id": "in_r1", "billing_reason": "subscription_cycle"}}}
        bridge.on_stripe_event(paid)
        bridge.sweep_revenue()  # a varredura periódica não duplica
        bridge.on_stripe_event({"id": "evt_rr", "type": "charge.refunded", "created": 2300, "data": {"object": {
            "customer": "cus_ponte", "invoice": "in_r1", "refunded": True, "amount_refunded": 1990, "currency": "brl"}}})
        bridge.drain()
        metrics = [json.loads(c["raw"]) for c in Fake.calls if c["path"].endswith("dashboard/events")]
        money = sorted((m["tipo"], m["idExterno"], m["valor"]) for m in metrics if m["tipo"] in ("receita", "reembolso"))
        expected = [("receita", "receita:inv:in_r1", 19.9), ("reembolso", "reembolso:inv:in_r1", 19.9)]
        if have_pix:
            expected.insert(1, ("receita", "receita:pix:pix_r1", 49.9))
        self.assertEqual(money, sorted(expected))
        self.assertTrue(all(m["detalhe"]["moeda"] == "BRL" for m in metrics if m["tipo"] in ("receita", "reembolso")))
        self.assertNotIn("ponte@example.com", json.dumps(metrics))

    def test_partial_refund_does_not_touch_commission(self):
        with get_engine().begin() as db:  # sem pagamentos de outros testes (a varredura de receita os enviaria)
            db.execute(text("DELETE FROM card_invoices"))
            if db.execute(text("SELECT 1 FROM sqlite_master WHERE name='pix_orders'")).scalar():
                db.execute(text("DELETE FROM pix_orders"))
        bridge.on_stripe_event({"id": "evt_p", "type": "charge.refunded", "data": {"object": {
            "customer": "cus_ponte", "refunded": False, "amount_refunded": 100}}})
        self.assertEqual(bridge.stats(), {})


if __name__ == "__main__":
    unittest.main()
