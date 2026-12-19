"""Advertising measurement: the official TikTok pixel and its Events API (server side).

Off by default (PLANET_TIKTOK_PIXEL=1) and consent-based: the pixel script is only
written into the page, and server events are only sent, after the visitor accepts
"publicidade" (a choice separate from the first-party origin measurement). There is no
banner: the choice is an optional box, unchecked by default, in the sign-up form, and
the preferences page linked in the footer (/publicidade). Neither sign-up nor install
depends on it.

Events and deduplication
- Visit: ``ttq.page()`` in the browser (browser only).
- Sign-up: CompleteRegistration, browser + server with the same event_id
  ``reg-<account id>``.
- Checkout start: InitiateCheckout, browser + server with the same random event_id
  that the page puts in a short-lived cookie before submitting the form.
- Confirmed purchase: CompletePayment, server only, after the payment provider
  confirmed it (card invoice paid or Pix order paid); event_id ``pay-<invoice>`` /
  ``pix-<order>``.
Every server event is written once to ``ads_events_sent`` (primary key event_id), so
webhook retries or repeated sweeps never send it twice; the platform also merges a
browser and a server event that share pixel, name and event_id.

Never raises into a request or a payment: measurement is optional.
Internal document: docs/PIXEL-TIKTOK.md.
"""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
import urllib.request
from urllib.parse import urlsplit

from sqlalchemy import text

from plantia.database import get_engine
from plantia.security import secure_cookie

PIXEL_ID = "DCJ72KBC77U59480G8R0"   # the only official pixel: never replace it with another one
ENDPOINT = "https://business-api.tiktok.com/open_api/v1.3/event/track/"
CONSENT_COOKIE = "planet_ads_consent"    # "<1|0>.<notice version>.<YYYYMMDD>"
NOTICE_VERSION = "v1"
CONSENT_AGE = 180 * 86400
PENDING_COOKIE = "planet_ads_event"      # one-shot sign-up event for the next page (event_id only)
CHECKOUT_COOKIE = "planet_ads_checkout"  # event_id the page generated for InitiateCheckout
CLICK_COOKIE = "planet_ttclid"           # ad click id, kept only with consent
TTP_COOKIE = "planet_ttp"                # platform browser id carried from the sales page (fallback for _ttp)
CLICK_AGE = 30 * 86400
INTENT_COOKIE = "planet_ads_google"      # box ticked before a Google sign-up: "1~<ttclid>~<ttp>", 10 minutes
CARRY_FROM = {"/assinatura/escolher", "/conta/entrar", "/conta/cadastro"}
CHECKOUT_PATHS = {"/assinatura/checkout", "/assinatura/pix"}
WEBHOOK_PATHS = {"/api/stripe/webhook", "/api/stripe/webhook/live"}
SWEEP_WINDOW = 7 * 86400
ZERO_DECIMAL = {"JPY", "KRW", "VND", "CLP", "PYG", "UGX", "XAF", "XOF", "ISK", "HUF", "TWD"}
_EVENT_ID = re.compile(r"[A-Za-z0-9-]{5,64}")
_CLICK = re.compile(r"[A-Za-z0-9._-]{8,512}")
_TTP = re.compile(r"[A-Za-z0-9._-]{8,128}")
TZ = timezone(timedelta(hours=-3))
log = logging.getLogger(__name__)
_sweeping = threading.Lock()


def enabled():
    return os.getenv("PLANET_TIKTOK_PIXEL", "").strip().lower() in {"1", "true", "yes", "on"}


def server_enabled():
    """Events API needs the access token, kept only in the environment (never in code or logs)."""
    return enabled() and bool(os.getenv("PLANET_TIKTOK_EVENTS_TOKEN", "").strip())


def consent(request):
    """True accepted, False refused, None undecided."""
    value = request.cookies.get(CONSENT_COOKIE) or ""
    return {"1": True, "0": False}.get(value.split(".", 1)[0])


def _cookie(response, name, value, age, httponly=True):
    response.set_cookie(name, value, max_age=age, httponly=httponly, secure=secure_cookie(), samesite="lax")


