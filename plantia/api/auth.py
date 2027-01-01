"""Account endpoints shared by the web and Android clients."""

from datetime import datetime, timezone
import logging
import os
import secrets
from urllib.parse import urlencode, urlsplit

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Form, HTTPException, Request
from starlette.background import BackgroundTask
from fastapi.responses import JSONResponse, RedirectResponse

from plantia import accounts, ads_pixel, commercial, funnel, google_login, origin, trial, verification_outbox
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from plantia.database import get_engine
from plantia.i18n import catalog, legal_catalog, locale_for
from plantia.security import COOKIE, secure_cookie

router = APIRouter()
PAGES = {
    "entrar": "Sign in",
    "cadastro": "Create account",
    "recuperar": "Recover password",
    "redefinir": "Reset password",
    "verificar": "privacy.verify",
}


def _chosen_plan(request):
    plan = request.cookies.get(commercial.OFFER_COOKIE)
    return plan if plan in commercial.PAID else None


def render(request, action, message=None, status=200, *, open_google_link=False, verification_email=None,
           existing_account=False, notice_sent=False, purchase=False, code_sent=False, typed_email=None):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": catalog(locale_for(request)).get(message, message)}, status)
    from plantia.api.routes import templates
    return templates.TemplateResponse(request, "account.html",
        {"action": action, "heading": PAGES[action], "message_key": message,
         "google_enabled": bool(google_login.client_id()), "google_link": bool(request.state.account_id),
         "open_google_link": open_google_link, "verification_email": verification_email,
         "signed_in": bool(request.state.account_id), "existing_account": existing_account,
         "notice_sent": notice_sent, "offer_plan": _chosen_plan(request),
         "purchase": purchase, "code_sent": code_sent,
         # After an error the address stays typed; the password never comes back.
         "typed_email": (typed_email or "")[:254], "google_canonical": _canonical_google_host(request),
         "google_start_url": "/conta/google" if _canonical_google_host(request) else google_login.public_origin() + "/conta/google",
         "google_login_url": google_login.public_origin() + "/conta/entrar"}, status_code=status)


def normalized(email):
    email = email.strip()
    if len(email) > 254:
        return None
    try:
        return validate_email(email, check_deliverability=False).normalized.casefold()
    except EmailNotValidError:
        return None


def _after_authentication(request, owner=None):
    plan = _chosen_plan(request)
    if plan and owner and not accounts.purchase_allowed(owner):
        # Signed in to buy, email still unconfirmed: confirm first, the cookie keeps the plan.
        return RedirectResponse("/conta/verificar?motivo=compra", 303)
    response = RedirectResponse(commercial.offer_destination(plan), 303)
    if commercial.OFFER_COOKIE in request.cookies:
        response.delete_cookie(commercial.OFFER_COOKIE, secure=secure_cookie(), httponly=True, samesite="lax")
    return response


