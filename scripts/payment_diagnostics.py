"""Explain why card and Pix are or are not offered, without printing any secret.

Run inside the deployed service (e.g. `railway ssh` then
`python -m scripts.payment_diagnostics [account_id]`). Reads only; it never
calls Stripe and never changes the database.
"""
import argparse
import json
from time import time

from plantia import commercial
from plantia.database import get_engine
from plantia.services import pix, stripe_billing as stripe


def report(account_id=None):
    with get_engine().connect() as db:
        data = {"stripe_ready": stripe.ready(), "pix": pix.diagnostics(db)}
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