def cookie_domain(request):
    """Parent domain shared by the sales page and the app (PLANET_ADS_COOKIE_DOMAIN, e.g. "meuqi.ia.br").

    Only used when the current host is that domain or one of its subdomains; otherwise None (host-only)."""
    domain = os.getenv("PLANET_ADS_COOKIE_DOMAIN", "").strip().lower().lstrip(".")
    host = (request.url.hostname or "").lower()
    if domain and re.fullmatch(r"[a-z0-9.-]{3,253}", domain) and (host == domain or host.endswith("." + domain)):
        return domain
    return None


def _drop(response, name, httponly=True):
    response.delete_cookie(name, secure=secure_cookie(), httponly=httponly, samesite="lax")


def init():
    """Additive migration. Reverse: DROP TABLE ads_consent; DROP TABLE ads_events_sent."""
    with get_engine().begin() as db:
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS ads_consent (
            account_id INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
            accepted_at INTEGER NOT NULL, ttp TEXT NOT NULL DEFAULT '', ttclid TEXT NOT NULL DEFAULT '')""")
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS ads_events_sent (
            event_id TEXT PRIMARY KEY, event TEXT NOT NULL,
            account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL, sent_at INTEGER NOT NULL)""")


def safe_next(value):
    """Local path only; anything else goes home."""
    value = (value or "")[:512]
    if value.startswith("/") and not value.startswith(("//", "/\\")) and "\\" not in value and not urlsplit(value).netloc:
        return value
    return "/"


# ---- consent -----------------------------------------------------------------------------------

def decide(response, request, accepted, click="", ttp="", owner=None):
    """Register the choice. Refusing erases the click id, the platform cookie and the account link."""
    stamp = datetime.now(TZ).strftime("%Y%m%d")
    value = f"{'1' if accepted else '0'}.{NOTICE_VERSION}.{stamp}"
    domain = cookie_domain(request)
    # Not HttpOnly: the sales page reads the same choice, so the visitor is asked only once.
    response.set_cookie(CONSENT_COOKIE, value, max_age=CONSENT_AGE, httponly=False, secure=secure_cookie(),
                        samesite="lax", domain=domain)
    if domain:  # an older host-only copy must not shadow the shared one
        response.delete_cookie(CONSENT_COOKIE, secure=secure_cookie(), samesite="lax")
    owner = owner or getattr(request.state, "account_id", None)
    if accepted:
        if _CLICK.fullmatch(click or ""):
            _cookie(response, CLICK_COOKIE, click, CLICK_AGE)
        if _TTP.fullmatch(ttp or "") and not request.cookies.get("_ttp"):
            _cookie(response, TTP_COOKIE, ttp, CLICK_AGE)
        if owner:
            link_account(request, owner, click, ttp)
    else:
        _drop(response, CLICK_COOKIE)
        _drop(response, TTP_COOKIE)
        _drop(response, PENDING_COOKIE)
        # The platform's own browser id (set by the pixel on this host or the shared domain).
        response.delete_cookie("_ttp", secure=secure_cookie(), samesite="lax")
        if domain:
            response.delete_cookie("_ttp", secure=secure_cookie(), samesite="lax", domain=domain)
        if owner:
            withdraw(owner)


def signup_choice(response, request, owner, ticked, shown, click="", ttp=""):
    """The optional box of the sign-up form. Unticked never counts as consent.

    ticked: accept (and count the sign-up). Unticked with the box shown: a visitor who had
    accepted before and now unticked it withdraws; an undecided one stays undecided.
    Without the box (API clients): the earlier choice, if any, applies."""
    if not enabled() or not owner:
        return
    try:
        if ticked:
            decide(response, request, True, click, ttp, owner=owner)
            registered(response, request, owner, accepted=True, click=click, ttp=ttp)
        elif shown and consent(request) is True:
            decide(response, request, False, owner=owner)
        elif not shown:
            registered(response, request, owner)
    except Exception:  # noqa: BLE001 - a sign-up must never depend on this
        log.warning("PLANET-IA ads sign-up choice failed")


