"""SQLite account, session and one-time password recovery storage."""

from contextlib import closing
import hashlib
import hmac
import ipaddress
from html import escape
from http.client import HTTPException, HTTPSConnection
import json
import logging
from pathlib import Path
import os
import secrets
import socket
import ssl
import time
from contextvars import ContextVar
from threading import BoundedSemaphore

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from plantia.config import UPLOADS_DIR
from plantia.database import get_engine
from plantia.i18n import catalog

HASHER = PasswordHasher()
HASH_SLOTS = BoundedSemaphore(4)
DUMMY_HASH = HASHER.hash(secrets.token_urlsafe())
SESSION_AGE = 7 * 86400
VERIFICATION_AGE = 15 * 60
VERIFICATION_PURPOSE = "verify6"


def initialize_accounts():
    with get_engine().begin() as db:
        db.execute(text("""CREATE TABLE IF NOT EXISTS accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL)"""))
        db.execute(text("""CREATE TABLE IF NOT EXISTS account_tokens (
            digest TEXT PRIMARY KEY, account_id INTEGER NOT NULL,
            purpose TEXT NOT NULL, expires INTEGER NOT NULL)"""))
        if "email_verified" not in {row[1] for row in db.exec_driver_sql("PRAGMA table_info(accounts)")}:
            db.exec_driver_sql("ALTER TABLE accounts ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0")
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS botanical_source_cache (
            key TEXT PRIMARY KEY, payload TEXT NOT NULL, expires INTEGER NOT NULL)""")
        db.exec_driver_sql("CREATE INDEX IF NOT EXISTS botanical_cache_expiry ON botanical_source_cache(expires)")
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS botanical_favorites (
            account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            species_id TEXT NOT NULL, PRIMARY KEY(account_id, species_id))""")
        db.exec_driver_sql("CREATE TABLE IF NOT EXISTS account_photo_cleanup (name TEXT PRIMARY KEY)")
        db.execute(text("CREATE INDEX IF NOT EXISTS ix_tokens_account ON account_tokens(account_id)"))
        from plantia.google_login import initialize
        initialize(db)
        db.execute(text("""CREATE TABLE IF NOT EXISTS rate_windows (
            bucket TEXT PRIMARY KEY, window INTEGER NOT NULL, hits INTEGER NOT NULL, expires_at INTEGER NOT NULL DEFAULT 0)"""))
        if "expires_at" not in {row[1] for row in db.exec_driver_sql("PRAGMA table_info(rate_windows)")}:
            db.exec_driver_sql("ALTER TABLE rate_windows ADD COLUMN expires_at INTEGER NOT NULL DEFAULT 0")
            db.execute(text("UPDATE rate_windows SET expires_at=:expiry"), {"expiry": int(time.time()) + 3600})


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _password_hash(password):
    with HASH_SLOTS:
        return HASHER.hash(password)


def register(email, password):
    password_hash = _password_hash(password)
    try:
        with get_engine().begin() as db:
            db.execute(text("INSERT INTO accounts(email,password) VALUES (:email,:password)"),
                       {"email": email, "password": password_hash})
    except IntegrityError:
        return False
    return True


def _issue(db, account_id, purpose, age):
    token = secrets.token_urlsafe(32)
    db.execute(text("INSERT INTO account_tokens VALUES (:digest,:account,:purpose,:expires)"),
               {"digest": digest(token), "account": account_id, "purpose": purpose, "expires": int(time.time()) + age})
    return token


def login(email, password):
    with get_engine().connect() as db:
        row = db.execute(text("SELECT id,password FROM accounts WHERE email=:email AND suspended=0"), {"email": email}).first()
    try:
        with HASH_SLOTS:
            HASHER.verify(row.password if row else DUMMY_HASH, password)
    except VerifyMismatchError:
        return None
    if not row:
        return None
    # Recheck after hashing so a concurrent password reset cannot issue a stale session.
    with get_engine().begin() as db:
        db.exec_driver_sql("BEGIN IMMEDIATE")
        current = db.execute(text("SELECT password FROM accounts WHERE id=:id AND suspended=0"), {"id": row.id}).scalar()
        if current == row.password:
            db.execute(text("DELETE FROM account_tokens WHERE expires<=:now"), {"now": int(time.time())})
            return _issue(db, row.id, "session", SESSION_AGE)
    return None