@router.post("/conta/cadastro")
@router.post("/api/auth/register")
def register(request: Request, email: str = Form(...), password: str = Form(...)):
    typed, email = email, normalized(email)
    if not email:
        logging.getLogger(__name__).warning("PLANET-IA registration rejected reason=invalid_email")
        return render(request, "cadastro", "auth.invalid_email", 400, typed_email=typed)
    if not 12 <= len(password) <= 128:
        logging.getLogger(__name__).warning("PLANET-IA registration rejected reason=invalid_password_length")
        return render(request, "cadastro", "auth.password_length", 400, typed_email=typed)
    if not accounts.allow_registration(accounts.CLIENT_IP.get() or "unknown"):
        logging.getLogger(__name__).warning("PLANET-IA registration rejected reason=address_limit")
        return render(request, "cadastro", "auth.registration_limited", 429)
    if not accounts.register(email, password):
        # The address already has an account: the right password simply signs in.
        if not accounts.allow_request(f"login:{accounts.digest(email)}", 8, 60):
            return render(request, "cadastro", "Too many requests", 429)
        token = accounts.login(email, password) if len(password) <= 128 else None
        if not token:
            return _existing_account(request, email)
        return _signed_in(request, token)
    token = accounts.login(email, password)
    owner = accounts.account_for(token)
    origin.record_signup(request, owner)
    job = None
    if accounts.email_delivery_configured():
        # The signup page always asks for the code, so it goes out whenever email works,
        # even where confirmation is only required later. The free plan is usable at once,
        # and "resend" covers a code that could not be queued.
        try:
            job = verification_outbox.enqueue(email, locale_for(request))
        except SQLAlchemyError:
            verification_outbox.record("database_error")
    if request.url.path.startswith("/api/"):
        response = JSONResponse({"access_token": token, "token_type": "bearer", "account_id": owner,
                                 "email_verified": False}, 201)
    else:
        accounts.logout(request.state.token)
        # Post/redirect/get: the page offers "continue on the free plan" and can be reloaded.
        response = RedirectResponse("/conta/verificar?conta=nova" + ("&enviado=1" if job else ""), 303)
        response.set_cookie(COOKIE, token, max_age=accounts.SESSION_AGE,
                            httponly=True, secure=secure_cookie(), samesite="lax")
    # Counted only when this browser accepted advertising measurement (notice or preferences).
    ads_pixel.registered(response, request, owner)
    _welcome(request, response, owner)
    if job:
        response.background = BackgroundTask(verification_outbox.process, job)
    return response


def _welcome(request, response, owner):
    """After the sign-up measurement: bring the plant tried without account and count the funnel."""
    funnel.signed_up(request, owner)
    if trial.claim(request, owner):
        # The advertising choice of this very sign-up is already linked to the account.
        with get_engine().connect() as db:
            consented = ads_pixel.account_consented(db, owner)
        funnel.identified(request, owner, consented=consented, response=response)


def _existing_account(request, email):
    """Point to the existing account; the mailbox owner gets a notice, never a code."""
    try:
        notice = accounts.reserve_account_notice(email)
    except SQLAlchemyError:
        notice = False
    google = bool(google_login.client_id())
    if request.url.path.startswith("/api/"):
        response = JSONResponse({
            "detail": catalog(locale_for(request))["auth.email_registered"], "code": "email_registered",
            "login_url": "/conta/entrar", "recover_url": "/conta/recuperar",
            "google_url": "/conta/google" if google else None, "notice_sent": notice}, 409)
    else:
        response = render(request, "cadastro", "auth.email_registered", 409, existing_account=True,
                          notice_sent=notice)
    if notice:
        response.background = BackgroundTask(_deliver_account_notice, email, locale_for(request))
    return response


def _deliver_account_notice(email, locale):
    log = logging.getLogger(__name__)
    try:
        accounts.send_account_notice(email, locale)
    except (OSError, ValueError, KeyError) as error:
        _log_email_failure("account_notice", error)
    else:
        log.info("PLANET-IA account notice outcome=provider_accepted")


def _signed_in(request, token):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"access_token": token, "token_type": "bearer", "account_id": accounts.account_for(token)})
    accounts.logout(request.state.token)
    response = _after_authentication(request, accounts.account_for(token))
    response.set_cookie(COOKIE, token, max_age=accounts.SESSION_AGE,
                        httponly=True, secure=secure_cookie(), samesite="lax")
    return response


@router.post("/conta/entrar")
@router.post("/api/auth/login")
def login(request: Request, email: str = Form(...), password: str = Form(...)):
    typed, email = email, normalized(email)
    if email and not accounts.allow_request(f"login:{accounts.digest(email)}", 8, 60):
        return render(request, "entrar", "Too many requests", 429, typed_email=typed)
    token = accounts.login(email, password) if email and len(password) <= 128 else None
    owner = accounts.account_for(token) if token else None
    if not owner:
        return render(request, "entrar", "Invalid email or password", 401, typed_email=typed)
    return _signed_in(request, token)


