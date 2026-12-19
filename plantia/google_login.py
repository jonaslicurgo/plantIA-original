"""Google OpenID Connect for web and Android. Provider tokens are never stored."""

import base64
import contextvars
import hashlib
import os
import secrets
import time
from urllib.parse import urlencode, urlsplit

from google.auth import exceptions
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
import requests
from sqlalchemy import text

from plantia import accounts
from plantia.database import get_engine

# Account id created by the last sign_in in this context (None when it signed in an existing one).
# Read only by the sign-up measurement; never changes who is signed in.
NEW_ACCOUNT = contextvars.ContextVar("planet_google_new_account", default=None)

FLOW_AGE = 600
CALLBACK = "/conta/google/callback"


class GoogleLoginError(Exception):
    def __init__(self, reason="invalid_identity"):
        super().__init__(reason)
        self.reason = reason


class GoogleLinkRequired(GoogleLoginError):
    def __init__(self):
        super().__init__("existing_account_requires_link")


def public_origin():
    return os.getenv("PLANET_PUBLIC_ORIGIN", "").strip().rstrip("/")


def client_id():
    origin = public_origin()
    try:
        url = urlsplit(origin)
    except ValueError:
        return ""
    identifier = os.getenv("PLANET_GOOGLE_CLIENT_ID", "").strip()
    if (url.scheme == "https" and url.hostname and not (url.username or url.password or url.path or url.query or url.fragment)
            and identifier.endswith(".apps.googleusercontent.com") and os.getenv("PLANET_GOOGLE_CLIENT_SECRET", "").strip()):
        return identifier
    return ""


def initialize(db):
    db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS google_identities (
        subject TEXT PRIMARY KEY, account_id INTEGER UNIQUE NOT NULL REFERENCES accounts(id) ON DELETE CASCADE)""")
    db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS google_login_flows (
        state_digest TEXT PRIMARY KEY, nonce TEXT NOT NULL, verifier TEXT NOT NULL,
        channel TEXT NOT NULL, owner INTEGER, expires INTEGER NOT NULL)""")


def start(channel, owner=None):
    if not client_id():
        raise GoogleLoginError("configuration_missing_or_invalid")
    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    with get_engine().begin() as db:
        db.execute(text("DELETE FROM google_login_flows WHERE expires<=:now"), {"now": int(time.time())})
        db.execute(text("INSERT INTO google_login_flows VALUES (:state,:nonce,:verifier,:channel,:owner,:expiry)"),
                   dict(state=accounts.digest(state), nonce=nonce, verifier=verifier, channel=channel,
                        owner=owner, expiry=int(time.time()) + FLOW_AGE))
    return state, nonce, verifier


def consume(state, channel):
    if not isinstance(state, str) or len(state) != 43:
        raise GoogleLoginError()
    with get_engine().begin() as db:
        flow = db.execute(text("""DELETE FROM google_login_flows
            WHERE state_digest=:state AND channel=:channel AND expires>:now
            RETURNING nonce,verifier,owner"""),
            dict(state=accounts.digest(state), channel=channel, now=int(time.time()))).mappings().first()
    if flow is None:
        raise GoogleLoginError("state_expired_or_used")
    return flow


def _redirect_uri():
    return public_origin() + CALLBACK


def authorize_url(state, nonce, verifier):
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
        "client_id": client_id(), "redirect_uri": _redirect_uri(), "response_type": "code",
        "scope": "openid email", "state": state, "nonce": nonce,
        "code_challenge": challenge, "code_challenge_method": "S256", "prompt": "select_account",
    })


def exchange(code, verifier):
    try:
        with requests.post("https://oauth2.googleapis.com/token", data={
            "client_id": client_id(), "client_secret": os.environ["PLANET_GOOGLE_CLIENT_SECRET"].strip(),
            "code": code, "code_verifier": verifier, "redirect_uri": _redirect_uri(),
            "grant_type": "authorization_code",
        }, timeout=8, allow_redirects=False) as response:
            if response.status_code != 200:
                reason = "token_exchange_rejected"
                try:
                    provider_error = response.json().get("error")
                except (ValueError, AttributeError):
                    provider_error = None
                if isinstance(provider_error, str) and provider_error in {
                    "invalid_client", "invalid_grant", "redirect_uri_mismatch", "unauthorized_client",
                }:
                    reason = provider_error
                raise GoogleLoginError(reason)
            token = response.json().get("id_token")
    except requests.RequestException:
        raise GoogleLoginError("token_exchange_network_error") from None
    except (ValueError, AttributeError, KeyError):
        raise GoogleLoginError("token_exchange_invalid_response") from None
    if not isinstance(token, str) or len(token) > 12000:
        raise GoogleLoginError()
    return token


def claims(token, nonce):
    audience = client_id()
    if not audience:
        raise GoogleLoginError()
    transport = GoogleRequest()

    def fetch(url, method="GET", body=None, headers=None, **_):
        return transport(url, method=method, body=body, headers=headers, timeout=8, allow_redirects=False)

    try:
        data = id_token.verify_oauth2_token(token, fetch, audience=audience)
    except (ValueError, exceptions.GoogleAuthError, requests.RequestException):
        raise GoogleLoginError() from None
    email, subject = data.get("email"), data.get("sub")
    if (data.get("nonce") != nonce or data.get("email_verified") is not True
            or not isinstance(email, str) or not isinstance(subject, str) or not 1 <= len(subject) <= 255):
        raise GoogleLoginError()
    return subject, email


def sign_in(subject, email, owner=None):
    NEW_ACCOUNT.set(None)
    with get_engine().begin() as db:
        db.exec_driver_sql("BEGIN IMMEDIATE")
        linked = db.execute(text("""SELECT a.id, a.suspended FROM google_identities g
            JOIN accounts a ON a.id=g.account_id WHERE g.subject=:subject"""), {"subject": subject}).first()
        if linked:
            if linked.suspended or (owner is not None and linked.id != owner):
                raise GoogleLoginError()
            account_id = linked.id
        else:
            account = db.execute(text("SELECT id,suspended,email_verified FROM accounts WHERE email=:email"),
                                 {"email": email}).first()
            if owner is not None:
                if not account or account.id != owner or account.suspended:
                    raise GoogleLoginError()
                if db.execute(text("SELECT 1 FROM google_identities WHERE account_id=:id"), {"id": owner}).first():
                    raise GoogleLoginError()
                account_id = owner
                if not account.email_verified:
                    db.execute(text("DELETE FROM account_tokens WHERE account_id=:id"), {"id": owner})
                    db.execute(text("UPDATE accounts SET email_verified=1 WHERE id=:id"), {"id": owner})
            elif account:
                # Matching emails alone never authorize linking to a password account.
                raise GoogleLinkRequired()
            else:
                account_id = db.execute(text("""INSERT INTO accounts(email,password,email_verified)
                    VALUES (:email,:password,1)"""), {"email": email, "password": accounts.DUMMY_HASH}).lastrowid
                NEW_ACCOUNT.set(account_id)
            db.execute(text("INSERT INTO google_identities VALUES (:subject,:id)"),
                       {"subject": subject, "id": account_id})
        token = accounts._issue(db, account_id, "session", accounts.SESSION_AGE)
        # A Google sign-in counts as recent re-authentication for this session only,
        # so accounts without a usable password can still delete themselves.
        accounts.mark_google_reauthentication(db, account_id, token)
        return token, account_id
