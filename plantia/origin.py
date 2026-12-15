"""Origin measurement (UTM) of visitors, sign-ups and subscriptions.

First-party only, off by default (PLANET_ORIGIN_TRACKING=1) and consent-based:
nothing is read, stored or counted until the visitor accepts. Never stores IP or
user agent, never talks to a third party. See docs/RASTREAMENTO-ORIGEM.md.
"""

from datetime import datetime, timedelta, timezone
import hashlib
import os
import re
import time
from urllib.parse import parse_qsl, urlencode, urlsplit

from sqlalchemy import text

from plantia.database import get_engine
from plantia.security import secure_cookie

CONSENT_COOKIE = "planet_origin_consent"   # "<1|0>.<notice version>.<YYYYMMDD>": choice, notice version and day
NOTICE_VERSION = "v1"
DATA_COOKIE = "planet_origin"              # validated origin, first-party
CONSENT_AGE = 180 * 86400
DATA_AGE = 30 * 86400
FIELDS = ("utm_source", "utm_medium", "utm_campaign", "utm_content", "ref")
MAX_LENGTH = 64
_VALUE = re.compile(r"[a-z0-9][a-z0-9._~-]{0,63}")
_DAY = re.compile(r"20[0-9]{2}-[01][0-9]-[0-3][0-9]")
_SEEN = re.compile(r"[0-9]{8}[0-9a-f]{8}")
TZ = timezone(timedelta(hours=-3))  # same day boundaries as the owner panel


def enabled():
    return os.getenv("PLANET_ORIGIN_TRACKING", "").strip().lower() in {"1", "true", "yes", "on"}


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
    """True accepted, False refused, None undecided."""
    value = request.cookies.get(CONSENT_COOKIE) or ""
    return {"1": True, "0": False}.get(value.split(".", 1)[0])


def today():
    return datetime.now(TZ).date().isoformat()


def _key(found):
    return hashlib.sha256("|".join(found.get(f, "") for f in FIELDS).encode()).hexdigest()[:8]


def stored(request):
    """Origin kept in the visitor's cookie (only meaningful with consent), re-validated on read."""
    raw = request.cookies.get(DATA_COOKIE, "")[:512]
    found = parse(parse_qsl(raw, keep_blank_values=False, max_num_fields=10))
    values = dict(parse_qsl(raw, max_num_fields=10))
    first = values.get("d", "")
    seen = values.get("l", "")
    found["d"] = first if _DAY.fullmatch(first) else ""
    found["l"] = seen if _SEEN.fullmatch(seen) else ""
    return found if any(f in found for f in FIELDS) else {}


def _cookie_value(found, first, seen):
    items = [(f, found[f]) for f in FIELDS if f in found]
    return urlencode(items + [("d", first), ("l", seen)])


def _set(response, name, value, age):
    response.set_cookie(name, value, max_age=age, httponly=True, secure=secure_cookie(), samesite="lax")


def forget(response):
    response.delete_cookie(DATA_COOKIE, secure=secure_cookie(), httponly=True, samesite="lax")


def decide(response, request, accepted, found=None):
    """Register the visitor's choice. Refusing stores nothing and erases what was kept."""
    stamp = datetime.now(TZ).strftime("%Y%m%d")
    _set(response, CONSENT_COOKIE, f"{'1' if accepted else '0'}.{NOTICE_VERSION}.{stamp}", CONSENT_AGE)
    if not accepted:
        forget(response)
    elif found:
        remember(response, found, request)


def remember(response, found, request):
    """Keep the first origin (30 days) and count one visit per day and campaign."""
    previous = stored(request) if request is not None else {}
    day = today()
    seen = day.replace("-", "") + _key(found)
    first_touch = {f: previous[f] for f in FIELDS if f in previous} or found
    first_day = previous.get("d") or day
    if previous.get("l") != seen:
        count_visit(day, found)
    _set(response, DATA_COOKIE, _cookie_value(first_touch, first_day, seen), DATA_AGE)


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


def _columns(found):
    return {"source": found.get("utm_source", ""), "medium": found.get("utm_medium", ""),
            "campaign": found.get("utm_campaign", ""), "content": found.get("utm_content", ""),
            "ref": found.get("ref", "")}


def count_visit(day, found):
    """Aggregate counter by day and campaign: no personal identifier is stored."""
    values = {**_columns(found), "day": day}
    with get_engine().begin() as db:
        db.execute(text("""INSERT INTO origin_visits_daily(day,source,medium,campaign,content,ref,visits)
            VALUES (:day,:source,:medium,:campaign,:content,:ref,1)
            ON CONFLICT(day,source,medium,campaign,content,ref) DO UPDATE SET visits=visits+1"""), values)


def record_signup(request, account_id):
    """Link the consented origin to the new account. Never raises: a signup must not depend on this."""
    try:
        if not enabled() or consent(request) is not True:
            return False
        found = stored(request)
        if not any(f in found for f in FIELDS):
            return False
        with get_engine().begin() as db:
            db.execute(text("""INSERT OR IGNORE INTO account_origin
                (account_id,source,medium,campaign,content,ref,first_visit,signed_up_at)
                VALUES (:id,:source,:medium,:campaign,:content,:ref,:first,:now)"""),
                       {"id": account_id, **_columns(found), "first": found.get("d") or today(), "now": int(time.time())})
        return True
    except Exception:  # noqa: BLE001 - measurement is optional
        return False


def withdraw(account_id):
    """Consent revoked while signed in: delete the origin linked to the account."""
    with get_engine().begin() as db:
        db.execute(text("DELETE FROM account_origin WHERE account_id=:id"), {"id": account_id})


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
            WHERE signed_up_at>=:a AND signed_up_at<:b"""), {"a": start, "b": end}).mappings():
        item = line(r["source"], r["campaign"], r["content"])
        item["signups"] += 1
        item["subscribers"] += r["account_id"] in paying
    table = [{"campaign": k[0], "content": k[1], "source": k[2], **v} for k, v in rows.items()]
    table.sort(key=lambda r: (-r["signups"], -r["visits"], r["campaign"]))
    totals = {key: sum(r[key] for r in table) for key in ("visits", "signups", "subscribers")}
    return {"rows": table, "totals": totals}


async def middleware(request, call_next):
    """Counts consented visits; carries a not-yet-decided origin through local redirects."""
    response = await call_next(request)
    if not enabled() or request.method != "GET" or response.status_code >= 400:
        return response
    path = request.url.path
    if (path.startswith(("/static/", "/api/", "/uploads/", "/admin")) or path in {"/health", "/sw.js", "/medicao-origem"}
            or getattr(request.state, "admin_site", False)):
        return response
    found = from_request(request)
    if not found:
        return response
    choice = consent(request)
    if choice is True:
        from starlette.concurrency import run_in_threadpool
        try:
            await run_in_threadpool(remember, response, found, request)
        except Exception:  # noqa: BLE001 - measurement must never break a page
            pass
    elif choice is None and 300 <= response.status_code < 400 and "location" in response.headers:
        response.headers["location"] = with_params(response.headers["location"], found)
    return response
