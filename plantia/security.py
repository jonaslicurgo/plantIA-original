"""Request boundary for account isolation, throttling and browser security."""

import ipaddress
import os
import re
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, RedirectResponse

from plantia import accounts
from plantia.config import MAX_IMAGE_SIZE_BYTES
from plantia.i18n import LANGUAGES, catalog, locale_for

COOKIE = "planet_session"
ADMIN_COOKIE = "__Host-planet_admin"
ADMIN_PUBLIC = {"/", "/admin/entrar", "/admin/verificar"}


def admin_origin():
    candidate = os.getenv("PLANET_ADMIN_ORIGIN", "").rstrip("/")
    try:
        parts = urlsplit(candidate)
        public = urlsplit(os.getenv("PLANET_PUBLIC_ORIGIN", ""))
        port = parts.port
    except ValueError:
        return ""
    if (parts.scheme == "https" and parts.hostname and not parts.username and not parts.password
            and not parts.path and not parts.query and not parts.fragment
            and port != 0 and parts.hostname != public.hostname):
        return candidate
    return ""


PUBLIC_PAGES = {"/conta/google", "/conta/google/callback", "/", "/inicio", "/assinatura/escolher", "/conta/entrar", "/conta/cadastro", "/conta/recuperar",
                "/conta/redefinir", "/conta/verificar", "/conta/reenviar", "/privacidade", "/termos", "/cancelamento-e-reembolso", "/instalar", "/idioma", "/health",
                "/mercado/BR", "/mercado/INTL", "/medicao-origem"}
AUTH_API = {"/api/auth/google/start", "/api/auth/google", "/api/auth/login", "/api/auth/register", "/api/auth/recover", "/api/auth/reset",
            "/api/auth/verify", "/api/auth/resend-verification"}
UPLOAD_ROUTES = {"/identificar", "/api/plantas/identificar"}
# Starting or changing a paid plan needs a confirmed email; cancelling, undoing
# a scheduled change and the billing portal stay open to protect subscribers.
PURCHASE_ROUTES = {"/assinatura/checkout", "/assinatura/pix", "/assinatura/checkout/retomar",
                   "/assinatura/trocar/previsualizar", "/assinatura/trocar/confirmar"}
SUPPORT_POSTS = re.compile(r"/(?:api/)?suporte(?:/PI-[A-F0-9]{16}/mensagem)?")


def _address(value):
    try:
        return ipaddress.ip_address(value.strip())
    except ValueError:
        return None


_REPORTED_SOURCES = set()


def _report_source(source):
    # Once per process and source, without the address: shows on the platform
    # whether visitors are told apart (public) or all look alike (private).
    if source not in _REPORTED_SOURCES:
        _REPORTED_SOURCES.add(source)
        import logging
        logging.getLogger("plantia.security").info("PLANET-IA client address source=%s", source)


def client_ip(request):
    """The visitor's address. Behind the platform proxy, which connects from a
    private address, take the nearest public hop of X-Forwarded-For: entries to
    its left can be written by the client, entries to its right are the proxy's."""
    peer = request.client.host if request.client else "unknown"
    address = _address(peer)
    if address is None or address.is_global:
        _report_source("peer_public" if address is not None else "peer_unknown")
        return peer
    for hop in reversed(request.headers.get("x-forwarded-for", "").split(",")[-8:]):
        candidate = _address(hop)
        if candidate is not None and candidate.is_global:
            _report_source("forwarded_public")
            return str(candidate)
    _report_source("private_without_public_forwarded")
    return peer


def secure_cookie():
    return os.getenv("PLANET_INSECURE_LOCAL_HTTP") != "1"


async def enforce_security(request, call_next):
    response = await _enforce(request, call_next)
    # Idioma escolhido na página de vendas (?lang=) é preservado pelo cookie de preferência.
    chosen = request.query_params.get("lang")
    if request.method in {"GET", "HEAD"} and chosen in LANGUAGES and request.cookies.get("planet_language") != chosen:
        response.set_cookie("planet_language", chosen, max_age=31536000, httponly=True,
                            secure=secure_cookie(), samesite="lax")
    return response