def account_for(token, purpose="session"):
    if not token or len(token) != 43:
        return None
    with get_engine().connect() as db:
        return db.execute(text("""SELECT account_id FROM account_tokens
            WHERE digest=:digest AND expires>:now AND purpose=:purpose AND account_id IN (SELECT id FROM accounts WHERE suspended=0)"""),
            {"digest": digest(token), "now": int(time.time()), "purpose": purpose}).scalar()


def logout(token):
    if token:
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM account_tokens WHERE digest=:digest AND purpose='session'"),
                       {"digest": digest(token)})


def _issue_email_code(db, account, purpose):
    now = int(time.time())
    params = {"id": account, "purpose": purpose, "now": now}
    db.execute(text("DELETE FROM account_tokens WHERE account_id=:id AND purpose=:purpose AND expires<=:now"), params)
    # A failed resend must not invalidate a code the mailbox already received.
    available = db.execute(text("SELECT count(*) FROM account_tokens WHERE account_id=:id AND purpose=:purpose"), params).scalar_one()
    return _issue(db, account, purpose, 1800) if available < 5 else None


def _verification_digest(email, token, password_hash):
    return hmac.new(password_hash.encode(), f"verify6:{email}:{token}".encode(), hashlib.sha256).hexdigest()


def _email_code_digest(db, token, purpose, email):
    if purpose != VERIFICATION_PURPOSE:
        return digest(token)
    password_hash = db.execute(text("SELECT password FROM accounts WHERE email=:email"), {"email": email}).scalar()
    return _verification_digest(email, token, password_hash) if password_hash else None


def finish_email_code(token, purpose, *, email=None):
    with get_engine().begin() as db:
        db.exec_driver_sql("BEGIN IMMEDIATE")
        target = db.execute(text("SELECT rowid,account_id FROM account_tokens WHERE digest=:digest AND purpose=:purpose"),
                             {"digest": _email_code_digest(db, token, purpose, email), "purpose": purpose}).first()
        if target:
            db.execute(text("DELETE FROM account_tokens WHERE account_id=:id AND purpose=:purpose AND rowid<:row"),
                       {"id": target.account_id, "purpose": purpose, "row": target[0]})


def discard_rejected_code(token, purpose, *, email=None):
    with get_engine().begin() as db:
        db.execute(text("DELETE FROM account_tokens WHERE digest=:digest AND purpose=:purpose"),
                   {"digest": _email_code_digest(db, token, purpose, email), "purpose": purpose})


def issue_recovery(email):
    with get_engine().begin() as db:
        db.exec_driver_sql("BEGIN IMMEDIATE")
        account = db.execute(text("SELECT id FROM accounts WHERE email=:email"), {"email": email}).scalar()
        if account:
            return _issue_email_code(db, account, "reset")
    return None


def reset_password(token, password):
    if len(token) != 43:
        return False
    with get_engine().connect() as db:
        account = db.execute(text("""SELECT account_id FROM account_tokens
            WHERE digest=:digest AND purpose='reset' AND expires>:now"""),
            {"digest": digest(token), "now": int(time.time())}).scalar()
    if not account:
        return False
    password_hash = _password_hash(password)
    with get_engine().begin() as db:
        result = db.execute(text("""DELETE FROM account_tokens WHERE digest=:digest
            AND purpose='reset' AND expires>:now"""), {"digest": digest(token), "now": int(time.time())})
        if result.rowcount != 1:
            return False
        db.execute(text("UPDATE accounts SET password=:password WHERE id=:id"), {"password": password_hash, "id": account})
        db.execute(text("DELETE FROM account_tokens WHERE account_id=:id"), {"id": account})
    return True


def change_password(account_id, current, new, keep_token):
    """Replace a known password; every other session and pending code ends."""
    with get_engine().connect() as db:
        stored = db.execute(text("SELECT password FROM accounts WHERE id=:id AND suspended=0"),
                            {"id": account_id}).scalar()
    try:
        with HASH_SLOTS:
            HASHER.verify(stored or DUMMY_HASH, current)
    except VerifyMismatchError:
        return False
    if not stored:
        return False
    password_hash = _password_hash(new)
    with get_engine().begin() as db:
        db.exec_driver_sql("BEGIN IMMEDIATE")
        changed = db.execute(text("UPDATE accounts SET password=:new WHERE id=:id AND password=:old"),
                             {"new": password_hash, "id": account_id, "old": stored}).rowcount
        if changed:
            db.execute(text("DELETE FROM account_tokens WHERE account_id=:id AND digest<>:keep"),
                       {"id": account_id, "keep": digest(keep_token or "")})
    return bool(changed)


