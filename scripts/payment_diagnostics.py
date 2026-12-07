"""Explain why card, Pix and verification email work or not, without printing any secret.

Run inside the deployed service (e.g. `railway ssh` then
`python -m scripts.payment_diagnostics [account_id]`). Reads only; it never
calls Stripe and never changes the database.
"""
import argparse
from email.utils import parseaddr
import json
import os
from time import time

from sqlalchemy import text

from plantia import commercial
from plantia.database import get_engine
from plantia.services import pix, stripe_billing as stripe


def email_report(db):
    """Settings by name, the sender's domain only and the verification queue."""
    from plantia import accounts

    sender = parseaddr(os.getenv("PLANET_RESEND_FROM", "").strip())[1]
    domain = sender.rpartition("@")[2].lower() if "@" in sender else None
    now = int(time())
    return {
        "verification_required": accounts.verification_required(),
        "configured": accounts.email_delivery_configured(),
        "missing": [name for name in ("PLANET_PUBLIC_ORIGIN", "PLANET_RESEND_API_KEY", "PLANET_RESEND_FROM")
                    if not os.getenv(name, "").strip()],
        "sender_domain": domain,
        # Resend's shared test sender only delivers to the Resend account owner's own address.
        "resend_test_sender": domain == "resend.dev",
        "queued": db.execute(text("SELECT count(*) FROM verification_outbox WHERE expires>:now"),
                             {"now": now}).scalar_one(),
    }


def report(account_id=None):
    with get_engine().connect() as db:
        data = {"stripe_ready": stripe.ready(), "stripe_test_clocks": stripe.test_clocks_enabled(), "pix": pix.diagnostics(db), "email": email_report(db)}
        if account_id is not None:
            from plantia.api.commercial import purchase_block

            sub = commercial.current_subscription(db, account_id)
            pending = pix.pending(db, account_id)
            data["account"] = {
                "id": account_id,
                "current": {key: sub[key] for key in ("provider", "plan", "status")} if sub else None,
                "entitled": commercial.entitled(sub),
                "purchase_block": purchase_block(db, account_id, sub),
                "pix_pending_plan": pending["plan"] if pending else None,
                "pix_renewal_plan": (pix.renewal_source(db, account_id) or {}).get("plan"),
                "future_pix_access": pix.has_future_access(db, account_id),
                "card_attempt": bool(stripe.card_attempt(db, account_id, int(time()))),
            }
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("account_id", type=int, nargs="?")
    args = parser.parse_args()
    print(json.dumps(report(args.account_id), indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
