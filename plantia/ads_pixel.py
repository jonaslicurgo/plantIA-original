"""Advertising measurement: the official TikTok pixel and the Meta pixel, with their server APIs.

Two platforms share the same choice, the same tables and the same event ids. Each one has its
own flag (PLANET_TIKTOK_PIXEL=1, PLANET_META_PIXEL=1), off by default. Meta: PageView and
ViewContent in the browser, CompleteRegistration and InitiateCheckout in the browser + server
(Conversions API) with the same event id, Purchase on the server only after the payment is
confirmed. Internal documents: docs/PIXEL-TIKTOK.md and docs/PIXEL-META.md.

Consent-based: the pixel script is only
written into the page, and server events are only sent, after the visitor accepts
"publicidade" (a choice separate from the internal campaign measurement). No banner and
nothing on the login, install or checkout screens. Two discreet controls: an optional box,
unchecked by default, in the sign-up form (also valid for "Continue with Google"), and the
privacy preferences page linked in the footer (/preferencias-privacidade). Neither sign-up
nor install depends on it; the details are in the privacy policy.

Events and deduplication
- Visit: ``ttq.page()`` in the browser (browser only).
- Sign-up: CompleteRegistration, browser + server with the same event_id
  ``reg-<account id>``.
- Checkout start: InitiateCheckout, browser + server with the same random event_id
  that the page puts in a short-lived cookie before submitting the form.
- Confirmed purchase: CompletePayment, server only, after the payment provider
  confirmed it (card invoice paid or Pix order paid); event_id ``pay-<invoice>`` /
  ``pix-<order>``.
Every server event is written once per platform to ``ads_events_sent`` (primary key = event id
for TikTok, ``meta:<event id>`` for Meta), so webhook retries or repeated sweeps never send it
twice and one platform never blocks the other; the platform also merges a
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

PIXEL_ID = "DCJ72KBC77U59480G8R0"   # the only official TikTok pixel: never replace it with another one
ENDPOINT = "https://business-api.tiktok.com/open_api/v1.3/event/track/"
META_PIXEL_ID = "1466684915624965"  # the only official Meta pixel
if not re.fullmatch(r"\d{15,16}", META_PIXEL_ID):
    raise RuntimeError("invalid Meta pixel id")
META_API_VERSION = "v27.0"
CHECKOUT_WINDOW = 24 * 3600  # a payment this soon after a checkout came from that checkout
META_ENDPOINT = f"https://graph.facebook.com/{META_API_VERSION}/{META_PIXEL_ID}/events"
META_MAX_AGE = 6 * 86400                 # the API rejects the whole request if an event is older than 7 days
CONSENT_COOKIE = "planet_ads_consent"    # "<1|0>.<notice version>.<YYYYMMDD>"
# v2: a second recipient (Meta) joined the first (TikTok). A "v1" choice was given for one recipient
# only, so it counts as "not chosen" and the visitor decides again in the privacy preferences.
NOTICE_VERSION = "v2"
CONSENT_AGE = 180 * 86400
PENDING_COOKIE = "planet_ads_event"      # one-shot sign-up event for the next page (event_id only)
CHECKOUT_COOKIE = "planet_ads_checkout"  # event_id the page generated for InitiateCheckout
CLICK_COOKIE = "planet_ttclid"           # ad click id, kept only with consent
TTP_COOKIE = "planet_ttp"                # platform browser id carried from the sales page (fallback for _ttp)
FBCLID_COOKIE = "planet_fbclid"          # Meta ad click id, kept only with consent
FBP_COOKIE = "planet_fbp"                # Meta browser id carried from the sales page (fallback for _fbp)
INTENT_COOKIE = "planet_ads_google"      # box ticked before a Google sign-up (ad ids), 10 minutes
PLATFORM_COOKIES = ("_ttp", "_fbp", "_fbc")  # the platforms' own cookies, erased on refusal
CLICK_AGE = 30 * 86400
CARRY_FROM = {"/assinatura/escolher", "/conta/entrar", "/conta/cadastro"}
CHECKOUT_PATHS = {"/assinatura/checkout", "/assinatura/pix"}
WEBHOOK_PATHS = {"/api/stripe/webhook", "/api/stripe/webhook/live"}
SWEEP_WINDOW = 7 * 86400
ZERO_DECIMAL = {"JPY", "KRW", "VND", "CLP", "PYG", "UGX", "XAF", "XOF", "ISK", "HUF", "TWD"}
_EVENT_ID = re.compile(r"[A-Za-z0-9-]{5,64}")
_CLICK = re.compile(r"[A-Za-z0-9._-]{8,512}")
_TTP = re.compile(r"[A-Za-z0-9._-]{8,128}")
_FBP = re.compile(r"fb\.\d\.\d{10,13}\.\d{4,20}")
_FBC = re.compile(r"fb\.\d\.\d{10,13}\.[A-Za-z0-9_-]{8,512}")
_FBCLID = re.compile(r"[A-Za-z0-9_-]{8,512}")
PLATFORMS = ("tiktok", "meta")
TZ = timezone(timedelta(hours=-3))
log = logging.getLogger(__name__)
_sweeping = threading.Lock()


def _flag(name):
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def tiktok_enabled():
    return _flag("PLANET_TIKTOK_PIXEL")


def meta_enabled():
    return _flag("PLANET_META_PIXEL")


def enabled():
    """Any advertising platform on (the privacy choice, the middleware and the page script exist)."""
    return tiktok_enabled() or meta_enabled()


def server_enabled(platform="tiktok"):
    """Server APIs need an access token, kept only in the environment (never in code or logs)."""
    if platform == "meta":
        return meta_enabled() and bool(os.getenv("PLANET_META_CAPI_TOKEN", "").strip())
    return tiktok_enabled() and bool(os.getenv("PLANET_TIKTOK_EVENTS_TOKEN", "").strip())


def consent(request):
    """True accepted, False refused, None undecided (or decided under an older notice version)."""
    parts = (request.cookies.get(CONSENT_COOKIE) or "").split(".")
    if len(parts) < 2 or parts[1] != NOTICE_VERSION:
        return None
    return {"1": True, "0": False}.get(parts[0])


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
    """Additive migration. Reverse: DROP TABLE ads_consent; DROP TABLE ads_events_sent.

    Meta (docs/PIXEL-META.md): two columns added to ads_consent (fbp, fbc); Meta rows of
    ads_events_sent use the key "meta:<event id>". Reverse only the Meta part:
    DELETE FROM ads_events_sent WHERE event_id LIKE 'meta:%';
    ALTER TABLE ads_consent DROP COLUMN fbp; ALTER TABLE ads_consent DROP COLUMN fbc;
    ALTER TABLE ads_consent DROP COLUMN agent; ALTER TABLE ads_consent DROP COLUMN page; ALTER TABLE ads_consent DROP COLUMN checkout_at;
    (agent/page: browser and page of the last checkout, so the paid Purchase goes as a website event.)"""
    with get_engine().begin() as db:
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS ads_consent (
            account_id INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
            accepted_at INTEGER NOT NULL, ttp TEXT NOT NULL DEFAULT '', ttclid TEXT NOT NULL DEFAULT '')""")
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS ads_events_sent (
            event_id TEXT PRIMARY KEY, event TEXT NOT NULL,
            account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL, sent_at INTEGER NOT NULL)""")
        have = {row[1] for row in db.exec_driver_sql("PRAGMA table_info(ads_consent)")}
        for column in ("fbp", "fbc", "agent", "page"):
            if column not in have:
                db.exec_driver_sql(f"ALTER TABLE ads_consent ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
        if "checkout_at" not in have:
            db.exec_driver_sql("ALTER TABLE ads_consent ADD COLUMN checkout_at INTEGER NOT NULL DEFAULT 0")


def safe_next(value):
    """Local path only; anything else goes home."""
    value = (value or "")[:512]
    if value.startswith("/") and not value.startswith(("//", "/\\")) and "\\" not in value and not urlsplit(value).netloc:
        return value
    return "/"


# ---- consent -----------------------------------------------------------------------------------

def decide(response, request, accepted, click="", ttp="", owner=None, fbclid="", fbp=""):
    """Register the choice. Refusing erases the click ids, the platforms' cookies and the account link."""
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
        if tiktok_enabled() and _CLICK.fullmatch(click or ""):
            _cookie(response, CLICK_COOKIE, click, CLICK_AGE)
        if tiktok_enabled() and _TTP.fullmatch(ttp or "") and not request.cookies.get("_ttp"):
            _cookie(response, TTP_COOKIE, ttp, CLICK_AGE)
        if meta_enabled() and _FBCLID.fullmatch(fbclid or ""):
            _cookie(response, FBCLID_COOKIE, fbclid, CLICK_AGE)
        if meta_enabled() and _FBP.fullmatch(fbp or "") and not request.cookies.get("_fbp"):
            _cookie(response, FBP_COOKIE, fbp, CLICK_AGE)
        if owner:
            link_account(request, owner, click, ttp, fbclid, fbp)
    else:
        for name in (CLICK_COOKIE, TTP_COOKIE, FBCLID_COOKIE, FBP_COOKIE, PENDING_COOKIE):
            _drop(response, name)
        # The platforms' own browser ids (set by their pixels on this host or the shared domain).
        # The pixels write them with an explicit Domain (this host, or the shared parent domain).
        for name in PLATFORM_COOKIES:
            response.delete_cookie(name, secure=secure_cookie(), samesite="lax")
            for where in {domain, (request.url.hostname or "").lower()} - {None, ""}:
                response.delete_cookie(name, secure=secure_cookie(), samesite="lax", domain=where)
        if owner:
            withdraw(owner)


