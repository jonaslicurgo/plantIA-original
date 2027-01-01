"""First-party funnel of the service: campaign visit → try → sign-up → first identification → checkout → purchase.

Only counts from the application's own database, shown aggregated to administrators.
No cookie, no third party, no personal data on the screen. The campaign is the one already
kept by plantia/origin.py; the market is the one the application already knows (markets.py).
"""

from datetime import date, datetime, timedelta, timezone
import logging
import time

from sqlalchemy import text

from plantia import ads_pixel, evaluation, markets
from plantia.database import get_engine

TZ = timezone(timedelta(hours=-3))
CHECKOUT_PATHS = {"/assinatura/checkout", "/assinatura/pix"}
STEPS = ("visits", "trials", "claimed", "signups", "identified", "checkouts", "purchases")
# (name, numerator, denominator)
RATES = (("visit_trial", "trials", "visits"), ("visit_signup", "signups", "visits"),
         ("trial_signup", "claimed", "trials"), ("signup_identified", "identified", "signups"),
         ("identified_checkout", "checkouts", "identified"), ("checkout_purchase", "purchases", "checkouts"))
log = logging.getLogger(__name__)


def init():
    """Additive migration. Reverse: DROP VIEW purchase_origin; DROP TABLE account_market;
    DROP TABLE account_first_identification; DROP TABLE checkout_starts."""
    with get_engine().begin() as db:
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS account_market (
            account_id INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE, market TEXT NOT NULL)""")
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS account_first_identification (
            account_id INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE, at INTEGER NOT NULL)""")
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS checkout_starts (
            id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            at INTEGER NOT NULL)""")
        db.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_checkout_starts_at ON checkout_starts(at)")
        # Accounts that had identified before this existed: recorded with their real date, so they
        # never count (or send an event) again as a first identification.
        db.exec_driver_sql("""INSERT OR IGNORE INTO account_first_identification(account_id,at)
            SELECT m.account_id, min(m.created_at) FROM ai_meter m JOIN accounts a ON a.id=m.account_id
            WHERE m.feature='identify' AND m.state='success' GROUP BY m.account_id""")
        # Every paid charge inherits the campaign of its account (and follows the opt-out:
        # withdrawing deletes account_origin, so the purchase goes back to "no campaign").
        db.exec_driver_sql("DROP VIEW IF EXISTS purchase_origin")
        db.exec_driver_sql("""CREATE VIEW purchase_origin AS
            SELECT 'pay-' || i.invoice_id AS purchase_id, i.account_id, i.paid_at AS at, i.amount,
                upper(i.currency) AS currency, coalesce(o.source,'') AS utm_source, coalesce(o.medium,'') AS utm_medium,
                coalesce(o.campaign,'') AS utm_campaign, coalesce(o.content,'') AS utm_content,
                coalesce(s.market, m.market, '') AS market
            FROM card_invoices i
            LEFT JOIN account_origin o ON o.account_id=i.account_id
            LEFT JOIN subscriptions s ON s.provider='stripe' AND s.external_id=i.subscription AND s.account_id=i.account_id
            LEFT JOIN account_market m ON m.account_id=i.account_id
            WHERE i.amount>0 AND i.account_id IS NOT NULL
            UNION ALL
            SELECT 'pix-' || p.id, p.account_id, p.created, p.amount, 'BRL', coalesce(o.source,''),
                coalesce(o.medium,''), coalesce(o.campaign,''), coalesce(o.content,''), 'BR'
            FROM pix_orders p LEFT JOIN account_origin o ON o.account_id=p.account_id
            WHERE p.state IN ('paid','refunded') AND p.amount>0""")


def signed_up(request, owner):
    """Market of a new account. Never raises: a sign-up must not depend on this."""
    try:
        with get_engine().begin() as db:
            db.execute(text("INSERT OR IGNORE INTO account_market VALUES (:id,:m)"),
                       {"id": owner, "m": markets.for_request(request)})
    except Exception:  # noqa: BLE001
        log.warning("PLANET-IA funnel sign-up not recorded")


def identified(request, owner, *, consented=None, response=None):
    """Record the first completed identification of an account and report it (with consent) once.

    consented: None means the advertising choice of this browser, as for the other events."""
    try:
        with get_engine().begin() as db:
            first = db.execute(text("""INSERT OR IGNORE INTO account_first_identification(account_id,at)
                VALUES (:id,:now)"""), {"id": owner, "now": int(time.time())}).rowcount == 1
        if not first:
            return False
        if consented is None:
            consented = ads_pixel.consent(request) is True
        ads_pixel.first_identification(request, owner, consented, response)
        return True
    except Exception:  # noqa: BLE001 - measurement is optional
        log.warning("PLANET-IA funnel first identification not recorded")
        return False


def checkout_started(owner):
    with get_engine().begin() as db:
        db.execute(text("INSERT INTO checkout_starts(account_id,at) VALUES (:id,:now)"),
                   {"id": owner, "now": int(time.time())})


async def middleware(request, call_next):
    """A checkout started = the plan form was answered with the payment page."""
    response = await call_next(request)
    owner = getattr(request.state, "account_id", None)
    if (request.method == "POST" and request.url.path in CHECKOUT_PATHS and owner and response.status_code == 303
            and not response.headers.get("location", "").startswith("/conta/")):
        from starlette.concurrency import run_in_threadpool
        try:
            await run_in_threadpool(checkout_started, owner)
        except Exception:  # noqa: BLE001 - measurement must never break a payment
            log.warning("PLANET-IA funnel checkout not recorded")
    return response


def _day(ts):
    return datetime.fromtimestamp(ts, TZ).date().isoformat()


def rates(counts):
    return {name: counts[num] / counts[den] if counts[den] else None for name, num, den in RATES}


def report(db, first_day, last_day, campaign="", content=""):
    """Counts per (day, market) between two ISO days (inclusive), optionally one campaign/content.

    Each step counts the events of that day (not a cohort), except trial → sign-up, which follows
    the same trials. Checkouts and purchases count accounts, and only the first purchase of each."""
    start = int(datetime.fromisoformat(first_day).replace(tzinfo=TZ).timestamp())
    end = int((datetime.fromisoformat(last_day).replace(tzinfo=TZ) + timedelta(days=1)).timestamp())
    cells, seen = {}, set()

    def wanted(row):
        return (not campaign or row["campaign"] == campaign) and (not content or row["content"] == content)

    def add(day, market, step, n=1):
        cell = cells.setdefault((day, market or "—"), dict.fromkeys(STEPS, 0))
        cell[step] += n

    params = {"a": first_day, "b": last_day, "s": start, "e": end}
    # Visits: the total per day and campaign already existed; the market split started with this report.
    totals = {}
    for r in db.execute(text("""SELECT day,source,campaign,content,SUM(visits) n FROM origin_visits_daily
            WHERE day BETWEEN :a AND :b GROUP BY day,source,campaign,content"""), params).mappings():
        totals[(r["day"], r["source"], r["campaign"], r["content"])] = r["n"]
    for r in db.execute(text("""SELECT day,source,campaign,content,market,SUM(visits) n FROM origin_visits_market
            WHERE day BETWEEN :a AND :b GROUP BY day,source,campaign,content,market"""), params).mappings():
        key = (r["day"], r["source"], r["campaign"], r["content"])
        totals[key] = totals.get(key, 0) - r["n"]
        if wanted(r):
            add(r["day"], r["market"], "visits", r["n"])
    for (day, _, camp, cont), n in totals.items():
        if n > 0 and wanted({"campaign": camp, "content": cont}):
            add(day, "", "visits", n)
    for r in db.execute(text("""SELECT day,market,campaign,content,claimed_at FROM trials
            WHERE state='done' AND day BETWEEN :a AND :b AND """ + evaluation.excluding(db, "account_id")),
                        params).mappings():
        if wanted(r):
            add(r["day"], r["market"], "trials")
            if r["claimed_at"]:
                add(r["day"], r["market"], "claimed")
    listed = set(evaluation.listed_ids(db))
    for step, table, ident, at in (("signups", "accounts x", "x.id", "x.created_at"),
                                   ("identified", "account_first_identification x", "x.account_id", "x.at"),
                                   ("checkouts", "checkout_starts x", "x.account_id", "x.at")):
        query = f"""SELECT a.id account_id, {at} at, coalesce(o.campaign,'') campaign,
                coalesce(o.content,'') content, coalesce(m.market,'') market
            FROM {table} JOIN accounts a ON a.id={ident}
            LEFT JOIN account_origin o ON o.account_id=a.id LEFT JOIN account_market m ON m.account_id=a.id
            WHERE a.commercial_role='member' AND {at}>=:s AND {at}<:e"""
        for r in db.execute(text(query), params).mappings():
            key = (step, r["account_id"], _day(r["at"]))
            if wanted(r) and key not in seen and r["account_id"] not in listed:
                seen.add(key)
                add(key[2], r["market"], step)
    for r in db.execute(text("""SELECT p.account_id, min(p.at) at, p.utm_campaign campaign,
                p.utm_content content, p.market
            FROM purchase_origin p JOIN accounts a ON a.id=p.account_id WHERE a.commercial_role='member'
            GROUP BY p.account_id HAVING min(p.at)>=:s AND min(p.at)<:e"""), params).mappings():
        if wanted(r) and r["account_id"] not in listed:
            add(_day(r["at"]), r["market"], "purchases")

    def merged(index):
        groups = {}
        for key, counts in cells.items():
            total = groups.setdefault(key[index], dict.fromkeys(STEPS, 0))
            for step in STEPS:
                total[step] += counts[step]
        return groups

    days = [{"day": k, **v, "rates": rates(v)} for k, v in sorted(merged(0).items(), reverse=True)]
    by_market = [{"market": k, **v, "rates": rates(v)} for k, v in sorted(merged(1).items())]
    total = {step: sum(row[step] for row in days) for step in STEPS}
    detail = [{"day": k[0], "market": k[1], **v, "rates": rates(v)} for k, v in sorted(cells.items(), reverse=True)]
    return {"days": days, "markets": by_market, "detail": detail, "total": {**total, "rates": rates(total)}}


def filters(db):
    """Campaigns and contents ever seen, for the filter lists."""
    found = {}
    for column in ("campaign", "content"):
        found[column] = [r for r in db.execute(text(f"""SELECT {column} FROM origin_visits_daily
            UNION SELECT {column} FROM account_origin UNION SELECT {column} FROM trials
            ORDER BY 1""")).scalars() if r]
    return found


def period(de, ate, days=14):
    today = datetime.now(TZ).date()

    def parse(value, fallback):
        try:
            return date.fromisoformat(value) if value else fallback
        except ValueError:
            return fallback
    end = parse(ate, today)
    start = parse(de, end - timedelta(days=days - 1))
    if end < start:
        start, end = end, start
    start = max(start, end - timedelta(days=400))
    return start.isoformat(), end.isoformat()
