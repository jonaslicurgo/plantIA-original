"""One photo identified without an account (/experimentar), with strict abuse and cost limits.

Off unless PLANET_TRIAL=1. Limits (environment, all optional):
  PLANET_TRIAL_DEVICE_LIMIT  identifications per device, signed cookie (default 1)
  PLANET_TRIAL_IP_DAILY_CAP  attempts per public address and day (default 3)
  PLANET_TRIAL_DAILY_CAP     attempts of the whole service per day (default 150)
  PLANET_TRIAL_TTL_HOURS     how long an unclaimed photo and result are kept (default 24)

The address is never stored by this module: only HMAC(random salt of the day, address), deleted
with the salt on the next day. An attempt counts as soon as it is about to reach the
identification service. Creating an account on the same device moves the plant into it (it is the
first identification of the month, not charged again). After the TTL the photo and the result are
erased; only the anonymous counters of the funnel (day, market, campaign) remain.
"""

from datetime import datetime, timedelta, timezone
import base64
import hashlib
import hmac
import io
import logging
import os
import secrets
import time
from pathlib import Path

from fastapi import HTTPException
from PIL import Image
from sqlalchemy import text

from plantia import accounts, commercial, markets, origin
from plantia.config import UPLOADS_DIR, get_gemini_model
from plantia.database import get_engine
from plantia.i18n import LANGUAGES, locale_for
from plantia.schemas.planta import IdentificacionGemini
from plantia.security import secure_cookie
from plantia.services import ai_meter
from plantia.services.gemini_service import GeminiService, GeminiUnavailable, PROMPT, calibrar_confianza, is_conclusive
from plantia.services.planta_service import PlantaService

PATH = "/experimentar"
COOKIE = "planet_trial"
COOKIE_AGE = 30 * 86400
SUMMARY_LENGTH = 240
TZ = timezone(timedelta(hours=-3))
log = logging.getLogger(__name__)


class LimitReached(Exception):
    pass


def _number(name, default):
    try:
        return max(0, int(os.getenv(name, "").strip() or default))
    except ValueError:
        return default


def device_limit():
    return _number("PLANET_TRIAL_DEVICE_LIMIT", 1)


def ip_daily_cap():
    return _number("PLANET_TRIAL_IP_DAILY_CAP", 3)


def daily_cap():
    return _number("PLANET_TRIAL_DAILY_CAP", 150)


def ttl_hours():
    return max(1, _number("PLANET_TRIAL_TTL_HOURS", 24))


def enabled():
    if os.getenv("PLANET_TRIAL", "").strip().lower() not in {"1", "true", "yes", "on"}:
        return False
    with get_engine().connect() as db:
        return commercial.benefits(commercial.rules(db), "free")["identify"]


def today():
    return datetime.now(TZ).date().isoformat()