def _identifiers(request, click="", ttp=""):
    """Ids from the cookies, or the ones just carried by the form when the cookies are not there yet."""
    ttp = (request.cookies.get("_ttp") or request.cookies.get(TTP_COOKIE) or ttp or "")[:128]
    click = (request.cookies.get(CLICK_COOKIE) or click or "")[:512]
    return (ttp if _TTP.fullmatch(ttp) else ""), (click if _CLICK.fullmatch(click) else "")


def _meta_ids(request, fbclid="", fbp=""):
    """Meta browser id (fbp) and click id (fbc): cookie of the pixel first, else carried by the address/form.

    fbc is the pixel cookie (_fbc) or is built from the click id as fb.1.<ms>.<fbclid>."""
    fbp = (request.cookies.get("_fbp") or request.cookies.get(FBP_COOKIE) or fbp or "")[:128]
    fbc = (request.cookies.get("_fbc") or "")[:600]
    if not _FBC.fullmatch(fbc):
        click = (request.cookies.get(FBCLID_COOKIE) or fbclid or "")[:512]
        fbc = f"fb.1.{int(time.time() * 1000)}.{click}" if _FBCLID.fullmatch(click) else ""
    return (fbp if _FBP.fullmatch(fbp) else ""), fbc


def carried(request):
    """Ad ids in the address (from the sales page or the ad), before any choice. Never stored."""
    names = []
    if tiktok_enabled():
        names += [("ttclid", _CLICK), ("ttp", _TTP)]
    if meta_enabled():
        names += [("fbclid", _FBCLID), ("fbp", _FBP)]
    return {name: value for name, pattern in names if pattern.fullmatch(value := request.query_params.get(name, ""))}


