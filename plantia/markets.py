"""Commercial markets: Brazil pays in BRL (card or Pix); every other country in USD by card.

The market is chosen per visitor from, in order: a paid plan in force (its market
never changes mid-subscription), an explicit choice the customer made, the
browser's time zone, and only then the browser's language region. The customer
can always correct it on the plans page.
"""

import re

from sqlalchemy import text

MARKETS = {"BR": "BRL", "INTL": "USD"}
DEFAULT = "BR"
COOKIE = "planet_market"
ZONE_COOKIE = "planet_tz"
PATTERN = r"^(?:[A-Z]{2}|INTL)$"  # BR and INTL are detected; others only by explicit choice
# IANA zones used in Brazil (tz database "BR" entries).
BRAZIL_ZONES = frozenset({
    "America/Araguaina", "America/Bahia", "America/Belem", "America/Boa_Vista", "America/Campo_Grande",
    "America/Cuiaba", "America/Eirunepe", "America/Fortaleza", "America/Maceio", "America/Manaus",
    "America/Noronha", "America/Porto_Velho", "America/Recife", "America/Rio_Branco", "America/Santarem",
    "America/Sao_Paulo", "Brazil/Acre", "Brazil/DeNoronha", "Brazil/East", "Brazil/West",
})


def valid(market):
    return market in MARKETS


def from_zone(zone):
    if not isinstance(zone, str) or not re.fullmatch(r"[A-Za-z_]+(?:/[A-Za-z_+-]+){0,2}", zone):
        return None
    return "BR" if zone in BRAZIL_ZONES else "INTL"


def from_language(header):
    """Region of the preferred language; a bare "pt" counts as Brazil, the largest audience."""
    first = (header or "").split(",")[0].split(";")[0].strip().lower()
    if not first:
        return None
    if first in {"pt", "pt-br"}:
        return "BR"
    return "INTL"


def _subscription_market(db, owner, *, entitled_only):
    from plantia.commercial import current_subscription, entitled
    sub = current_subscription(db, owner)
    if sub and valid(sub["market"]) and (entitled(sub) or not entitled_only):
        return sub["market"]
    return None


def for_request(request, db=None, owner=None):
    if db is not None and owner:
        current = _subscription_market(db, owner, entitled_only=True)
        if current:
            return current
    chosen = request.cookies.get(COOKIE)
    if valid(chosen):
        return chosen
    if db is not None and owner:
        previous = _subscription_market(db, owner, entitled_only=False)
        if previous:
            return previous
    return (from_zone(request.cookies.get(ZONE_COOKIE))
            or from_language(request.headers.get("accept-language"))
            or DEFAULT)


def remember(response, market):
    from plantia.security import secure_cookie
    response.set_cookie(COOKIE, market, max_age=365 * 86400, httponly=True, secure=secure_cookie(), samesite="lax")


def prices(db, market):
    return db.execute(text("""SELECT * FROM commercial_prices
        WHERE market=:market AND enabled=1 ORDER BY amount"""), {"market": market}).mappings().all()
