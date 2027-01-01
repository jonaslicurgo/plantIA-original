"""Evaluation access: Premium without charge for listed accounts with a confirmed email.

PLANET_EVALUATION_ACCOUNTS holds "email:YYYY-MM-DD" entries separated by commas. The date is
mandatory, inclusive (Brasília time) and at most MAX_DAYS ahead. It is read at start-up.
Nothing is written to the database: no subscription, payment or role comes from this.
"""

from datetime import date, datetime, timedelta, timezone
import logging
import os
import re

from sqlalchemy import bindparam, text

MAX_DAYS = 120
PLAN = "evaluation"
TZ = timezone(timedelta(hours=-3))
log = logging.getLogger(__name__)
_listed: dict[str, date] = {}


def today():
    return datetime.now(TZ).date()


def load():
    """(Re)read the list. Refused entries are logged by position only, never by email."""
    _listed.clear()
    entries = os.getenv("PLANET_EVALUATION_ACCOUNTS", "").split(",")
    for position, entry in enumerate((e.strip() for e in entries if e.strip()), 1):
        email, _, until = entry.rpartition(":")
        email, until = email.strip().casefold(), until.strip()
        try:
            if "@" not in email or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", until):
                raise ValueError
            day = date.fromisoformat(until)
        except ValueError:
            log.warning("PLANET-IA evaluation entry %d ignored reason=invalid_format", position)
            continue
        if day > today() + timedelta(days=MAX_DAYS):
            log.warning("PLANET-IA evaluation entry %d ignored reason=too_far_ahead", position)
            continue
        _listed[email] = day


def until(db, owner):
    """Last day of access of this account, or None. Only a confirmed, active member account."""
    if not _listed or not owner:
        return None
    email = db.execute(text("""SELECT email FROM accounts WHERE id=:id AND email_verified=1
        AND suspended=0 AND commercial_role='member'"""), {"id": owner}).scalar()
    day = _listed.get((email or "").casefold())
    return day if day and today() <= day else None


def listed_ids(db):
    """Every listed account, expired or not: kept out of sales and funnel figures."""
    if not _listed:
        return []
    query = text("SELECT id FROM accounts WHERE email IN :emails").bindparams(bindparam("emails", expanding=True))
    return [int(i) for i in db.execute(query, {"emails": list(_listed)}).scalars()]


def excluding(db, column):
    """SQL condition that leaves listed accounts out (column is a fixed name from the code)."""
    ids = listed_ids(db)
    return f"({column} IS NULL OR {column} NOT IN ({','.join(map(str, ids))}))" if ids else "1=1"