GOOGLE_STATE_COOKIE = "planet_google_state"


def _google_redirect(request, owner=None):
    if not accounts.allow_request(f"google:{request.client.host if request.client else 'unknown'}", 12, 60):
        return render(request, "entrar", "Too many requests", 429)
    try:
        state, nonce, verifier = google_login.start("web", owner)
    except google_login.GoogleLoginError as error:
        _log_google_failure("start", error)
        return render(request, "entrar", "google.failed", 503)
    origin.keep_for_login(request, state)
    response = RedirectResponse(google_login.authorize_url(state, nonce, verifier), 303)
    response.headers["Referrer-Policy"] = "no-referrer"
    response.set_cookie(GOOGLE_STATE_COOKIE, state, max_age=google_login.FLOW_AGE, path=google_login.CALLBACK,
                        httponly=True, secure=True, samesite="lax")
    return response


def _canonical_google_host(request):
    return request.url.netloc.lower() == urlsplit(google_login.public_origin()).netloc.lower()


def _log_google_failure(step, error):
    logging.getLogger(__name__).warning("PLANET-IA Google login failed step=%s reason=%s", step, error.reason)


@router.get("/conta/google")
def google_start(request: Request):
    if google_login.client_id() and not _canonical_google_host(request):
        # The state cookie must be issued by the same host that receives the callback.
        query = urlencode({k: v for k, v in request.query_params.items()
                           if k in ("ttclid", "ttp", "fbclid", "fbp", *origin.FIELDS)})
        return RedirectResponse(google_login.public_origin() + "/conta/google" + ("?" + query if query else ""), 303)
    return _google_redirect(request)


@router.post("/conta/google")
def google_link(request: Request, email: str = Form(...), password: str = Form(..., max_length=128)):
    if google_login.client_id() and not _canonical_google_host(request):
        return RedirectResponse(google_login.public_origin() + "/conta/entrar", 303)
    owner = request.state.account_id
    email = normalized(email)
    if not email or not accounts.allow_request(f"google-link:{accounts.digest(email)}", 5, 300):
        return render(request, "entrar", "google.failed", 400)
    proof = accounts.login(email, password)
    proof_owner = accounts.account_for(proof)
    if proof:
        accounts.logout(proof)
    if not proof_owner or (owner is not None and proof_owner != owner):
        return render(request, "entrar", "google.failed", 400, open_google_link=True)
    return _google_redirect(request, proof_owner)


def _google_session(credential, flow):
    subject, email = google_login.claims(credential, flow["nonce"])
    email = normalized(email)
    if not email:
        raise google_login.GoogleLoginError()
    return google_login.sign_in(subject, email, flow["owner"])


@router.get(google_login.CALLBACK)
def google_callback(request: Request):
    state = request.query_params.get("state", "")
    code = request.query_params.get("code", "")
    # Uvicorn logs the scope when the response starts. Omit OAuth query parameters.
    request.scope["query_string"] = b""
    cookie = request.cookies.get(GOOGLE_STATE_COOKIE, "")
    flow = None
    try:
        if (len(state) != 43 or not state.isascii() or not cookie.isascii()
                or not secrets.compare_digest(state, cookie)):
            raise google_login.GoogleLoginError("state_cookie_mismatch")
        flow = google_login.consume(state, "web")
        if not 1 <= len(code) <= 4096:
            raise google_login.GoogleLoginError("authorization_denied_or_code_missing")
        token, _ = _google_session(google_login.exchange(code, flow["verifier"]), flow)
        accounts.logout(request.state.token)
        response = _after_authentication(request)
        response.set_cookie(COOKIE, token, max_age=accounts.SESSION_AGE,
                            httponly=True, secure=True, samesite="lax")
        new = google_login.NEW_ACCOUNT.get()
        campaign = origin.kept_for_login(state)
        if new is not None:
            origin.record_signup(request, new, campaign)
        if new is not None:
            ads_pixel.registered(response, request, new)
            _welcome(request, response, new)
    except google_login.GoogleLoginError as error:
        _log_google_failure("callback", error)
        response = render(request, "entrar", "google.failed", 400,
                          open_google_link=isinstance(error, google_login.GoogleLinkRequired)
                          or (flow is not None and flow["owner"] is not None))
    response.delete_cookie(GOOGLE_STATE_COOKIE, path=google_login.CALLBACK, secure=True, httponly=True)
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@router.post("/api/auth/google/start")
def google_android_start():
    try:
        state, nonce, _ = google_login.start("android")
    except google_login.GoogleLoginError:
        raise HTTPException(503, "google.failed") from None
    return {"client_id": google_login.client_id(), "state": state, "nonce": nonce}