def link_account(request, owner, click="", ttp="", fbclid="", fbp="", checkout=False):
    """Remember, for the account, that it accepted (needed by server-only purchase events).

    At checkout it also keeps the browser and the page, so Meta can take the paid Purchase as a
    website event (action_source "website" needs both); erased with the row on refusal."""
    try:
        agent = request.headers.get("user-agent", "")[:512] if checkout and meta_enabled() else ""
        page = _page(request) if checkout and meta_enabled() else ""
        ttp, click = _identifiers(request, click, ttp)
        fbp, fbc = _meta_ids(request, fbclid, fbp)
        if not tiktok_enabled():
            ttp = click = ""
        if not meta_enabled():
            fbp = fbc = ""
        with get_engine().begin() as db:
            db.execute(text("""INSERT INTO ads_consent(account_id,accepted_at,ttp,ttclid,fbp,fbc,agent,page,checkout_at)
                VALUES (:id,:now,:ttp,:click,:fbp,:fbc,:agent,:page,CASE WHEN :page<>'' THEN :now ELSE 0 END)
                ON CONFLICT(account_id) DO UPDATE SET ttp=CASE WHEN :ttp<>'' THEN :ttp ELSE ttp END,
                ttclid=CASE WHEN :click<>'' THEN :click ELSE ttclid END,
                fbp=CASE WHEN :fbp<>'' THEN :fbp ELSE fbp END,
                fbc=CASE WHEN :fbc<>'' AND fbc='' THEN :fbc ELSE fbc END,
                agent=CASE WHEN :agent<>'' THEN :agent ELSE agent END,
                page=CASE WHEN :page<>'' THEN :page ELSE page END,
                checkout_at=CASE WHEN :page<>'' THEN :now ELSE checkout_at END"""),
                       {"id": owner, "now": int(time.time()), "ttp": ttp, "click": click, "fbp": fbp, "fbc": fbc,
                        "agent": agent, "page": page})
    except Exception:  # noqa: BLE001 - measurement is optional
        log.warning("PLANET-IA ads consent link failed")


