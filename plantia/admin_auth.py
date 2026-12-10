"""Separate operator sessions with a password and a mailbox challenge."""
import os
import secrets
import time

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import text

from plantia import accounts, commercial
from plantia.database import get_engine
from plantia.i18n import catalog, locale_for
from plantia.security import ADMIN_COOKIE

router = APIRouter()
CHALLENGE = "__Host-planet_challenge"


def operator(owner):
    with get_engine().connect() as db:
        return db.execute(text("""SELECT email FROM accounts WHERE id=:id AND suspended=0
             AND email_verified=1 AND commercial_role IN ('admin','auditor')"""), {"id": owner}).scalar()


def page(request, verify=False, error=None, status=200):
    from plantia.api.routes import templates
    return templates.TemplateResponse(request, "admin_login.html", {
        "verify": verify, "error": error,
        "public_origin_url": os.getenv("PLANET_PUBLIC_ORIGIN", "").strip().rstrip("/")}, status_code=status)


@router.get("/admin/entrar")
def signin(request: Request):
    return page(request)


@router.post("/admin/entrar")
def start(request: Request, email: str = Form(..., max_length=254), password: str = Form(..., max_length=128)):
    ip = request.client.host if request.client else "unknown"
    email = email.strip().casefold()
    if (not accounts.allow_request(f"admin-login:{ip}", 8, 60)
            or not accounts.allow_request("admin-login:global", 60, 60)
            or not accounts.allow_request(f"admin-email:{accounts.digest(email)}", 5, 60)):
        raise HTTPException(429, "Too many requests")
    token = accounts.login(email, password)
    if not token:
        return page(request, error="denied", status=403)
    owner = accounts.account_for(token)
    address = operator(owner) if owner else None
    if not address:
        accounts.logout(token)
        # Same answer for a wrong password, a non-staff account or an unconfirmed email.
        return page(request, error="denied", status=403)
    # Keep the original password-authenticated token bound to the confirming browser.
    # A password reset or suspension revokes that token along with privileged sessions.
    code = f"{secrets.randbelow(100_000_000):08}"
    with commercial.transaction() as db:
        changed = db.execute(text("""UPDATE account_tokens SET purpose='admin_password', expires=:expires
            WHERE digest=:digest AND purpose='session'"""),
            {"expires": int(time.time()) + 300, "digest": accounts.digest(token)}).rowcount
        if not changed:
            raise HTTPException(403, "Invalid email or password")
        db.execute(text("INSERT INTO account_tokens VALUES (:digest,:id,:purpose,:expires)"),
                   {"digest": accounts.digest(token + ":" + code), "id": owner,
                    "purpose": "admin_challenge", "expires": int(time.time()) + 300})
    strings = catalog(locale_for(request))
    try:
        accounts.send_email(address, "PLANET-IA ADMIN · " + strings["support.code"], code)
    except (OSError, ValueError, KeyError):
        raise HTTPException(503, "support.mail_unavailable") from None
    response = RedirectResponse("/admin/verificar", 303)
    response.set_cookie(CHALLENGE, token, max_age=300, secure=True, httponly=True, samesite="strict")
    return response


@router.get("/admin/verificar")
def verification(request: Request):
    return page(request, True)


@router.post("/admin/verificar")
def verify(request: Request, code: str = Form(..., pattern=r"^[0-9]{8}$")):
    token = request.cookies.get(CHALLENGE, "")
    if len(token) != 43:
        return page(request, True, error="code", status=403)
    ip = request.client.host if request.client else "unknown"
    if (not accounts.allow_request(f"admin-code:{accounts.digest(token)}", 5, 60)
            or not accounts.allow_request(f"admin-code-ip:{ip}", 20, 60)):
        raise HTTPException(429, "Too many requests")
    with commercial.transaction() as db:
        params = {"digest": accounts.digest(token + ":" + code), "password": accounts.digest(token), "now": int(time.time())}
        owner = db.execute(text("""SELECT c.account_id FROM account_tokens c
            JOIN account_tokens p ON p.account_id=c.account_id JOIN accounts a ON a.id=c.account_id
            WHERE c.digest=:digest AND c.purpose='admin_challenge' AND c.expires>:now AND p.digest=:password
            AND p.purpose='admin_password' AND p.expires>:now AND a.suspended=0 AND a.email_verified=1
            AND a.commercial_role IN ('admin','auditor')"""), params).scalar()
        if not owner:
            return page(request, True, error="code", status=403)
        db.execute(text("DELETE FROM account_tokens WHERE digest IN (:digest,:password)"), params)
        session = accounts._issue(db, owner, "admin", 8 * 3600)
    response = RedirectResponse("/admin/central", 303)
    response.delete_cookie(CHALLENGE, secure=True, httponly=True, samesite="strict")
    response.set_cookie(ADMIN_COOKIE, session, max_age=8 * 3600, secure=True, httponly=True, samesite="strict")
    return response


@router.post("/admin/sair")
def logout(request: Request):
    with commercial.transaction() as db:
        db.execute(text("DELETE FROM account_tokens WHERE digest=:id AND purpose='admin'"),
                   {"id": accounts.digest(request.state.token)})
    response = RedirectResponse("/admin/entrar", 303)
    response.delete_cookie(ADMIN_COOKIE, secure=True, httponly=True, samesite="strict")
    return response