@router.post("/api/auth/google")
def google_android_login(state: str = Form(..., max_length=43), credential: str = Form(..., max_length=12000)):
    try:
        token, owner = _google_session(credential, google_login.consume(state, "android"))
    except google_login.GoogleLoginError:
        raise HTTPException(400, "google.failed") from None
    return {"access_token": token, "token_type": "bearer", "account_id": owner}


@router.get("/conta/{action}")
def account_page(request: Request, action: str):
    if action not in PAGES:
        return RedirectResponse("/conta/entrar", 303)
    if action == "verificar" and request.state.account_id:
        with get_engine().connect() as db:
            email = db.execute(text("SELECT email FROM accounts WHERE id=:id"),
                               {"id": request.state.account_id}).scalar()
        query = request.query_params
        sent = query.get("enviado") == "1"
        purchase = query.get("motivo") == "compra" or bool(_chosen_plan(request) and query.get("conta") == "nova")
        if purchase:
            # Buying: the free plan is not a step; the code leads straight back to the chosen plan.
            reason = PURCHASE_SEND_STATES.get(query.get("envio"), "privacy.purchase_sent" if sent else (
                "privacy.purchase_send" if _chosen_plan(request) else "privacy.required_purchase"))
            sent = sent or query.get("envio") == "enviado"
        elif query.get("conta") == "nova":
            reason = "privacy.sent_later" if sent else "privacy.verify_later"
        else:
            reason = None
        return render(request, action, reason, verification_email=email, purchase=purchase, code_sent=sent)
    return render(request, action)


@router.post("/conta/sair")
@router.post("/api/auth/logout")
def logout(request: Request):
    accounts.logout(request.state.token)
    response = (JSONResponse({"ok": True}) if request.url.path.startswith("/api/")
                else RedirectResponse("/", 303))
    response.delete_cookie(COOKIE)
    return response


def _log_email_failure(purpose, error):
    if isinstance(error, accounts.ResendDeliveryError):
        reason, status = error.reason, error.status
    else:
        reason, status = "local_delivery_error", None
    logging.getLogger(__name__).warning(
        "PLANET-IA %s email delivery failed provider=resend reason=%s http_status=%s",
        purpose, reason, status if status is not None else "-",
    )


@router.post("/conta/recuperar")
@router.post("/api/auth/recover")
def recover(request: Request, email: str = Form(...)):
    if not accounts.email_delivery_configured():
        return render(request, "recuperar", "Password recovery is unavailable", 503)
    email = normalized(email)
    if email and accounts.allow_request(f"recover:{accounts.digest(email)}", 2, 60):
        token = accounts.issue_recovery(email)
        if token:
            locale = locale_for(request)

            def deliver():
                try:
                    accounts.send_recovery(email, token, locale)
                    accounts.finish_email_code(token, "reset")
                except (OSError, ValueError, KeyError) as error:
                    _log_email_failure("recovery", error)
                    if isinstance(error, accounts.ResendDeliveryError) and error.status in {400, 401, 403, 422, 429}:
                        accounts.discard_rejected_code(token, "reset")

            # The next step (code + new password) opens right away; same answer whether or not the account exists.
            response = render(request, "redefinir", "If the account exists, a recovery code will be sent")
            response.background = BackgroundTask(deliver)
            return response
    return render(request, "redefinir", "If the account exists, a recovery code will be sent")