def _page(request):
    """The app page the visitor was on (same site only), without the query string."""
    referer = request.headers.get("referer", "")
    base = str(request.base_url).rstrip("/")
    if referer.startswith(base + "/"):
        return referer.split("?", 1)[0].split("#", 1)[0][:1024]
    return base + "/assinatura"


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
    # The sign-up form shows the optional box (ticked only if already accepted); ad ids that arrived
    # in the address travel with the form, so ticking it keeps the attribution.
    data = {"ads_enabled": True, "ads_signup": {"checked": choice is True, "carried": carried(request)}}
    if choice is True:
        pending = request.cookies.get(PENDING_COOKIE, "")
        data["ads_pixel"] = {"id": PIXEL_ID if tiktok_enabled() else "", "meta": META_PIXEL_ID if meta_enabled() else "",
                             "events": [{"name": "CompleteRegistration", "event_id": pending}]
                             if _EVENT_ID.fullmatch(pending) and pending.startswith("reg-") else []}
    return data


# ---- server events -----------------------------------------------------------------------------

def _sha(value):
    return hashlib.sha256(value.strip().lower().encode()).hexdigest()


def _key(platform, event_id):
    """Row key in ads_events_sent: the plain id for TikTok (existing rows), "meta:<id>" for Meta."""
    return f"meta:{event_id}" if platform == "meta" else event_id


def _claim(key, event, owner):
    """True only the first time a key is seen: the guard against duplicates."""
    with get_engine().begin() as db:
        return db.execute(text("""INSERT OR IGNORE INTO ads_events_sent(event_id,event,account_id,sent_at)
            VALUES (:e,:n,:o,:t)"""), {"e": key, "n": event, "o": owner, "t": int(time.time())}).rowcount == 1


def _release(key):
    with get_engine().begin() as db:
        db.execute(text("DELETE FROM ads_events_sent WHERE event_id=:e"), {"e": key})


def _post(body):
    request = urllib.request.Request(ENDPOINT, data=json.dumps(body).encode(), method="POST", headers={
        "Content-Type": "application/json", "Access-Token": os.getenv("PLANET_TIKTOK_EVENTS_TOKEN", "").strip()})
    with urllib.request.urlopen(request, timeout=8) as reply:  # noqa: S310 - fixed https endpoint
        answer = json.loads(reply.read(65536) or b"{}")
    if answer.get("code") not in (0, None):
        raise RuntimeError(f"code {answer.get('code')}")


