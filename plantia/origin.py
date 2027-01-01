"""Internal campaign measurement (UTM) of visits, sign-ups and subscriptions.

Automatic and first-party, with no banner and no cookie: the campaign comes from the
link's own parameters (utm_*, ref), visits are aggregated counters per day and
campaign, and a new account keeps the campaign of the link it signed up from. Never
stores IP or user agent, never talks to a third party. Legal basis: legitimate
interest (LGPD art. 7, IX; GDPR art. 6(1)(f)), with an opt-out in the privacy
preferences (footer), which also deletes the campaign linked to the account.
Off only with PLANET_ORIGIN_TRACKING=0. See docs/RASTREAMENTO-ORIGEM.md.
"""

from datetime import datetime, timedelta, timezone
import hashlib
import os
import re
import time
from urllib.parse import parse_qsl, urlencode, urlsplit

from sqlalchemy import text

from plantia import evaluation, markets
from plantia.database import get_engine
from plantia.security import secure_cookie

CONSENT_COOKIE = "planet_origin_consent"   # opt-out record: "<1|0>.<version>.<YYYYMMDD>" (only written on request)
NOTICE_VERSION = "v2"
DATA_COOKIE = "planet_origin"              # no longer written: an old copy is deleted on the next visit
CONSENT_AGE = 180 * 86400
FIELDS = ("utm_source", "utm_medium", "utm_campaign", "utm_content", "ref")
MAX_LENGTH = 64
_VALUE = re.compile(r"[a-z0-9][a-z0-9._~-]{0,63}")
_DAY = re.compile(r"20[0-9]{2}-[01][0-9]-[0-3][0-9]")
_SEEN = re.compile(r"[0-9]{8}[0-9a-f]{8}")
TZ = timezone(timedelta(hours=-3))  # same day boundaries as the owner panel


def enabled():
    return os.getenv("PLANET_ORIGIN_TRACKING", "").strip().lower() not in {"0", "false", "no", "off"}


def clean(value):
    """Lower-cased value when it is short and made of safe characters, otherwise None."""
    value = (value or "").strip().lower()
    return value if _VALUE.fullmatch(value) else None


def parse(pairs):
    """Valid origin fields from (name, value) pairs; invalid or unknown ones are dropped."""
    found = {}
    for name, value in pairs:
        if name in FIELDS and name not in found and (cleaned := clean(value)):
            found[name] = cleaned
    return found


def from_request(request):
    return parse(request.query_params.multi_items())


def consent(request):
    """False when the visitor turned the measurement off; True otherwise (on by default)."""
    value = request.cookies.get(CONSENT_COOKIE) or ""
    return value.split(".", 1)[0] != "0"


def active(request):
    return enabled() and consent(request) and not getattr(request.state, "admin_site", False)


def today():
    return datetime.now(TZ).date().isoformat()


def forget(response):
    response.delete_cookie(DATA_COOKIE, secure=secure_cookie(), httponly=True, samesite="lax")


def decide(response, request, on):
    """Turn the measurement on or off for this device; off also unlinks the signed-in account."""
    stamp = datetime.now(TZ).strftime("%Y%m%d")
    if on:
        response.delete_cookie(CONSENT_COOKIE, secure=secure_cookie(), httponly=True, samesite="lax")
    else:
        response.set_cookie(CONSENT_COOKIE, f"0.{NOTICE_VERSION}.{stamp}", max_age=CONSENT_AGE, httponly=True,
                            secure=secure_cookie(), samesite="lax")
    forget(response)
    owner = getattr(request.state, "account_id", None)
    if not on and owner:
        withdraw(owner)