@router.post("/conta/redefinir")
@router.post("/api/auth/reset")
def reset(request: Request, token: str = Form(...), password: str = Form(...)):
    if not 12 <= len(password) <= 128 or not accounts.reset_password(token.strip(), password):
        return render(request, "redefinir", "Invalid or expired code, or password length outside 12–128 characters", 400)
    return render(request, "entrar", "Password updated. Sign in again")


def _queue_verification(request, email):
    """Queue a code for ``email``: (message key, HTTP status, job or None)."""
    if not email:
        verification_outbox.record("invalid_email")
        return "auth.invalid_email", 400, None
    if not accounts.email_delivery_configured():
        verification_outbox.record("provider_unconfigured")
        return "privacy.unavailable", 503, None
    try:
        if not accounts.allow_request(f"verify:{accounts.digest(email)}", 2, 60):
            verification_outbox.record("frequency_limited")
            # Nothing goes out now: say so instead of "a code will be sent".
            return "privacy.wait_resend", 429, None
        return None, 202, verification_outbox.enqueue(email, locale_for(request))
    except SQLAlchemyError:
        verification_outbox.record("database_error")
        return "privacy.unavailable", 503, None


def _verification_delivery(request, email, *, status=202, message="privacy.sent"):
    key, code, job = _queue_verification(request, email)
    response = render(request, "verificar", key or message, status if code in (202, 429) else code,
                      verification_email=email)
    if job:
        response.background = BackgroundTask(verification_outbox.process, job)
    return response


PURCHASE_SEND_STATES = {"enviado": "privacy.purchase_sent", "aguarde": "privacy.wait_resend",
                        "indisponivel": "privacy.unavailable"}


@router.post("/conta/verificar/enviar")
def send_purchase_code(request: Request, plano: str = Form("", max_length=32)):
    """Signed-in buyer: send the code to the account's own address, then come back to the plan."""
    owner = request.state.account_id
    plan = plano if plano in commercial.PAID else _chosen_plan(request)
    if accounts.purchase_allowed(owner):
        return RedirectResponse(commercial.offer_destination(plan) if plan else "/assinatura", 303)
    with get_engine().connect() as db:
        email = db.execute(text("SELECT email FROM accounts WHERE id=:id"), {"id": owner}).scalar()
    key, _, job = _queue_verification(request, email)
    state = "enviado" if key is None else "aguarde" if key == "privacy.wait_resend" else "indisponivel"
    response = RedirectResponse("/conta/verificar?motivo=compra&envio=" + state, 303)
    if plan:
        response.set_cookie(commercial.OFFER_COOKIE, plan, max_age=86400, httponly=True,
                            secure=secure_cookie(), samesite="lax")
    if job:
        response.background = BackgroundTask(verification_outbox.process, job)
    return response


@router.post("/conta/reenviar")
@router.post("/api/auth/resend-verification")
def resend_verification(request: Request, email: str = Form(...)):
    return _verification_delivery(request, normalized(email))


@router.post("/conta/verificar")
@router.post("/api/auth/verify")
def verify(request: Request, token: str = Form(..., max_length=64), password: str = Form(..., max_length=128),
           email: str = Form("", max_length=254)):
    token = token.strip()
    address = normalized(email) if email else None
    if len(token) == 6:
        if not address:
            return render(request, "verificar", "privacy.numeric_code", 400)
        if not accounts.allow_request(f"verify-attempt:{accounts.digest(address)}", 6, accounts.VERIFICATION_AGE):
            return render(request, "verificar", "Too many requests", 429)
    api = request.url.path.startswith("/api/")
    result = accounts.verify_email(token, password, email=address, issue_session=not api)
    if not result:
        return render(request, "verificar", "privacy.invalid", 400, verification_email=address)
    if api:
        return render(request, "entrar", "privacy.verified")
    accounts.logout(request.state.token)
    response = _after_authentication(request)
    path, _, anchor = response.headers["location"].partition("#")
    response.headers["location"] = (path + ("&" if "?" in path else "?") + "aviso=email_confirmado"
                                    + ("#" + anchor if anchor else ""))
    response.set_cookie(COOKIE, result, max_age=accounts.SESSION_AGE,
                        httponly=True, secure=secure_cookie(), samesite="lax")
    return response


