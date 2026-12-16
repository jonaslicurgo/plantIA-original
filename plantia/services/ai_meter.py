"""Atomic monthly quotas and Gemini usage accounting."""

import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from time import time

from fastapi import HTTPException
from sqlalchemy import text

from plantia.commercial import AI_RESERVATION_AGE, active_plan, add_credits, allowance, benefits, rules, tier, transaction
from plantia import accounts
from plantia.database import get_engine

_active = ContextVar("planet_ai_usage", default=None)


def _authorize(db, owner, feature, config):
    if not benefits(config, tier(active_plan(db, owner)))[feature]:
        raise HTTPException(403, "commercial.disabled")


def check_access(owner, feature):
    with get_engine().connect() as db:
        _authorize(db, owner, feature, rules(db))


def available_features(owner):
    with get_engine().connect() as db:
        return benefits(rules(db), tier(active_plan(db, owner)))


def provider_attempt(model):
    entry = _active.get()
    if entry is not None:
        entry[3] += 1
        entry[4] = model
        with get_engine().begin() as db:
            db.execute(text("UPDATE ai_meter SET provider_calls=:calls, model=:model WHERE id=:record"),
                       {"calls": entry[3], "model": model, "record": entry[5]})


def capture(response):
    entry = _active.get()
    metadata = getattr(response, "usage_metadata", None)
    if entry is None or metadata is None:
        return
    get = lambda key: getattr(metadata, key, None)
    values = [get("prompt_token_count"), get("candidates_token_count"), get("thoughts_token_count")]
    if any(isinstance(v, int) and v >= 0 for v in values):
        entry[2] = True
        for idx, value in enumerate(values):
            if isinstance(value, int) and value >= 0:
                entry[min(idx, 1)] += value


def recover_reservations(db, owner):
    credits = db.execute(text("""UPDATE ai_meter SET state='technical_failure', error_code='abandoned_reservation'
        WHERE account_id=:owner AND state='running' AND created_at<=:cutoff
        RETURNING credit_reserved"""), {"owner": owner, "cutoff": int(time()) - AI_RESERVATION_AGE}).scalars().all()
    if any(credits):
        add_credits(db, owner, sum(credits))


def _unverified_free_guard(db, owner):
    """Many unconfirmed free accounts from one address share a small daily pool,
    and all of them share an hourly ceiling. A confirmed email lifts both."""
    if not accounts.verification_required() or active_plan(db, owner) != "free":
        return
    if db.execute(text("SELECT email_verified FROM accounts WHERE id=:id"), {"id": owner}).scalar():
        return
    ip = accounts.CLIENT_IP.get()
    per_address = (not accounts.public_address(ip)
                   or accounts.hit_window(db, f"free-unverified:{ip}", accounts.UNVERIFIED_AI_PER_IP_DAY, 86400))
    if not (per_address
            and accounts.hit_window(db, "free-unverified:service", accounts.UNVERIFIED_AI_SERVICE_HOUR, 3600)):
        raise HTTPException(403, "commercial.verify_to_continue")


UNCOUNTED_IDENTIFICATIONS_PER_DAY = 10


def uncounted(feature, state):
    """An identification without a safe result (the only rejection inside it) never uses the allowance."""
    return feature == "identify" and state == "failed"


def failure_code(exc):
    """A short, non-personal diagnosis: the underlying error class and provider status, never its message."""
    cause = exc.__cause__ or exc
    status = getattr(cause, "code", None) or getattr(cause, "status_code", None)
    name = re.sub(r"[^A-Za-z0-9_]", "", type(cause).__name__)[:40] or "Exception"
    return f"{name}:{status}" if isinstance(status, int) else name


def global_hourly():
    """Teto global de consultas de IA por hora (proteção de custo). Ajustável no Railway (PLANET_AI_GLOBAL_HOURLY)."""
    try:
        return max(1, int(os.getenv("PLANET_AI_GLOBAL_HOURLY", "120")))
    except ValueError:
        return 120


@contextmanager
def measure(owner, feature):
    charged_credit = False
    with transaction() as db:
        config = rules(db)
        _authorize(db, owner, feature, config)
        recover_reservations(db, owner)
        usage = allowance(db, owner)
        if usage["limit"] is None:
            running = db.execute(text("""SELECT 1 FROM ai_meter WHERE account_id=:owner
                AND state='running' AND created_at>:since LIMIT 1"""),
                {"owner": owner, "since": int(time()) - 120}).first()
            if running:
                raise HTTPException(429, "commercial.concurrent")
        elif not usage["remaining"]:
            raise HTTPException(429, "commercial.quota")
        elif usage["used"] >= usage["limit"]:
            # Let monthly reservations settle before charging the credit ledger.
            pending = db.execute(text("""SELECT 1 FROM ai_meter WHERE account_id=:owner
                AND state='running' AND created_at>:since LIMIT 1"""),
                {"owner": owner, "since": int(time()) - 120}).first()
            if pending:
                raise HTTPException(429, "commercial.concurrent")
            add_credits(db, owner, -1)
            charged_credit = True
        _unverified_free_guard(db, owner)
        if feature == "identify" and db.execute(text("""SELECT count(*) FROM ai_meter WHERE account_id=:owner
                AND feature='identify' AND state='failed' AND created_at>:since"""),
                {"owner": owner, "since": int(time()) - 86400}).scalar_one() >= UNCOUNTED_IDENTIFICATIONS_PER_DAY:
            # Inconclusive photos are free of charge, so they have their own daily ceiling.
            raise HTTPException(429, "commercial.inconclusive_limit")
        # The shared hourly ceiling counts only calls that pass every check above, so accounts
        # without allowance cannot exhaust it for paying customers (auditoria 16/12, IA A1).
        if not accounts.hit_window(db, "ai:global", global_hourly(), 3600):
            raise HTTPException(429, "Too many requests")
        record = db.execute(text("""INSERT INTO ai_meter(account_id,feature,created_at,state,credit_reserved)
            VALUES (:owner,:feature,:now,'running',:credit)"""),
            {"owner": owner, "feature": feature, "now": int(time()), "credit": int(charged_credit)}).lastrowid
    entry = [0, 0, False, 0, None, record]
    token = _active.set(entry)
    state, error = "success", None
    try:
        yield
    except Exception as exc:
        state, error = "technical_failure", failure_code(exc)
        if isinstance(exc, HTTPException) and exc.status_code < 500:
            detail = exc.detail if isinstance(exc.detail, str) and re.fullmatch(r"[a-z_.]{1,48}", exc.detail) else ""
            state, error = "failed", detail or "request_or_result_rejected"
        raise
    finally:
        _active.reset(token)
        cost = config.request_micro_brl * entry[3] + (
            entry[0] * config.input_per_million_micro_brl + entry[1] * config.output_per_million_micro_brl
        ) // 1_000_000
        with transaction() as db:
            result = db.execute(text("""UPDATE ai_meter SET state=:state,input_tokens=:inp,
                output_tokens=:out,token_reported=:reported,estimated_cost=:cost,error_code=:error,provider_calls=:calls,model=:model WHERE id=:record AND state='running'"""),
                       dict(state=state, inp=entry[0], out=entry[1], reported=int(entry[2]), cost=cost,
                            error=error, calls=entry[3], model=entry[4], record=record))
            if result.rowcount and charged_credit and (state == "technical_failure" or uncounted(feature, state)):
                add_credits(db, owner, 1)
