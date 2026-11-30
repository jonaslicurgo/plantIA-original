"""Recoverable, account-scoped delivery of email verification codes."""

from contextlib import asynccontextmanager
import hashlib
import hmac
import logging
import os
import secrets
from time import time

import anyio
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from plantia import accounts
from plantia.database import get_engine

LEASE = 60
MAX_ATTEMPTS = 3
LOGGER = logging.getLogger(__name__)


def record(reason, job="-", status=None):
    level = logging.INFO if reason in {"queued", "provider_accepted"} else logging.WARNING
    LOGGER.log(level, "PLANET-IA verification outcome=%s request=%s http_status=%s",
               reason, job, status if status is not None else "-")


def initialize(db):
    db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS verification_outbox (
        id TEXT PRIMARY KEY, owner INTEGER NOT NULL UNIQUE REFERENCES accounts(id) ON DELETE CASCADE,
        locale TEXT NOT NULL, expires INTEGER NOT NULL, due INTEGER NOT NULL,
        attempt INTEGER NOT NULL DEFAULT 0, digest TEXT)""")
    db.exec_driver_sql("CREATE INDEX IF NOT EXISTS verification_outbox_due ON verification_outbox(due)")


def enqueue(email, locale):
    job = secrets.token_hex(16)
    now = int(time())
    with get_engine().begin() as db:
        db.exec_driver_sql("BEGIN IMMEDIATE")
        owner = db.execute(text("""SELECT id FROM accounts
            WHERE email=:email AND suspended=0 AND email_verified=0"""), {"email": email}).scalar()
        if owner is None:
            record("account_ineligible", job)
            return None
        inserted = db.execute(text("""INSERT INTO verification_outbox(id,owner,locale,expires,due)
            VALUES (:id,:owner,:locale,:expiry,:now) ON CONFLICT(owner) DO NOTHING"""),
            {"id": job, "owner": owner, "locale": locale, "expiry": now + accounts.VERIFICATION_AGE,
             "now": now}).rowcount
    record("queued" if inserted else "already_queued", job)
    return job if inserted else None


def _claim(job):
    now = int(time())
    engine = get_engine()
    with engine.connect() as db:
        if not db.execute(text("""SELECT 1 FROM verification_outbox WHERE due<=:now
            AND (:id IS NULL OR id=:id) LIMIT 1"""), {"now": now, "id": job}).scalar():
            return None
    with engine.begin() as db:
        db.exec_driver_sql("BEGIN IMMEDIATE")
        row = db.execute(text("""SELECT q.*,a.email,a.password,a.suspended,a.email_verified
            FROM verification_outbox q JOIN accounts a ON a.id=q.owner
            WHERE q.due<=:now AND (:id IS NULL OR q.id=:id) ORDER BY q.due LIMIT 1"""),
            {"now": now, "id": job}).mappings().first()
        if not row:
            return None
        params = {"id": row["id"], "owner": row["owner"], "purpose": accounts.VERIFICATION_PURPOSE,
                  "now": now}
        reason = None
        if row["expires"] <= now or row["attempt"] >= MAX_ATTEMPTS:
            reason = "retry_window_exhausted"
        elif row["suspended"] or row["email_verified"]:
            reason = "account_ineligible"
        elif not accounts.email_delivery_configured():
            reason = "provider_unconfigured"
        else:
            # Recover the same payload across restarts without persisting plaintext codes.
            key = os.environ["PLANET_RESEND_API_KEY"].strip().encode()
            value = hmac.new(key, f"planet-verification:{row['id']}:{row['password']}".encode(),
                             hashlib.sha256).digest()
            code = f"{int.from_bytes(value, 'big') % 1_000_000:06d}"
            digest = accounts._verification_digest(row["email"], code, row["password"])
            if row["digest"]:
                active = db.execute(text("""SELECT 1 FROM account_tokens WHERE digest=:digest
                    AND account_id=:owner AND purpose=:purpose AND expires>:now"""),
                    {**params, "digest": digest}).scalar()
                if row["digest"] != digest or not active:
                    reason = "code_changed_or_expired"
            else:
                count = db.execute(text("""SELECT count(*) FROM account_tokens
                    WHERE account_id=:owner AND purpose=:purpose AND expires>:now"""), params).scalar_one()
                if count >= 5:
                    reason = "active_code_limit"
                else:
                    created = db.execute(text("""INSERT OR IGNORE INTO account_tokens(digest,account_id,purpose,expires)
                        VALUES (:digest,:owner,:purpose,:expires)"""),
                        {**params, "digest": digest, "expires": now + accounts.VERIFICATION_AGE}).rowcount
                    if not created:
                        reason = "code_collision"
        if reason:
            db.execute(text("DELETE FROM verification_outbox WHERE id=:id"), params)
            record(reason, row["id"])
            return None
        db.execute(text("""UPDATE verification_outbox SET digest=:digest, due=:lease, attempt=attempt+1
            WHERE id=:id"""), {**params, "digest": digest, "lease": now + LEASE})
        return {**row, "digest": digest, "attempt": row["attempt"] + 1, "code": code}


def _complete(job, reason, status=None, *, retry=False, rejected=False, accepted=False):
    with get_engine().begin() as db:
        db.exec_driver_sql("BEGIN IMMEDIATE")
        params = {"id": job["id"], "attempt": job["attempt"], "digest": job["digest"],
                  "purpose": accounts.VERIFICATION_PURPOSE}
        current = db.execute(text("SELECT 1 FROM verification_outbox WHERE id=:id AND attempt=:attempt"),
                             params).scalar()
        if not current:
            return
        if retry and job["attempt"] < MAX_ATTEMPTS:
            db.execute(text("UPDATE verification_outbox SET due=:due WHERE id=:id"),
                       {**params, "due": int(time()) + 10 * job["attempt"]})
        else:
            if accepted:
                target = db.execute(text("""SELECT rowid,account_id FROM account_tokens
                    WHERE digest=:digest AND purpose=:purpose"""), params).first()
                if target:
                    db.execute(text("""DELETE FROM account_tokens WHERE account_id=:owner
                        AND purpose=:purpose AND rowid<:row"""),
                        {**params, "owner": target.account_id, "row": target[0]})
            if rejected:
                db.execute(text("DELETE FROM account_tokens WHERE digest=:digest AND purpose=:purpose"), params)
            db.execute(text("DELETE FROM verification_outbox WHERE id=:id"), params)
    if retry:
        reason = "retry_" + reason if job["attempt"] < MAX_ATTEMPTS else "exhausted_" + reason
    record(reason, job["id"], status)


def process(job_id=None):
    job = None
    try:
        job = _claim(job_id)
        if not job:
            return
        try:
            accounts.send_verification(job["email"], job["code"], job["locale"], delivery_id=job["id"])
        except accounts.ResendDeliveryError as error:
            transient = error.status == 429 or (error.status is not None and error.status >= 500)
            transient = transient or error.status is None
            _complete(job, error.reason, error.status, retry=transient,
                      rejected=error.status in {400, 401, 403, 422, 429})
        except (OSError, ValueError, KeyError):
            _complete(job, "local_delivery_error", retry=True)
        else:
            _complete(job, "provider_accepted", accepted=True)
    except SQLAlchemyError:
        record("database_error", job["id"] if job else job_id or "-")


@asynccontextmanager
async def lifespan(_app):
    async def poll():
        while True:
            await anyio.to_thread.run_sync(process)
            await anyio.sleep(2)

    async with anyio.create_task_group() as group:
        group.start_soon(poll)
        try:
            yield
        finally:
            group.cancel_scope.cancel()