def _identifiers(request, click="", ttp=""):
    """Ids from the cookies, or the ones just carried by the form when the cookies are not there yet."""
    ttp = (request.cookies.get("_ttp") or request.cookies.get(TTP_COOKIE) or ttp or "")[:128]
    click = (request.cookies.get(CLICK_COOKIE) or click or "")[:512]
    return (ttp if _TTP.fullmatch(ttp) else ""), (click if _CLICK.fullmatch(click) else "")


def carried(request):
    """Ad ids in the address (from the sales page or the ad), before any choice. Never stored."""
    return {name: value for name, pattern in (("ttclid", _CLICK), ("ttp", _TTP))
            if pattern.fullmatch(value := request.query_params.get(name, ""))}


def link_account(request, owner, click="", ttp=""):
    """Remember, for the account, that it accepted (needed by server-only purchase events)."""
    try:
        ttp, click = _identifiers(request, click, ttp)
        with get_engine().begin() as db:
            db.execute(text("""INSERT INTO ads_consent(account_id,accepted_at,ttp,ttclid) VALUES (:id,:now,:ttp,:click)
                ON CONFLICT(account_id) DO UPDATE SET ttp=CASE WHEN :ttp<>'' THEN :ttp ELSE ttp END,
                ttclid=CASE WHEN :click<>'' THEN :click ELSE ttclid END"""),
                       {"id": owner, "now": int(time.time()), "ttp": ttp, "click": click})
    except Exception:  # noqa: BLE001 - measurement is optional
        log.warning("PLANET-IA ads consent link failed")


def withdraw(owner):
    with get_engine().begin() as db:
        db.execute(text("DELETE FROM ads_consent WHERE account_id=:id"), {"id": owner})
        db.execute(text("UPDATE ads_events_sent SET account_id=NULL WHERE account_id=:id"), {"id": owner})


def account_consented(db, owner):
    return db.execute(text("SELECT 1 FROM ads_consent WHERE account_id=:id"), {"id": owner}).scalar() is not None


# ---- page context ------------------------------------------------------------------------------

def context(request):
    """Template values; empty (page unchanged) while the feature is off."""
    if not enabled() or getattr(request.state, "admin_site", False):
        return {}
    choice = consent(request)
    # No banner. The sign-up form shows the optional box (ticked only if already accepted);
    # ad ids that arrived before the choice travel with the form, so ticking keeps the attribution.
    data = {"ads_enabled": True, "ads_signup": {"checked": choice is True, "carried": carried(request)}}
    if choice is True:
        pending = request.cookies.get(PENDING_COOKIE, "")
        data["ads_pixel"] = {"id": PIXEL_ID,
                             "events": [{"name": "CompleteRegistration", "event_id": pending}]
                             if _EVENT_ID.fullmatch(pending) and pending.startswith("reg-") else []}
    return data


# ---- server events -----------------------------------------------------------------------------

def _sha(value):
    return hashlib.sha256(value.strip().lower().encode()).hexdigest()


def _claim(event_id, event, owner):
    """True only the first time an event_id is seen: the guard against duplicates."""
    with get_engine().begin() as db:
        return db.execute(text("""INSERT OR IGNORE INTO ads_events_sent(event_id,event,account_id,sent_at)
            VALUES (:e,:n,:o,:t)"""), {"e": event_id, "n": event, "o": owner, "t": int(time.time())}).rowcount == 1


def _release(event_id):
    with get_engine().begin() as db:
        db.execute(text("DELETE FROM ads_events_sent WHERE event_id=:e"), {"e": event_id})


def _post(body):
    request = urllib.request.Request(ENDPOINT, data=json.dumps(body).encode(), method="POST", headers={
        "Content-Type": "application/json", "Access-Token": os.getenv("PLANET_TIKTOK_EVENTS_TOKEN", "").strip()})
    with urllib.request.urlopen(request, timeout=8) as reply:  # noqa: S310 - fixed https endpoint
        answer = json.loads(reply.read(65536) or b"{}")
    if answer.get("code") not in (0, None):
        raise RuntimeError(f"code {answer.get('code')}")