async def _enforce(request, call_next):
    path = request.url.path
    method = request.method
    web = not path.startswith(("/api/", "/uploads/"))
    request.state.account_id = None
    origin_admin = admin_origin()
    admin_site = bool(origin_admin and request.url.netloc == urlsplit(origin_admin).netloc)
    request.state.admin_site = admin_site
    canonical = _canonical_redirect(request, admin_site)
    if canonical:
        return canonical
    legacy_commercial = not origin_admin and (path == "/admin/comercial" or path.startswith("/admin/comercial/"))
    if ((path == "/admin" or path.startswith("/admin/")) and not admin_site and not legacy_commercial
            or admin_site and path not in {"/", "/idioma", "/health", "/sw.js"}
            and not path.startswith(("/admin/", "/static/"))):
        return _reject(request, "Not found", 404)
    if path.startswith("/static/") or path in {"/health", "/sw.js"} or (path in {"/api/stripe/webhook", "/api/stripe/webhook/live"} and method == "POST") or path in {"/webhooks/meta", "/webhooks/whatsapp"} and method in {"GET", "POST"} and not admin_site:
        return await call_next(request)
    if path in {"/salir", "/configuracion", "/docs", "/redoc", "/openapi.json"}:
        return JSONResponse({"detail": catalog(locale_for(request)).get("Not found", "Not found")}, 404)

    authorization = request.headers.get("authorization", "")
    if admin_site:
        token = request.cookies.get(ADMIN_COOKIE)
        authorization = ""
    elif authorization:
        token = authorization[7:] if authorization.startswith("Bearer ") else None
    else:
        token = request.cookies.get(COOKIE)
    request.state.token = token
    ip = client_ip(request)
    accounts.CLIENT_IP.set(ip)
    if not await run_in_threadpool(accounts.allow_request, f"ip:{ip}", 300, 60):
        return _reject(request, "Too many requests", 429)

    if method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        if request.headers.get("sec-fetch-site") == "cross-site":
            return _reject(request, "Request blocked", 403)
        expected = origin_admin if admin_site else os.getenv("PLANET_PUBLIC_ORIGIN", f"{request.url.scheme}://{request.url.netloc}").strip().rstrip("/")
        accepted = {expected} if admin_site else {expected, *_legacy_origins(request)}
        if origin and origin not in accepted:
            return _reject(request, "Request blocked", 403)
        if (admin_site or request.cookies.get(COOKIE) and not authorization) and not origin:
            referer = urlsplit(request.headers.get("referer", ""))
            if f"{referer.scheme}://{referer.netloc}" not in accepted:
                return _reject(request, "Request blocked", 403)
        health_upload = re.fullmatch(r"/(?:api/)?plantas/[0-9]+/saude/(?:avaliar|acompanhar)", path)
        cap = MAX_IMAGE_SIZE_BYTES + 64 * 1024 if path in UPLOAD_ROUTES else 64 * 1024
        support_upload = path in {"/suporte", "/api/suporte"} or re.fullmatch(r"/(?:api/)?suporte/PI-[A-F0-9]{16}/mensagem", path)
        if support_upload:
            cap += 2 * 1024 * 1024
        if health_upload:
            cap += 2 * 1024 * 1024
        length = request.headers.get("content-length", "")
        if (length or request.headers.get("transfer-encoding") or path in UPLOAD_ROUTES or health_upload or support_upload) and (not length.isdecimal() or len(length) > 12):
            return _reject(request, "Content-Length required", 411)
        if length and int(length) > cap:
            return _reject(request, "File or request too large", 413)

    purpose = "admin" if admin_site else "session"
    request.state.account_id = await run_in_threadpool(accounts.account_for, token, purpose) if token else None
    if admin_site:
        from plantia.admin_auth import operator
        if request.state.account_id and not await run_in_threadpool(operator, request.state.account_id):
            request.state.account_id = None
        if path not in ADMIN_PUBLIC | {"/idioma"} and not request.state.account_id:
            if method == "GET":
                return RedirectResponse("/admin/entrar", 303)
            return _reject(request, "Sign in to continue", 401)
        return _private_headers(await call_next(request))
    public_support = path == "/suporte" and method in {"GET", "HEAD"}
    public_chat = path == "/api/atendimento/mensagem" and method == "POST"
    if public_chat and not await run_in_threadpool(accounts.allow_request, f"atd:{ip}", 20, 60):
        return _reject(request, "Too many requests", 429)
    if path not in (PUBLIC_PAGES | AUTH_API) and not public_support and not public_chat and not request.state.account_id:
        if web and method == "GET":
            return RedirectResponse("/conta/entrar", 303)
        return _reject(request, "Sign in to continue", 401)

    # Unconfirmed accounts use the free plan right away; buying a plan and
    # writing to support (answered by email) wait for the confirmation.
    if (request.state.account_id and method == "POST"
            and (path in PURCHASE_ROUTES or SUPPORT_POSTS.fullmatch(path))
            and not await run_in_threadpool(accounts.purchase_allowed, request.state.account_id)):
        if web:
            return RedirectResponse("/conta/verificar?motivo=compra", 303)
        return _reject(request, "privacy.required_purchase", 403)

    if method == "POST" and (path in AUTH_API or path.startswith("/conta/") and path != "/conta/sair"):
        if not await run_in_threadpool(accounts.allow_request, "auth:global", 120, 60):
            return _reject(request, "Too many requests", 429)
        if not await run_in_threadpool(accounts.allow_request, f"auth:{ip}", 12, 60):
            return _reject(request, "Too many requests", 429)
    if path in UPLOAD_ROUTES and method == "POST":
        if not await run_in_threadpool(accounts.allow_request, f"ai:{request.state.account_id}", 15, 3600):
            return _reject(request, "Too many requests", 429)
        if not await run_in_threadpool(accounts.allow_request, "ai:global", _ai_global_hourly(), 3600):
            return _reject(request, "Too many requests", 429)

    return _private_headers(await call_next(request))