def verification_required():
    return os.getenv("PLANET_REQUIRE_VERIFIED_EMAIL") == "1"


def verified(account_id):
    with get_engine().connect() as db:
        return bool(db.execute(text("SELECT email_verified FROM accounts WHERE id=:id"), {"id": account_id}).scalar())


def issue_verification(email):
    now = int(time.time())
    with get_engine().begin() as db:
        db.exec_driver_sql("BEGIN IMMEDIATE")
        account = db.execute(text("""SELECT id,password FROM accounts
            WHERE email=:email AND suspended=0 AND email_verified=0"""), {"email": email}).first()
        if not account:
            return None
        params = {"id": account.id, "purpose": VERIFICATION_PURPOSE, "now": now}
        db.execute(text("DELETE FROM account_tokens WHERE account_id=:id AND purpose=:purpose AND expires<=:now"), params)
        count = db.execute(text("SELECT count(*) FROM account_tokens WHERE account_id=:id AND purpose=:purpose"), params).scalar_one()
        if count >= 5:
            return None
        for _ in range(5):
            code = f"{secrets.randbelow(1_000_000):06d}"
            result = db.execute(text("""INSERT OR IGNORE INTO account_tokens VALUES (:digest,:id,:purpose,:expires)"""),
                                {**params, "digest": _verification_digest(email, code, account.password),
                                 "expires": now + VERIFICATION_AGE})
            if result.rowcount == 1:
                return code
    return None


def verify_email(token, password, *, email=None, issue_session=False):
    numeric = len(token) == 6 and token.isascii() and token.isdigit()
    if not numeric and len(token) != 43:
        return False
    purpose = VERIFICATION_PURPOSE if numeric else "verify"
    with get_engine().connect() as db:
        params = {"digest": _email_code_digest(db, token, purpose, email), "now": int(time.time()), "purpose": purpose}
        row = db.execute(text("""SELECT a.password,t.expires FROM account_tokens t JOIN accounts a ON a.id=t.account_id
            WHERE t.digest=:digest AND t.purpose=:purpose AND a.suspended=0 AND a.email_verified=0"""), params).first()
    logger = logging.getLogger(__name__)
    if not row:
        logger.info("PLANET-IA verification rejected reason=code_or_account_mismatch")
        return False
    if row.expires <= params["now"]:
        logger.info("PLANET-IA verification rejected reason=expired")
        return False
    try:
        with HASH_SLOTS:
            HASHER.verify(row.password, password)
    except VerifyMismatchError:
        logger.info("PLANET-IA verification rejected reason=password_mismatch")
        return False
    with get_engine().begin() as db:
        account = db.execute(text("""DELETE FROM account_tokens WHERE digest=:digest AND purpose=:purpose
            AND expires>:now AND account_id IN (SELECT id FROM accounts WHERE suspended=0 AND email_verified=0 AND password=:password)
            RETURNING account_id"""), {**params, "now": int(time.time()), "password": row.password}).scalar()
        if not account:
            return False
        db.execute(text("UPDATE accounts SET email_verified=1 WHERE id=:id"), {"id": account})
        # Sessions that predate proof of mailbox ownership must never acquire its privileges.
        db.execute(text("DELETE FROM account_tokens WHERE account_id=:id AND purpose IN ('session','verify','verify6')"), {"id": account})
        if issue_session:
            return _issue(db, account, "session", SESSION_AGE)
    return True


class AccountDeletionBlocked(Exception):
    pass


GOOGLE_REAUTH_AGE = 10 * 60
GOOGLE_REAUTH_PURPOSE = "google_reauth"


def mark_google_reauthentication(db, account_id, session_token):
    db.execute(text("INSERT OR REPLACE INTO account_tokens VALUES (:digest,:account,:purpose,:expires)"),
               {"digest": digest("google-reauth:" + session_token), "account": account_id,
                "purpose": GOOGLE_REAUTH_PURPOSE, "expires": int(time.time()) + GOOGLE_REAUTH_AGE})


