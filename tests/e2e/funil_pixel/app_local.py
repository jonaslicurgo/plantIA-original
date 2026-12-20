"""Local app for the end-to-end funnel test: no real payment, email or ad platform is contacted."""
import json, os, sys, tempfile, time
data = tempfile.mkdtemp(prefix="planet-e2e-")
os.environ.update({
    "PLANET_DATA_DIR": data, "GEMINI_API_KEY": "", "PLANET_BOTANICAL_ENRICHMENT": "0",
    "PLANET_PUBLIC_ORIGIN": "http://app.meuqi.localhost:8000", "PLANET_ADMIN_ORIGIN": "http://admin.meuqi.localhost:8000",
    "PLANET_INSECURE_LOCAL_HTTP": "1", "PLANET_REQUIRE_VERIFIED_EMAIL": "0",
    "PLANET_STRIPE_KEY": "", "PLANET_STRIPE_WEBHOOK_SECRET": "", "PLANET_RESEND_API_KEY": "", "PLANET_RESEND_FROM": "",
    "PLANET_TIKTOK_PIXEL": "1", "PLANET_TIKTOK_EVENTS_TOKEN": "e2e-placeholder",
    "PLANET_META_PIXEL": "1", "PLANET_META_CAPI_TOKEN": "e2e-placeholder-meta", "PLANET_ADS_COOKIE_DOMAIN": "meuqi.localhost",
})
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../..")))
LOG = sys.argv[1]
from plantia import ads_pixel, accounts
from plantia.services import stripe_billing as stripe
from plantia.database import get_engine
from sqlalchemy import text

def fake_post(body):  # the Events API call, recorded instead of sent
    with open(LOG, "a") as f:
        f.write(json.dumps(body) + "\n")
ads_pixel._post = fake_post
ads_pixel._post_meta = fake_post  # the Conversions API call (the token is added only inside the real function)
accounts.send_verification = lambda *a, **k: None
accounts.send_email = lambda *a, **k: None
stripe.checkout = lambda owner, price, accept_intro=False: "http://app.meuqi.localhost:8000/assinatura?checkout=simulado"
stripe.mode = lambda: "test"
stripe.verify = lambda body, header: json.loads(body)
def fake_webhook(event):  # a paid card invoice, as the real handler records it
    obj = event["data"]["object"]
    with get_engine().begin() as db:
        db.execute(text("""INSERT OR IGNORE INTO card_invoices(invoice_id,account_id,subscription,event_id,amount,currency,paid_at)
            VALUES (:i,:o,'sub_e2e',:e,:a,'brl',:t)"""), {"i": obj["id"], "o": obj["account"], "e": event["id"], "a": obj["amount_paid"], "t": int(time.time())})
stripe.webhook = fake_webhook

import uvicorn
from main import app
uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