def _post_meta(body):
    """Conversions API call. The token travels only in the request body, never in the address or a log."""
    payload = {**body, "access_token": os.getenv("PLANET_META_CAPI_TOKEN", "").strip()}
    request = urllib.request.Request(META_ENDPOINT, data=json.dumps(payload).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=8) as reply:  # noqa: S310 - fixed https endpoint
        answer = json.loads(reply.read(65536) or b"{}")
    if answer.get("error") or answer.get("events_received") != len(body["data"]):
        raise RuntimeError("not received")


def build(event, event_id, owner, *, email="", ttp="", click="", ip="", agent="", url="", properties=None, at=None, **_other):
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


def build_meta(event, event_id, owner, *, email="", fbp="", fbc="", ip="", agent="", url="", properties=None, at=None,
               **_other):
    """Conversions API payload. Only e-mail and account id are sent, and only as SHA-256 (never in clear)."""
    user = {}
    if email:
        user["em"] = [_sha(email)]
    if owner:
        user["external_id"] = [_sha(str(owner))]
    if ip:
        user["client_ip_address"] = ip
    if agent:
        user["client_user_agent"] = agent[:512]
    if fbp:
        user["fbp"] = fbp
    if fbc:
        user["fbc"] = fbc
    # "website" needs the page and the browser; a payment confirmed on the server has neither.
    website = bool(agent and url)
    item = {"event_name": event, "event_time": int(at or time.time()), "event_id": event_id,
            "action_source": "website" if website else "system_generated", "user_data": user}
    if website:
        item["event_source_url"] = url[:1024]
    if properties:
        item["custom_data"] = properties
    body = {"data": [item]}
    test_code = os.getenv("PLANET_META_TEST_EVENT_CODE", "").strip()
    if test_code:
        body["test_event_code"] = test_code
    return body


def send(event, event_id, owner, *, platform="tiktok", release_on_failure=False, **fields):
    """Send one server event once to one platform. Returns True when it was sent now."""
    if not server_enabled(platform) or not _EVENT_ID.fullmatch(event_id or ""):
        return False
    key = _key(platform, event_id)
    try:
        if platform == "meta" and fields.get("at") and time.time() - fields["at"] > META_MAX_AGE:
            return False  # too old for the API; never claimed, so nothing blocks it
        if not _claim(key, event, owner):
            return False
        if owner and not fields.get("email"):
            with get_engine().connect() as db:
                fields["email"] = db.execute(text("SELECT email FROM accounts WHERE id=:id"), {"id": owner}).scalar() or ""
        if platform == "meta":
            _post_meta(build_meta(event, event_id, owner, **fields))
        else:
            _post(build(event, event_id, owner, **fields))
        return True
    except Exception as error:  # noqa: BLE001 - measurement is optional
        log.warning("PLANET-IA ads event not sent platform=%s event=%s reason=%s", platform, event, type(error).__name__)
        if release_on_failure:
            try:
                _release(key)
            except Exception:  # noqa: BLE001
                pass
        return False


NAMES = {"registration": {"tiktok": "CompleteRegistration", "meta": "CompleteRegistration"},
         "checkout": {"tiktok": "InitiateCheckout", "meta": "InitiateCheckout"},
         "purchase": {"tiktok": "CompletePayment", "meta": "Purchase"}}


def emit(kind, event_id, owner, **fields):
    """Server event for every platform that is on (each with its own once-only record)."""
    return sum(send(NAMES[kind][platform], event_id, owner, platform=platform, **fields) for platform in PLATFORMS)


def _from_request(request, click="", ttp="", fbclid="", fbp=""):
    from plantia import accounts
    ttp, click = _identifiers(request, click, ttp)
    fbp, fbc = _meta_ids(request, fbclid, fbp)
    return {"ttp": ttp, "click": click, "fbp": fbp, "fbc": fbc, "ip": accounts.CLIENT_IP.get() or "",
            "agent": request.headers.get("user-agent", ""), "url": str(request.url).split("?", 1)[0]}


def _background(function, *args, **kwargs):
    threading.Thread(target=function, args=args, kwargs=kwargs, daemon=True).start()