def recent_google_reauthentication(db, owner, session_token):
    """True when this very session came from a Google sign-in in the last minutes."""
    if not session_token:
        return False
    return db.execute(text("""SELECT 1 FROM account_tokens t JOIN google_identities g ON g.account_id=t.account_id
        WHERE t.digest=:digest AND t.account_id=:id AND t.purpose=:purpose AND t.expires>:now"""),
        {"digest": digest("google-reauth:" + session_token), "id": owner, "purpose": GOOGLE_REAUTH_PURPOSE,
         "now": int(time.time())}).first() is not None


def delete_account(owner, password, *, session_token=None):
    with get_engine().connect() as db:
        old_hash = db.execute(text("SELECT password FROM accounts WHERE id=:id AND suspended=0"), {"id": owner}).scalar()
        google_ok = bool(old_hash) and recent_google_reauthentication(db, owner, session_token)
    if not google_ok:
        try:
            with HASH_SLOTS:
                HASHER.verify(old_hash or DUMMY_HASH, password)
        except VerifyMismatchError:
            return False
    with get_engine().begin() as db:
        db.exec_driver_sql("BEGIN IMMEDIATE")
        params = {"id": owner, "now": int(time.time())}
        account = db.execute(text("""SELECT password,commercial_role FROM accounts
            WHERE id=:id AND suspended=0"""), params).first()
        if not account or account.password != old_hash:
            return False
        if account.commercial_role != "member" or db.execute(text("""SELECT 1 FROM billing_customers WHERE account_id=:id
                UNION ALL SELECT 1 FROM subscriptions WHERE account_id=:id
                UNION ALL SELECT 1 FROM checkout_pending WHERE account_id=:id AND expires>:now"""), params).first():
            raise AccountDeletionBlocked
        for path in db.execute(text("SELECT image_path FROM plantas WHERE owner_id=:id"), params).scalars():
            name = Path(path).name
            if name and name not in {".", ".."}:
                db.execute(text("INSERT OR IGNORE INTO account_photo_cleanup VALUES (:name)"), {"name": name})
        for table in ("plantas", "health_ai_usage"):
            db.exec_driver_sql(f"DELETE FROM {table} WHERE owner_id=?", (owner,))
        for table in ("account_tokens", "checkout_pending", "ai_meter"):
            db.exec_driver_sql(f"DELETE FROM {table} WHERE account_id=?", (owner,))
        db.execute(text("UPDATE billing_events SET account_id=NULL WHERE account_id=:id"), params)
        db.execute(text("DELETE FROM commercial_audit WHERE target=:target AND action IN ('account.edit','credits.grant')"), {"target": str(owner)})
        db.execute(text("DELETE FROM accounts WHERE id=:id"), params)
    clean_deleted_photos()
    return True


def clean_deleted_photos():
    with get_engine().begin() as db:
        db.exec_driver_sql("BEGIN IMMEDIATE")
        names = db.execute(text("SELECT name FROM account_photo_cleanup")).scalars().all()
        for name in names:
            try:
                referenced = db.execute(text("""SELECT 1 FROM plantas
                    WHERE image_path=:name OR substr(image_path,-length(:name)-1)='/'||:name LIMIT 1"""),
                    {"name": name}).first()
                if referenced:
                    continue
                (UPLOADS_DIR / name).unlink(missing_ok=True)
                db.execute(text("DELETE FROM account_photo_cleanup WHERE name=:name"), {"name": name})
            except OSError:
                logging.getLogger(__name__).warning("PLANET-IA pending photo cleanup")


class ResendDeliveryError(OSError):
    def __init__(self, reason, status=None):
        super().__init__(reason)
        self.reason = reason
        self.status = status


def _resend_rejection(response):
    status = response.status
    reason = {
        400: "invalid_request", 401: "authentication", 403: "forbidden",
        422: "invalid_request", 429: "rate_or_quota_limit",
    }.get(status, "provider_unavailable" if status >= 500 else "unexpected_status")
    if 300 <= status < 400:
        reason = "redirect_rejected"
    if status == 403:
        try:
            payload = json.loads(response.read(8192))
        except (OSError, HTTPException, TypeError, ValueError):
            payload = None
        if isinstance(payload, dict):
            message = payload.get("message")
            message = message.lower() if isinstance(message, str) else ""
            name = payload.get("name")
            if "only send testing emails to your own email address" in message:
                reason = "test_sender_recipient_restricted"
            elif "domain is not verified" in message or name == "not_verified":
                reason = "sender_domain_unverified"
            elif name in ("invalid_api_key", "missing_api_key", "restricted_api_key"):
                reason = "authentication_or_key_scope"
    return ResendDeliveryError(reason, status)