def init():
    """Additive migration. Reverse: DROP TABLE trials; DROP TABLE trial_ip_daily; DROP TABLE trial_keys."""
    with get_engine().begin() as db:
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS trials (
            id INTEGER PRIMARY KEY, token TEXT NOT NULL DEFAULT '', day TEXT NOT NULL,
            created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, state TEXT NOT NULL,
            locale TEXT NOT NULL DEFAULT '', market TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '', medium TEXT NOT NULL DEFAULT '', campaign TEXT NOT NULL DEFAULT '',
            content TEXT NOT NULL DEFAULT '', ref TEXT NOT NULL DEFAULT '',
            payload TEXT NOT NULL DEFAULT '', image TEXT NOT NULL DEFAULT '', cache_key TEXT NOT NULL DEFAULT '',
            input_tokens INTEGER NOT NULL DEFAULT 0, output_tokens INTEGER NOT NULL DEFAULT 0,
            token_reported INTEGER NOT NULL DEFAULT 0, provider_calls INTEGER NOT NULL DEFAULT 0, model TEXT,
            account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL, claimed_at INTEGER)""")
        db.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_trials_day ON trials(day)")
        db.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_trials_token ON trials(token)")
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS trial_ip_daily (
            day TEXT NOT NULL, ip_hash TEXT NOT NULL, hits INTEGER NOT NULL, PRIMARY KEY(day,ip_hash))""")
        # name "device": permanent signing key of the cookie; name = a day: salt of that day.
        db.exec_driver_sql("CREATE TABLE IF NOT EXISTS trial_keys (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
    purge()


def _key(db, name):
    db.execute(text("INSERT OR IGNORE INTO trial_keys VALUES (:n,:v)"), {"n": name, "v": secrets.token_hex(32)})
    return db.execute(text("SELECT value FROM trial_keys WHERE name=:n"), {"n": name}).scalar_one().encode()


def _sign(value):
    with get_engine().begin() as db:
        key = _key(db, "device")
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()


def device(request):
    """(token, identifications used) from the signed cookie; ("", 0) when absent or forged."""
    parts = (request.cookies.get(COOKIE) or "").split(".")
    if len(parts) != 3 or not parts[1].isdigit() or len(parts[0]) > 64 or not parts[2].isascii():
        return "", 0
    if not hmac.compare_digest(_sign(f"{parts[0]}.{parts[1]}"), parts[2]):
        return "", 0
    return parts[0], int(parts[1])


def set_device(response, token, used):
    value = f"{token}.{used}"
    response.set_cookie(COOKIE, f"{value}.{_sign(value)}", max_age=COOKIE_AGE, httponly=True,
                        secure=secure_cookie(), samesite="lax")


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _ip_hash(db, day, ip):
    return hmac.new(_key(db, day), ip.encode(), hashlib.sha256).hexdigest()


def _address():
    """The visitor's public address, or "" when the proxy hid it (one shared value would block everyone)."""
    ip = accounts.CLIENT_IP.get() or ""
    return ip if accounts.public_address(ip) else ""


def _room(db, day, ip):
    used = db.execute(text("SELECT count(*) FROM trials WHERE day=:d"), {"d": day}).scalar_one()
    if used >= daily_cap():
        return False
    if not ip:
        return True
    hits = db.execute(text("SELECT hits FROM trial_ip_daily WHERE day=:d AND ip_hash=:h"),
                      {"d": day, "h": _ip_hash(db, day, ip)}).scalar() or 0
    return hits < ip_daily_cap()


def available(request):
    """True while this device, address and the service still have room for one more."""
    if device(request)[1] >= device_limit():
        return False
    with get_engine().begin() as db:
        return _room(db, today(), _address())


def _reserve(request, locale):
    """Count the attempt atomically before the identification service is called."""
    if device(request)[1] >= device_limit():
        raise LimitReached()
    day, ip, now = today(), _address(), int(time.time())
    found = origin.from_request(request) if origin.active(request) else {}
    with commercial.transaction() as db:
        db.execute(text("DELETE FROM trial_ip_daily WHERE day<>:d"), {"d": day})
        db.execute(text("DELETE FROM trial_keys WHERE name<>'device' AND name<>:d"), {"d": day})
        if not _room(db, day, ip):
            raise LimitReached()
        if ip:
            db.execute(text("""INSERT INTO trial_ip_daily VALUES (:d,:h,1)
                ON CONFLICT(day,ip_hash) DO UPDATE SET hits=hits+1"""), {"d": day, "h": _ip_hash(db, day, ip)})
        return db.execute(text("""INSERT INTO trials(day,created_at,expires_at,state,locale,market,
                source,medium,campaign,content,ref)
            VALUES (:day,:now,:expires,'running',:locale,:market,:source,:medium,:campaign,:content,:ref)"""),
            {"day": day, "now": now, "expires": now + ttl_hours() * 3600, "locale": locale,
             "market": markets.for_request(request), **origin.columns(found)}).lastrowid


def _finish(record, state, usage, **fields):
    values = {"state": state, "id": record, "input_tokens": usage[0], "output_tokens": usage[1],
              "token_reported": int(usage[2]), "provider_calls": usage[3], "model": usage[4],
              "token": "", "payload": "", "image": "", "cache_key": "", **fields}
    with get_engine().begin() as db:
        db.execute(text("""UPDATE trials SET state=:state,input_tokens=:input_tokens,output_tokens=:output_tokens,
            token_reported=:token_reported,provider_calls=:provider_calls,model=:model,token=:token,
            payload=:payload,image=:image,cache_key=:cache_key WHERE id=:id"""), values)


def identify(request, content, mime_type):
    """Run one anonymous identification. Returns the device token that owns the result."""
    purge()
    locale = locale_for(request)
    prepared, actual_type = GeminiService.preparar_imagen(content, mime_type)
    try:
        model = get_gemini_model()
    except ValueError as exc:
        raise GeminiUnavailable("Invalid server model configuration") from exc
    token = device(request)[0] or secrets.token_urlsafe(24)
    record = _reserve(request, locale)
    state = "failed"
    with ai_meter.collect() as usage:
        try:
            result = calibrar_confianza(
                GeminiService.identificar(prepared, actual_type, LANGUAGES[locale][1], already_prepared=True))
            if not is_conclusive(result):
                state = "inconclusive"
                raise HTTPException(422, "botany.inconclusive")
            path = PlantaService.guardar_imagen(prepared, PlantaService.extension_desde_mime(actual_type))
        except BaseException:
            _finish(record, state, usage)
            raise
    # Same key as a signed-in identification, completed with the account id when claimed.
    context = f"\0{locale}\0{model}\0{actual_type}\0{PROMPT}\0"
    _finish(record, "done", usage, token=_digest(token), payload=result.model_dump_json(),
            image=Path(path).name, cache_key=context + hashlib.sha256(prepared).hexdigest())
    return token


def summary(description):
    """Short text only: the complete care stays behind the free account."""
    value = " ".join((description or "").split())
    if len(value) <= SUMMARY_LENGTH:
        return value
    cut = value[:SUMMARY_LENGTH]
    end = max(cut.rfind(mark) for mark in (". ", "! ", "? ", "。", "।"))
    if end >= 80:
        return cut[:end + 1]
    return cut.rsplit(" ", 1)[0] + "…"


def _thumbnail(name):
    try:
        with Image.open(UPLOADS_DIR / Path(name).name) as image:
            image = image.convert("RGB")
            image.thumbnail((480, 480))
            buffer = io.BytesIO()
            image.save(buffer, "JPEG", quality=80)
        return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()
    except OSError:
        return ""


def result(token):
    """What the visitor without an account may see of an unclaimed, unexpired result."""
    if not token:
        return None
    with get_engine().connect() as db:
        row = db.execute(text("""SELECT payload,image FROM trials WHERE token=:t AND state='done'
            AND account_id IS NULL AND image<>'' AND expires_at>:now ORDER BY id DESC LIMIT 1"""),
            {"t": _digest(token), "now": int(time.time())}).mappings().first()
    if not row:
        return None
    data = IdentificacionGemini.model_validate_json(row["payload"])
    return {"common_name": data.nombre_comun, "scientific_name": data.nombre_cientifico,
            "summary": summary(data.descripcion), "image": _thumbnail(row["image"])}


def claim(request, owner):
    """Move this device's trial plant into a newly created account. Never raises into a sign-up."""
    try:
        token = device(request)[0]
        if not token or not owner:
            return False
        now = int(time.time())
        with commercial.transaction() as db:
            row = db.execute(text("""SELECT * FROM trials WHERE token=:t AND state='done' AND account_id IS NULL
                AND image<>'' AND expires_at>:now ORDER BY id DESC LIMIT 1"""),
                {"t": _digest(token), "now": now}).mappings().first()
            if not row:
                return False
            db.execute(text("UPDATE trials SET account_id=:o, claimed_at=:now WHERE id=:id"),
                       {"o": owner, "now": now, "id": row["id"]})
        path = UPLOADS_DIR / Path(row["image"]).name
        try:
            if not path.is_file():
                raise FileNotFoundError(path.name)
            key = hashlib.sha256(f"{owner}{row['cache_key']}".encode()).hexdigest()
            PlantaService.crear_desde_identificacion(
                IdentificacionGemini.model_validate_json(row["payload"]), str(path), owner, key)
        except Exception:
            with get_engine().begin() as db:
                db.execute(text("UPDATE trials SET account_id=NULL, claimed_at=NULL WHERE id=:id"), {"id": row["id"]})
            raise
        with commercial.transaction() as db:
            config = commercial.rules(db)
            cost = config.request_micro_brl * row["provider_calls"] + (
                row["input_tokens"] * config.input_per_million_micro_brl
                + row["output_tokens"] * config.output_per_million_micro_brl) // 1_000_000
            db.execute(text("""INSERT INTO ai_meter(account_id,feature,created_at,state,input_tokens,output_tokens,
                    token_reported,estimated_cost,provider_calls,model)
                VALUES (:o,'identify',:now,'success',:i,:u,:r,:c,:calls,:model)"""),
                {"o": owner, "now": now, "i": row["input_tokens"], "u": row["output_tokens"],
                 "r": row["token_reported"], "c": cost, "calls": row["provider_calls"], "model": row["model"]})
            # The file now belongs to the plant; the trial keeps only the anonymous counters.
            db.execute(text("UPDATE trials SET token='', payload='', image='', cache_key='' WHERE id=:id"),
                       {"id": row["id"]})
        return True
    except Exception:  # noqa: BLE001 - an account is created whether or not the trial can be moved
        log.warning("PLANET-IA trial claim failed")
        return False


def purge(now=None):
    """Erase the photo and result of expired trials that no account claimed."""
    now = int(now or time.time())
    try:
        with commercial.transaction() as db:
            rows = db.execute(text("""SELECT id,image FROM trials
                WHERE expires_at<=:now AND (image<>'' OR token<>'')"""), {"now": now}).mappings().all()
            for row in rows:
                name = Path(row["image"]).name
                if name:
                    # A claim interrupted halfway may already have given the file to a plant.
                    used = db.execute(text("""SELECT 1 FROM plantas
                        WHERE substr(image_path,-length(:n))=:n LIMIT 1"""), {"n": name}).first()
                    if not used:
                        (UPLOADS_DIR / name).unlink(missing_ok=True)
                db.execute(text("UPDATE trials SET token='', payload='', image='', cache_key='' WHERE id=:id"),
                           {"id": row["id"]})
        return len(rows)
    except Exception:  # noqa: BLE001 - retried on the next pass
        log.warning("PLANET-IA trial cleanup failed")
        return 0