def _amount(value, currency):
    return value if currency.upper() in ZERO_DECIMAL else round(value / 100, 2)


def _browser(row):
    """Browser and page of the checkout that led to this payment: a first payment made right after a
    checkout is a website Purchase; a later automatic renewal stays system_generated (Meta's own example)."""
    if row["page"] and row["agent"] and 0 <= (row["at"] or 0) - (row["checkout_at"] or 0) <= CHECKOUT_WINDOW:
        return {"agent": row["agent"], "url": row["page"]}
    return {}


def sweep_payments(now=None):
    """Purchase for confirmed payments of consenting accounts, once each and per platform."""
    live = [p for p in PLATFORMS if server_enabled(p)]
    if not live or not _sweeping.acquire(blocking=False):
        return 0
    try:
        since = int(now or time.time()) - SWEEP_WINDOW
        with get_engine().connect() as db:
            rows = db.execute(text("""
                SELECT 'pay-' || i.invoice_id AS event_id, i.account_id, i.amount, i.currency, i.paid_at AS at,
                       c.ttp, c.ttclid, c.fbp, c.fbc, c.agent, c.page, c.checkout_at FROM card_invoices i JOIN ads_consent c ON c.account_id=i.account_id
                WHERE i.amount>0 AND i.paid_at>=:since
                  AND ((:tt=1 AND NOT EXISTS (SELECT 1 FROM ads_events_sent s WHERE s.event_id='pay-' || i.invoice_id))
                    OR (:mt=1 AND NOT EXISTS (SELECT 1 FROM ads_events_sent s WHERE s.event_id='meta:pay-' || i.invoice_id)))
                UNION ALL
                SELECT 'pix-' || o.id, o.account_id, o.amount, 'BRL', o.created, c.ttp, c.ttclid, c.fbp, c.fbc, c.agent, c.page, c.checkout_at
                FROM pix_orders o JOIN ads_consent c ON c.account_id=o.account_id
                WHERE o.state='paid' AND o.amount>0 AND o.created>=:since
                  AND ((:tt=1 AND NOT EXISTS (SELECT 1 FROM ads_events_sent s WHERE s.event_id='pix-' || o.id))
                    OR (:mt=1 AND NOT EXISTS (SELECT 1 FROM ads_events_sent s WHERE s.event_id='meta:pix-' || o.id)))"""),
                {"since": since, "tt": int("tiktok" in live), "mt": int("meta" in live)}).mappings().all()
        sent = 0
        for r in rows:
            event_id = re.sub(r"[^A-Za-z0-9-]", "-", r["event_id"])[:64]
            sent += emit("purchase", event_id, r["account_id"], release_on_failure=True,
                         ttp=r["ttp"], click=r["ttclid"], fbp=r["fbp"], fbc=r["fbc"], at=r["at"],
                         **_browser(r),
                         properties={"currency": r["currency"].upper(), "value": _amount(r["amount"], r["currency"]),
                                     "content_type": "product"})
        return sent
    except Exception as error:  # noqa: BLE001 - measurement is optional
        log.warning("PLANET-IA ads payment sweep failed reason=%s", type(error).__name__)
        return 0
    finally:
        _sweeping.release()


def registered(response, request, owner, accepted=None, click="", ttp="", fbclid="", fbp=""):
    """Called right after a new account is created (email or Google sign-up)."""
    try:
        if accepted is None:
            accepted = consent(request) is True
        if not enabled() or not accepted or not owner:
            return
        event_id = f"reg-{owner}"
        _cookie(response, PENDING_COOKIE, event_id, 600)
        link_account(request, owner, click, ttp, fbclid, fbp)
        _background(emit, "registration", event_id, owner, **_from_request(request, click, ttp, fbclid, fbp))
    except Exception:  # noqa: BLE001 - a sign-up must never depend on this
        log.warning("PLANET-IA ads registration hook failed")


_INTENT_IDS = ("ttclid", "ttp", "fbclid", "fbp")