def email_delivery_configured():
    return all(os.getenv(key, "").strip() for key in (
        "PLANET_PUBLIC_ORIGIN", "PLANET_RESEND_API_KEY", "PLANET_RESEND_FROM",
    ))


ACCOUNT_NOTICE_PER_EMAIL_HOUR = 1
ACCOUNT_NOTICE_PER_EMAIL_DAY = 3
ACCOUNT_NOTICE_SERVICE_HOUR = 200


def reserve_account_notice(email):
    """Whether to email "you already have an account" for a repeated sign-up.
    Never for suspended accounts or without a provider; limited per address and
    for the whole service, so the form cannot be used to flood a mailbox."""
    if not email_delivery_configured():
        return False
    with get_engine().begin() as db:
        db.exec_driver_sql("BEGIN IMMEDIATE")
        if not db.execute(text("SELECT 1 FROM accounts WHERE email=:email AND suspended=0"),
                          {"email": email}).first():
            return False
        key = digest(email)
        return (hit_window(db, "account-notice:service", ACCOUNT_NOTICE_SERVICE_HOUR, 3600)
                and hit_window(db, f"account-notice-hour:{key}", ACCOUNT_NOTICE_PER_EMAIL_HOUR, 3600)
                and hit_window(db, f"account-notice-day:{key}", ACCOUNT_NOTICE_PER_EMAIL_DAY, 86400))


def send_account_notice(email, locale):
    """Tells the mailbox owner that the address already has an account. No code, no link that acts."""
    strings = catalog(locale)
    origin = os.environ["PLANET_PUBLIC_ORIGIN"].strip().rstrip("/")
    login, recover = origin + "/conta/entrar", origin + "/conta/recuperar"
    body = strings["auth.exists_body"].format(login=login, recover=recover)
    paragraphs = "".join(f"<p>{escape(part)}</p>" for part in body.split("\n\n"))
    direction = "rtl" if locale == "ar" else "ltr"
    html = f"""<div lang="{escape(locale)}" dir="{direction}" style="background:#edf5ef;padding:24px;font-family:Arial,sans-serif;color:#173c2c">
      <div style="max-width:520px;margin:auto;background:#fff;padding:24px;border:1px solid #c8dbce;border-radius:12px">
        <strong>PLANET-IA</strong>{paragraphs}
      </div>
    </div>"""
    send_email(email, f"PLANET-IA · {strings['auth.exists_subject']}", body, html=html,
               idempotency_key="planet-account-notice-" + secrets.token_urlsafe(24))


def send_recovery(email, token, locale):
    _send_code(email, token, locale, "Reset password", "Recovery code", "redefinir")


def send_verification(email, token, locale, *, delivery_id=None):
    strings = catalog(locale)
    url = os.environ["PLANET_PUBLIC_ORIGIN"].strip().rstrip("/") + "/conta/verificar"
    title = strings["privacy.verify"]
    instructions = strings["privacy.numeric_code"]
    text_body = f"{title}\n\n{token}\n{instructions}\n\n{url}"
    direction = "rtl" if locale == "ar" else "ltr"
    html = f"""<div lang="{escape(locale)}" dir="{direction}" style="background:#edf5ef;padding:24px;font-family:Arial,sans-serif;color:#173c2c">
      <div style="max-width:520px;margin:auto;background:#fff;padding:24px;border:1px solid #c8dbce;border-radius:12px">
        <strong>PLANET-IA</strong><h1 style="font-size:24px">{escape(title)}</h1>
        <p dir="ltr" style="font-size:32px;letter-spacing:.25em;font-weight:bold;background:#edf5ef;padding:12px">{escape(token)}</p>
        <p>{escape(instructions)}</p>
        <a href="{escape(url, quote=True)}" style="color:#176339;font-weight:bold">{escape(title)}</a>
      </div>
    </div>"""
    key = "planet-verification-" + (delivery_id or secrets.token_urlsafe(24))
    try:
        send_email(email, f"PLANET-IA · {title}", text_body, html=html, idempotency_key=key)
    except ResendDeliveryError as error:
        if delivery_id or error.reason not in {"connection_timeout", "connection_failure", "invalid_response"}:
            raise
        # A lost response may follow acceptance. Retry the same message under the same key.
        send_email(email, f"PLANET-IA · {title}", text_body, html=html, idempotency_key=key)