def _ai_global_hourly():
    """Teto global de consultas de IA por hora (proteção de custo). Ajustável no Railway."""
    try:
        return max(1, int(os.getenv("PLANET_AI_GLOBAL_HOURLY", "120")))
    except ValueError:
        return 120


def _legacy_origins(request):
    """Endereços anteriores do aplicativo (PLANET_LEGACY_ORIGINS, separados por vírgula).

    Durante a troca de domínio, formulários enviados do endereço antigo continuam aceitos,
    mas só quando a própria requisição chegou por esse endereço.
    """
    own = request.url.netloc.lower()
    for item in os.getenv("PLANET_LEGACY_ORIGINS", "").split(","):
        item = item.strip().rstrip("/").lower()
        if item.startswith("https://") and urlsplit(item).netloc == own:
            yield item


def _canonical_redirect(request, admin_site):
    """Endereço antigo do aplicativo → endereço oficial (somente com PLANET_CANONICAL_REDIRECT=1).

    Mantém funcionando os links já compartilhados quando o domínio próprio é adotado.
    """
    if admin_site or os.getenv("PLANET_CANONICAL_REDIRECT") != "1" or request.method not in {"GET", "HEAD"}:
        return None
    path = request.url.path
    if path == "/health" or path.startswith(("/api/", "/uploads/")):
        return None
    official = os.getenv("PLANET_PUBLIC_ORIGIN", "").strip().rstrip("/")
    parts = urlsplit(official)
    if parts.scheme != "https" or not parts.netloc or request.url.netloc.lower() == parts.netloc.lower():
        return None
    query = request.url.query
    return RedirectResponse(official + path + (f"?{query}" if query else ""), 301)


def _private_headers(response):
    response.headers["Cache-Control"] = "private, no-store"
    if secure_cookie():
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Frame-Options"] = "DENY"
    return response


def _reject(request, key, status):
    if request.url.path.startswith(("/api/", "/uploads/")):
        return JSONResponse({"detail": catalog(locale_for(request)).get(key, key)}, status,
                            headers={"Cache-Control": "private, no-store"})
    from plantia.api.routes import templates
    return templates.TemplateResponse(request, "error.html", {"message_key": key}, status_code=status, headers={"Cache-Control": "private, no-store"})