def signup_choice(response, request, owner, ticked, shown, ids=None):
    """The optional box of the sign-up form. Unticked never counts as consent.

    ticked: accept (and count the sign-up). Unticked with the box shown: a visitor who had
    accepted before and now unticked it withdraws; an undecided one stays undecided.
    Without the box (API clients): the earlier choice, if any, applies."""
    if not enabled() or not owner:
        return
    ids = ids or {}
    click, ttp, fbclid, fbp = (ids.get(name, "") for name in _INTENT_IDS)
    try:
        if ticked:
            decide(response, request, True, click, ttp, owner=owner, fbclid=fbclid, fbp=fbp)
            registered(response, request, owner, accepted=True, click=click, ttp=ttp, fbclid=fbclid, fbp=fbp)
        elif shown and consent(request) is True:
            decide(response, request, False, owner=owner)
        elif not shown:
            registered(response, request, owner)
    except Exception:  # noqa: BLE001 - a sign-up must never depend on this
        log.warning("PLANET-IA ads sign-up choice failed")


def google_intent(response, request):
    """Before a Google sign-up: remember for the callback that the box was ticked (and the ad ids)."""
    if not enabled() or request.query_params.get("publicidade") != "1":
        return
    ids = carried(request)
    response.set_cookie(INTENT_COOKIE, "~".join(["1"] + [ids.get(name, "") for name in _INTENT_IDS]), max_age=600,
                        path="/", httponly=True, secure=secure_cookie(), samesite="lax")


def google_choice(response, request, owner, new):
    """Google callback: apply a ticked box; a new account also counts as a sign-up."""
    value = request.cookies.get(INTENT_COOKIE, "")
    if not value:
        return
    response.delete_cookie(INTENT_COOKIE, path="/", secure=secure_cookie(), httponly=True, samesite="lax")
    parts = (value.split("~") + [""] * 5)[:5]
    if not enabled() or parts[0] != "1" or not owner:
        return
    patterns = {"ttclid": _CLICK, "ttp": _TTP, "fbclid": _FBCLID, "fbp": _FBP}
    ids = {name: v for name, v in zip(_INTENT_IDS, parts[1:]) if patterns[name].fullmatch(v)}
    try:
        decide(response, request, True, ids.get("ttclid", ""), ids.get("ttp", ""), owner=owner,
               fbclid=ids.get("fbclid", ""), fbp=ids.get("fbp", ""))
        if new:
            registered(response, request, owner, accepted=True, click=ids.get("ttclid", ""), ttp=ids.get("ttp", ""),
                       fbclid=ids.get("fbclid", ""), fbp=ids.get("fbp", ""))
    except Exception:  # noqa: BLE001 - signing in must never depend on this
        log.warning("PLANET-IA ads Google choice failed")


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
            link_account(request, owner, checkout=True)
            _background(emit, "checkout", event_id, owner, **_from_request(request))
            return response
        if request.method == "GET":
            click = request.query_params.get("ttclid", "")
            if tiktok_enabled() and _CLICK.fullmatch(click):
                _cookie(response, CLICK_COOKIE, click, CLICK_AGE)
            carried = request.query_params.get("ttp", "")
            if tiktok_enabled() and _TTP.fullmatch(carried) and not request.cookies.get("_ttp"):
                _cookie(response, TTP_COOKIE, carried, CLICK_AGE)
            fbclid = request.query_params.get("fbclid", "")
            if meta_enabled() and _FBCLID.fullmatch(fbclid):
                _cookie(response, FBCLID_COOKIE, fbclid, CLICK_AGE)
            fbp = request.query_params.get("fbp", "")
            if meta_enabled() and _FBP.fullmatch(fbp) and not request.cookies.get("_fbp"):
                _cookie(response, FBP_COOKIE, fbp, CLICK_AGE)
            ctype = response.headers.get("content-type", "")
            if (request.cookies.get(PENDING_COOKIE) and response.status_code == 200 and ctype.startswith("text/html")):
                _drop(response, PENDING_COOKIE)
    except Exception:  # noqa: BLE001 - measurement must never break a page
        log.warning("PLANET-IA ads middleware failed")
    return response