def _send_code(email, token, locale, subject, code, page):
    strings = catalog(locale)
    send_email(email, f"PLANET-IA · {strings[subject]}",
               f"{os.environ['PLANET_PUBLIC_ORIGIN'].strip().rstrip('/')}/conta/{page}\n\n{strings[code]}\n{token}")


def _reply_to():
    """Respostas dos clientes vão para o contato oficial definido no painel."""
    try:
        from plantia.support import contact_email
        return contact_email()
    except Exception:
        return None


def send_email(email, subject, body, idempotency_key=None, *, html=None):
    payload = {"from": os.environ["PLANET_RESEND_FROM"].strip(), "to": [email], "subject": subject, "text": body}
    reply_to = _reply_to()
    if reply_to and reply_to != email:
        payload["reply_to"] = reply_to
    if html:
        payload["html"] = html
    headers = {
        "Authorization": "Bearer " + os.environ["PLANET_RESEND_API_KEY"].strip(),
        "Content-Type": "application/json",
        "User-Agent": "PLANET-IA/1.0",
    }
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    # Use system TLS verification and never follow redirects with the key or code.
    try:
        with closing(HTTPSConnection("api.resend.com", timeout=10)) as connection:
            connection.request("POST", "/emails", body=json.dumps(payload).encode("utf-8"), headers=headers)
            with closing(connection.getresponse()) as response:
                if not 200 <= response.status < 300:
                    raise _resend_rejection(response)
    except ResendDeliveryError:
        raise
    except TimeoutError:
        raise ResendDeliveryError("connection_timeout") from None
    except socket.gaierror:
        raise ResendDeliveryError("dns_failure") from None
    except ssl.SSLError:
        raise ResendDeliveryError("tls_failure") from None
    except HTTPException:
        raise ResendDeliveryError("invalid_response") from None
    except OSError:
        raise ResendDeliveryError("connection_failure") from None


def hit_window(db, bucket, limit, seconds):
    """Count one hit in the current fixed window, inside the caller's transaction."""
    now = int(time.time())
    window = now // seconds
    count = db.execute(text("""INSERT INTO rate_windows(bucket,window,hits,expires_at) VALUES (:bucket,:window,1,:expiry)
        ON CONFLICT(bucket) DO UPDATE SET hits=CASE WHEN window=:window THEN hits+1 ELSE 1 END,
        window=:window, expires_at=:expiry RETURNING hits"""),
        {"bucket": bucket, "window": window, "expiry": (window + 1) * seconds}).scalar_one()
    if secrets.randbelow(128) == 0:
        db.execute(text("DELETE FROM rate_windows WHERE expires_at<=:now"), {"now": now})
    return count <= limit


def allow_request(bucket, limit, seconds):
    with get_engine().begin() as db:
        return hit_window(db, bucket, limit, seconds)


# Client address of the current request, set by the security middleware.
CLIENT_IP = ContextVar("planet_client_ip", default=None)

# Free use before the email is confirmed. Confirming the email lifts these
# limits; paid plans always require a confirmed email.
REGISTRATIONS_PER_IP_HOUR = 5
REGISTRATIONS_PER_IP_DAY = 20
UNVERIFIED_AI_PER_IP_DAY = 6
UNVERIFIED_AI_SERVICE_HOUR = 60


REGISTRATIONS_SERVICE_HOUR = 300


def public_address(ip):
    """Per-address limits only apply to a real public address. If the platform
    proxy hid the visitor, one shared address would throttle everyone."""
    try:
        return ipaddress.ip_address(ip or "").is_global
    except ValueError:
        return False


def allow_registration(ip):
    with get_engine().begin() as db:
        if not hit_window(db, "register-service", REGISTRATIONS_SERVICE_HOUR, 3600):
            return False
        if not public_address(ip):
            return True
        return (hit_window(db, f"register-hour:{ip}", REGISTRATIONS_PER_IP_HOUR, 3600)
                and hit_window(db, f"register-day:{ip}", REGISTRATIONS_PER_IP_DAY, 86400))


def purchase_allowed(account_id):
    """Paid plans need a confirmed email when verification is enabled."""
    return not verification_required() or verified(account_id)