def build(event, event_id, owner, *, email="", ttp="", click="", ip="", agent="", url="", properties=None, at=None):
    user = {"external_id": _sha(str(owner))} if owner else {}
    if email:
        user["email"] = _sha(email)
    if ttp:
        user["ttp"] = ttp
    if click:
        user["ttclid"] = click
    if ip:
        user["ip"] = ip
    if agent:
        user["user_agent"] = agent[:512]
    item = {"event": event, "event_time": int(at or time.time()), "event_id": event_id, "user": user}
    if url:
        item["page"] = {"url": url[:1024]}
    if properties:
        item["properties"] = properties
    body = {"event_source": "web", "event_source_id": PIXEL_ID, "data": [item]}
    test_code = os.getenv("PLANET_TIKTOK_TEST_EVENT_CODE", "").strip()
    if test_code:
        body["test_event_code"] = test_code
    return body


def send(event, event_id, owner, *, release_on_failure=False, **fields):
    """Send one server event once. Returns True when it was sent now."""
    if not server_enabled() or not _EVENT_ID.fullmatch(event_id or ""):
        return False
    try:
        if not _claim(event_id, event, owner):
            return False
        if owner and not fields.get("email"):
            with get_engine().connect() as db:
                fields["email"] = db.execute(text("SELECT email FROM accounts WHERE id=:id"), {"id": owner}).scalar() or ""
        _post(build(event, event_id, owner, **fields))
        return True
    except Exception as error:  # noqa: BLE001 - measurement is optional
        log.warning("PLANET-IA ads event not sent event=%s reason=%s", event, type(error).__name__)
        if release_on_failure:
            try:
                _release(event_id)
            except Exception:  # noqa: BLE001
                pass
        return False


def _from_request(request, click="", ttp=""):
    from plantia import accounts
    ttp, click = _identifiers(request, click, ttp)
    return {"ttp": ttp, "click": click, "ip": accounts.CLIENT_IP.get() or "",
            "agent": request.headers.get("user-agent", ""), "url": str(request.url).split("?", 1)[0]}


def _background(function, *args, **kwargs):
    threading.Thread(target=function, args=args, kwargs=kwargs, daemon=True).start()


def _amount(value, currency):
    return value if currency.upper() in ZERO_DECIMAL else round(value / 100, 2)


def sweep_payments(now=None):
    """CompletePayment for confirmed payments of consenting accounts, once each."""
    if not server_enabled() or not _sweeping.acquire(blocking=False):
        return 0
    try:
        since = int(now or time.time()) - SWEEP_WINDOW
        with get_engine().connect() as db:
            rows = db.execute(text("""
                SELECT 'pay-' || i.invoice_id AS event_id, i.account_id, i.amount, i.currency, i.paid_at AS at,
                       c.ttp, c.ttclid FROM card_invoices i JOIN ads_consent c ON c.account_id=i.account_id
                WHERE i.amount>0 AND i.paid_at>=:since
                  AND NOT EXISTS (SELECT 1 FROM ads_events_sent s WHERE s.event_id='pay-' || i.invoice_id)
                UNION ALL
                SELECT 'pix-' || o.id, o.account_id, o.amount, 'BRL', o.created, c.ttp, c.ttclid
                FROM pix_orders o JOIN ads_consent c ON c.account_id=o.account_id
                WHERE o.state='paid' AND o.amount>0 AND o.created>=:since
                  AND NOT EXISTS (SELECT 1 FROM ads_events_sent s WHERE s.event_id='pix-' || o.id)"""),
                {"since": since}).mappings().all()
        sent = 0
        for r in rows:
            event_id = re.sub(r"[^A-Za-z0-9-]", "-", r["event_id"])[:64]
            sent += send("CompletePayment", event_id, r["account_id"], release_on_failure=True,
                         ttp=r["ttp"], click=r["ttclid"], at=r["at"],
                         properties={"currency": r["currency"].upper(), "value": _amount(r["amount"], r["currency"]),
                                     "content_type": "product"})
        return sent
    except Exception as error:  # noqa: BLE001 - measurement is optional
        log.warning("PLANET-IA ads payment sweep failed reason=%s", type(error).__name__)
        return 0
    finally:
        _sweeping.release()


