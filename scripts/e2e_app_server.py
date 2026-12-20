"""Aplicativo PLANET-IA LOCAL para o teste integrado: banco temporário, sem serviços externos.

O processador de pagamentos é SUBSTITUÍDO por um falso (stripe_billing.send): nenhuma chamada à API real.
Uso interno de scripts/e2e_central_local.py (porta e variáveis PLANET_CENTRAL_* vêm do ambiente)."""
import os
import sys
from pathlib import Path

PORT = int(os.environ["E2E_APP_PORT"])
data = os.environ["E2E_DATA_DIR"]
os.environ.update({
    "PLANET_DATA_DIR": data, "GEMINI_API_KEY": "", "PLANET_BOTANICAL_ENRICHMENT": "0",
    "PLANET_PUBLIC_ORIGIN": f"http://127.0.0.1:{PORT}", "PLANET_ADMIN_ORIGIN": f"http://admin.localhost:{PORT}",
    "PLANET_INSECURE_LOCAL_HTTP": "1", "PLANET_REQUIRE_VERIFIED_EMAIL": "0", "PLANET_RESEND_API_KEY": "",
    "PLANET_RESEND_FROM": "", "PLANET_TIKTOK_PIXEL": "0", "PLANET_STRIPE_MODE": "test",
    "PLANET_STRIPE_TEST_KEY": "sk_test_e2elocal", "PLANET_STRIPE_TEST_WEBHOOK_SECRET": os.environ["E2E_WEBHOOK_SECRET"],
})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plantia import accounts, commercial  # noqa: E402
from plantia.services import stripe_billing  # noqa: E402

accounts.send_verification = lambda *a, **k: None
accounts.send_email = lambda *a, **k: None
STATE = {"customers": 0}
PRICE = {"id": "price_e2e", "active": True, "unit_amount": 1990, "currency": "brl", "livemode": False,
         "recurring": {"interval": "month", "interval_count": 1}}


def fake_send(path, data=None, idempotency=None, *, method=None, api_version=None):
    """Processador de pagamentos FALSO: só o necessário para o checkout e os webhooks do teste."""
    if path == "/customers":
        STATE["customers"] += 1
        return {"id": f"cus_e2e{STATE['customers']}", "livemode": False}
    if path.startswith("/prices/"):
        return PRICE
    if path == "/checkout/sessions":
        return {"id": "cs_test_e2e1", "url": "https://checkout.stripe.com/c/pay/cs_test_e2e1", "livemode": False}
    if path.startswith("/subscriptions/"):
        # O teste grava em E2E_SUB_FILE o estado atual: "customer,status,cancel_at_period_end"
        customer, status, cancel = Path(os.environ["E2E_SUB_FILE"]).read_text().split(",")
        return {"id": path.rsplit("/", 1)[1], "customer": customer, "status": status, "livemode": False,
                "cancel_at_period_end": cancel == "1",
                "items": {"data": [{"quantity": 1, "price": PRICE, "current_period_end": 4102444800}]}}
    if path.startswith("/disputes/"):
        return {"id": path.rsplit("/", 1)[1], "charge": "ch_e2e1", "amount": 1990, "currency": "brl",
                "status": (Path(os.environ["E2E_SUB_FILE"]).with_name("dispute.txt").read_text().strip()
                                       if Path(os.environ["E2E_SUB_FILE"]).with_name("dispute.txt").exists() else "needs_response"), "reason": "fraudulent", "livemode": False}
    if path.startswith("/charges/"):
        return {"id": path.rsplit("/", 1)[1], "customer": Path(os.environ["E2E_SUB_FILE"]).read_text().split(",")[0],
                "payment_intent": "pi_e2e1", "livemode": False}
    raise stripe_billing.BillingError


stripe_billing.send = fake_send
from main import app  # noqa: E402
from plantia.database import get_engine  # noqa: E402
from sqlalchemy import text  # noqa: E402

import threading  # noqa: E402
import time  # noqa: E402
import uvicorn  # noqa: E402

server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning"))
threading.Thread(target=server.run, daemon=True).start()
while not server.started:
    time.sleep(0.1)
with get_engine().begin() as db:  # depois da migração de partida: mapeia o plano de teste ao preço falso
    db.execute(text("UPDATE commercial_prices SET stripe_price='price_e2e' WHERE market='BR' AND plan='plus_monthly'"))
Path(os.environ["E2E_READY_FILE"]).write_text("ready")
while True:
    time.sleep(1)