def _my_account(request, error=None, status=200):
    from plantia.api.routes import templates
    owner = request.state.account_id
    with get_engine().connect() as db:
        email = db.execute(text("SELECT email FROM accounts WHERE id=:id"), {"id": owner}).scalar()
        google_linked = db.execute(text("SELECT 1 FROM google_identities WHERE account_id=:id"),
                                   {"id": owner}).first() is not None
        usage = commercial.allowance(db, owner)
        subscription = commercial.current_subscription(db, owner)
        evaluation_day = commercial.evaluation_until(db, owner)
    return templates.TemplateResponse(request, "my_account.html", {
        "email": email, "email_verified": accounts.verified(owner), "google_linked": google_linked,
        "plan": usage.get("plan") or "free",
        "evaluation_until": evaluation_day.isoformat() if evaluation_day else None,
        "period_end": datetime.fromtimestamp(subscription["period_end"], timezone.utc).date().isoformat()
        if commercial.entitled(subscription) and subscription["period_end"] else None,
        "error": error}, status_code=status)


@router.get("/minha-conta")
def my_account(request: Request):
    return _my_account(request)


@router.post("/minha-conta/senha")
def change_password(request: Request, current_password: str = Form(..., max_length=128),
                    new_password: str = Form(..., max_length=128)):
    owner = request.state.account_id
    if not accounts.allow_request(f"password-change:{owner}", 5, 600):
        return _my_account(request, "Too many requests", 429)
    if not 12 <= len(new_password) <= 128:
        return _my_account(request, "auth.password_length", 400)
    if not accounts.change_password(owner, current_password, new_password, request.state.token):
        return _my_account(request, "account.wrong_password", 403)
    return RedirectResponse("/minha-conta?aviso=senha_alterada", 303)


@router.get("/privacidade")
def privacy(request: Request):
    from plantia.api.routes import templates
    from plantia import support as _support
    owner = request.state.account_id
    google_linked = google_reauth = False
    if owner:
        with get_engine().connect() as db:
            google_linked = db.execute(text("SELECT 1 FROM google_identities WHERE account_id=:id"),
                                       {"id": owner}).first() is not None
            google_reauth = accounts.recent_google_reauthentication(db, owner, request.state.token)
    return templates.TemplateResponse(request, "privacy.html", {
        "legal": legal_catalog(locale_for(request)),
        "policy": "privacy",
        "google_linked": google_linked, "google_reauth": google_reauth,
        "email_verified": accounts.verified(owner) if owner else False,
        "google_enabled": bool(google_login.client_id()),
        "privacy_contact": _support.contact_email(None),
    })


@router.post("/privacidade/excluir")
@router.post("/api/auth/delete")
def delete(request: Request, password: str = Form("", max_length=128), confirm: bool = Form(False)):
    owner = request.state.account_id
    if not confirm:
        raise HTTPException(400, "privacy.confirm")
    if not accounts.allow_request(f"delete:{owner}", 4, 60):
        raise HTTPException(429, "Too many requests")
    try:
        if not accounts.delete_account(owner, password, session_token=request.state.token):
            raise HTTPException(403, "privacy.password")
    except accounts.AccountDeletionBlocked:
        raise HTTPException(409, "privacy.blocked") from None
    response = (JSONResponse({"ok": True}) if request.url.path.startswith("/api/")
                else RedirectResponse("/privacidade", 303))
    response.delete_cookie(COOKIE)
    return response