def google_intent(response, request):
    """Before a Google sign-up: remember for the callback that the box was ticked (and the ad ids)."""
    if not enabled() or request.query_params.get("publicidade") != "1":
        return
    ids = carried(request)
    response.set_cookie(INTENT_COOKIE, "~".join(("1", ids.get("ttclid", ""), ids.get("ttp", ""))), max_age=600,
                        path="/", httponly=True, secure=secure_cookie(), samesite="lax")


def google_choice(response, request, owner, new):
    """Google callback: apply a ticked box; a new account also counts as a sign-up."""
    value = request.cookies.get(INTENT_COOKIE, "")
    if not value:
        return
    response.delete_cookie(INTENT_COOKIE, path="/", secure=secure_cookie(), httponly=True, samesite="lax")
    parts = (value.split("~") + ["", ""])[:3]
    if not enabled() or parts[0] != "1" or not owner:
        return
    try:
        decide(response, request, True, parts[1], parts[2], owner=owner)
        if new:
            registered(response, request, owner, accepted=True, click=parts[1], ttp=parts[2])
    except Exception:  # noqa: BLE001 - signing in must never depend on this
        log.warning("PLANET-IA ads Google choice failed")


def registered(response, request, owner, accepted=None, click="", ttp=""):
    """Called right after a new account is created (email or Google sign-up)."""
    try:
        if accepted is None:
            accepted = consent(request) is True
        if not enabled() or not accepted or not owner:
            return
        event_id = f"reg-{owner}"
        _cookie(response, PENDING_COOKIE, event_id, 600)
        link_account(request, owner, click, ttp)
        _background(send, "CompleteRegistration", event_id, owner, **_from_request(request, click, ttp))
    except Exception:  # noqa: BLE001 - a sign-up must never depend on this
        log.warning("PLANET-IA ads registration hook failed")


def _carry(request, response):
    """A redirect from the plan choice to sign-up keeps the ad ids in the address (no cookie)."""
    if request.method != "GET" or request.url.path not in CARRY_FROM or response.status_code not in (302, 303, 307):
        return
    ids = carried(request)
    location = response.headers.get("location", "")
    if not ids or not location.startswith("/conta/") or location.startswith("//"):
        return
    from urllib.parse import urlencode
    response.headers["location"] = location + ("&" if "?" in location else "?") + urlencode(ids)


async def middleware(request, call_next):
    """Keeps the ad click id (with consent), clears one-shot cookies and sends server events."""
    response = await call_next(request)
    if not enabled():
        return response
    try:
        path = request.url.path
        if path in WEBHOOK_PATHS:
            if response.status_code == 200:
                _background(sweep_payments)
            return response
        if getattr(request.state, "admin_site", False) or path.startswith(("/static/", "/uploads/")):
            return response
        choice = consent(request)
        if choice is not True:
            _carry(request, response)
            return response
        owner = getattr(request.state, "account_id", None)
        if request.method == "POST" and path in CHECKOUT_PATHS and response.status_code == 303 and owner:
            event_id = request.cookies.get(CHECKOUT_COOKIE, "")
            if not _EVENT_ID.fullmatch(event_id):
                event_id = "chk-" + secrets.token_hex(12)
            _drop(response, CHECKOUT_COOKIE, httponly=False)
            link_account(request, owner)
            _background(send, "InitiateCheckout", event_id, owner, **_from_request(request))
            return response
        if request.method == "GET":
            click = request.query_params.get("ttclid", "")
            if _CLICK.fullmatch(click):
                _cookie(response, CLICK_COOKIE, click, CLICK_AGE)
            carried = request.query_params.get("ttp", "")
            if _TTP.fullmatch(carried) and not request.cookies.get("_ttp"):
                _cookie(response, TTP_COOKIE, carried, CLICK_AGE)
            ctype = response.headers.get("content-type", "")
            if (request.cookies.get(PENDING_COOKIE) and response.status_code == 200 and ctype.startswith("text/html")):
                _drop(response, PENDING_COOKIE)
    except Exception:  # noqa: BLE001 - measurement must never break a page
        log.warning("PLANET-IA ads middleware failed")
    return response