def init():
    """Additive migration. Reverse: DROP TABLE account_origin; DROP TABLE origin_visits_daily."""
    with get_engine().begin() as db:
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS origin_visits_daily (
            day TEXT NOT NULL, source TEXT NOT NULL DEFAULT '', medium TEXT NOT NULL DEFAULT '',
            campaign TEXT NOT NULL DEFAULT '', content TEXT NOT NULL DEFAULT '', ref TEXT NOT NULL DEFAULT '',
            visits INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(day,source,medium,campaign,content,ref))""")
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS account_origin (
            account_id INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
            source TEXT NOT NULL DEFAULT '', medium TEXT NOT NULL DEFAULT '', campaign TEXT NOT NULL DEFAULT '',
            content TEXT NOT NULL DEFAULT '', ref TEXT NOT NULL DEFAULT '',
            first_visit TEXT NOT NULL, signed_up_at INTEGER NOT NULL)""")
        db.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_account_origin_signup ON account_origin(signed_up_at)")
        # Same aggregated counters, split by commercial market (funnel report).
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS origin_visits_market (
            day TEXT NOT NULL, source TEXT NOT NULL DEFAULT '', campaign TEXT NOT NULL DEFAULT '',
            content TEXT NOT NULL DEFAULT '', market TEXT NOT NULL,
            visits INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(day,source,campaign,content,market))""")
        # Campaign of a "Continue with Google" in progress: server side, a few minutes, no cookie.
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS origin_login_flows (
            state_digest TEXT PRIMARY KEY, params TEXT NOT NULL, expires INTEGER NOT NULL)""")


def columns(found):
    return {"source": found.get("utm_source", ""), "medium": found.get("utm_medium", ""),
            "campaign": found.get("utm_campaign", ""), "content": found.get("utm_content", ""),
            "ref": found.get("ref", "")}


def count_visit(day, found, market=None):
    """Aggregate counter by day and campaign: no personal identifier is stored."""
    values = {**columns(found), "day": day}
    with get_engine().begin() as db:
        db.execute(text("""INSERT INTO origin_visits_daily(day,source,medium,campaign,content,ref,visits)
            VALUES (:day,:source,:medium,:campaign,:content,:ref,1)
            ON CONFLICT(day,source,medium,campaign,content,ref) DO UPDATE SET visits=visits+1"""), values)
        if market:
            db.execute(text("""INSERT INTO origin_visits_market(day,source,campaign,content,market,visits)
                VALUES (:day,:source,:campaign,:content,:market,1)
                ON CONFLICT(day,source,campaign,content,market) DO UPDATE SET visits=visits+1"""),
                       {**values, "market": market})


def _digest(state):
    return hashlib.sha256(state.encode()).hexdigest()


def keep_for_login(request, state):
    """Before leaving for an external sign-in: remember the campaign of the link for the way back."""
    try:
        found = from_request(request) if active(request) else {}
        if not found:
            return
        now = int(time.time())
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM origin_login_flows WHERE expires<=:now"), {"now": now})
            db.execute(text("INSERT OR REPLACE INTO origin_login_flows VALUES (:s,:p,:e)"),
                       {"s": _digest(state), "p": urlencode(found), "e": now + 600})
    except Exception:  # noqa: BLE001 - signing in must never depend on this
        pass


def kept_for_login(state):
    try:
        with get_engine().begin() as db:
            value = db.execute(text("""DELETE FROM origin_login_flows WHERE state_digest=:s AND expires>:now
                RETURNING params"""), {"s": _digest(state), "now": int(time.time())}).scalar()
        return parse(parse_qsl(value or ""))
    except Exception:  # noqa: BLE001
        return {}


def record_signup(request, account_id, found=None):
    """Link the campaign of the sign-up link (carried in the form address) to the new account.

    Never raises: a sign-up must not depend on this."""
    try:
        if not active(request):
            return False
        found = found or from_request(request)
        if not found:
            return False
        with get_engine().begin() as db:
            db.execute(text("""INSERT OR IGNORE INTO account_origin
                (account_id,source,medium,campaign,content,ref,first_visit,signed_up_at)
                VALUES (:id,:source,:medium,:campaign,:content,:ref,:first,:now)"""),
                       {"id": account_id, **columns(found), "first": today(), "now": int(time.time())})
        return True
    except Exception:  # noqa: BLE001 - measurement is optional
        return False


def withdraw(account_id):
    """Consent revoked while signed in: delete the origin linked to the account."""
    with get_engine().begin() as db:
        db.execute(text("DELETE FROM account_origin WHERE account_id=:id"), {"id": account_id})
        db.execute(text("""UPDATE trials SET source='', medium='', campaign='', content='', ref=''
            WHERE account_id=:id"""), {"id": account_id})


def safe_next(value):
    """Local path only; anything else goes home."""
    value = (value or "")[:512]
    if value.startswith("/") and not value.startswith(("//", "/\\")) and "\\" not in value and not urlsplit(value).netloc:
        return value
    return "/"


def with_params(location, found):
    """Carry the origin through a local redirect (in the URL only, nothing stored)."""
    if not found or not location.startswith("/") or location.startswith("//"):
        return location
    parts = urlsplit(location)
    present = {k for k, _ in parse_qsl(parts.query)}
    extra = urlencode([(f, found[f]) for f in FIELDS if f in found and f not in present])
    if not extra:
        return location
    query = f"{parts.query}&{extra}" if parts.query else extra
    return parts._replace(query=query).geturl()


def report(db, start, end, paying):
    """Visits, sign-ups and active subscriptions per campaign/content.

    start/end are epoch seconds (end exclusive); paying is the set of account ids with active paid access.
    Subscriptions are those of the accounts that signed up in the period.
    """
    first_day = datetime.fromtimestamp(start, TZ).date().isoformat()
    last_day = datetime.fromtimestamp(end - 1, TZ).date().isoformat()
    rows = {}

    def line(source, campaign, content):
        return rows.setdefault((campaign or "(sem campanha)", content or "—", source or "—"),
                               {"visits": 0, "signups": 0, "subscribers": 0})

    for r in db.execute(text("""SELECT source,campaign,content,SUM(visits) n FROM origin_visits_daily
            WHERE day BETWEEN :a AND :b GROUP BY source,campaign,content"""), {"a": first_day, "b": last_day}).mappings():
        line(r["source"], r["campaign"], r["content"])["visits"] += r["n"]
    for r in db.execute(text("""SELECT account_id,source,campaign,content FROM account_origin
            WHERE signed_up_at>=:a AND signed_up_at<:b AND """ + evaluation.excluding(db, "account_id")),
                        {"a": start, "b": end}).mappings():
        item = line(r["source"], r["campaign"], r["content"])
        item["signups"] += 1
        item["subscribers"] += r["account_id"] in paying
    table = [{"campaign": k[0], "content": k[1], "source": k[2], **v} for k, v in rows.items()]
    table.sort(key=lambda r: (-r["signups"], -r["visits"], r["campaign"]))
    totals = {key: sum(r[key] for r in table) for key in ("visits", "signups", "subscribers")}
    return {"rows": table, "totals": totals}


async def middleware(request, call_next):
    """Counts visits that arrive from a campaign link; carries the campaign through local redirects."""
    response = await call_next(request)
    if request.cookies.get(DATA_COOKIE):
        forget(response)  # cookie of the earlier, consent-based version: no longer used
    if not enabled() or request.method != "GET" or response.status_code >= 400:
        return response
    path = request.url.path
    if (path.startswith(("/static/", "/api/", "/uploads/", "/admin")) or path in {"/health", "/sw.js"}
            or getattr(request.state, "admin_site", False) or not consent(request)):
        return response
    found = from_request(request)
    if not found:
        return response
    internal = urlsplit(request.headers.get("referer", "")).netloc == request.url.netloc
    if 300 <= response.status_code < 400 and "location" in response.headers:
        # Counted once, on the page the redirect leads to.
        response.headers["location"] = with_params(response.headers["location"], found)
    elif not internal and response.status_code == 200 and response.headers.get("content-type", "").startswith("text/html"):
        from starlette.concurrency import run_in_threadpool
        try:
            await run_in_threadpool(count_visit, today(), found, markets.for_request(request))
        except Exception:  # noqa: BLE001 - measurement must never break a page
            pass
    return response
