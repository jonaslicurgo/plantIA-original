"""
Rutas FastAPI: páginas HTML y API REST.
"""

from __future__ import annotations

import os
from urllib.parse import urlencode
import asyncio
from contextlib import asynccontextmanager, suppress
import hashlib
import logging
import re
from pathlib import Path
from threading import Lock

from starlette.concurrency import run_in_threadpool

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import text

from plantia import accounts, ads_pixel, central_bridge, commercial, markets, origin, refunds, support
from plantia.admin_auth import router as admin_router
from plantia.api.origin import router as origin_router
from plantia.api.ads import router as ads_router
from plantia.api.owner import router as owner_router
from plantia.api.auth import router as auth_router
from plantia.api.commercial import router as commercial_router
from plantia.api.support import router as support_router
from plantia.api.atendimento import router as atendimento_router
from plantia.api.garden import router as garden_router
from plantia.api.health import router as health_router
from plantia.api.encyclopedia import router as encyclopedia_router
from plantia.config import ALLOWED_IMAGE_TYPES, MAX_IMAGE_SIZE_BYTES, PAGE_SIZE, UPLOADS_DIR, ensure_directories, get_gemini_model
from plantia.i18n import LANGUAGES, catalog, format_date, locale_for, translations
from plantia.security import admin_origin, enforce_security, secure_cookie
from plantia.database import get_engine, init_database
from plantia.schemas.planta import PlantaListResponse, PlantaResponse, PlantaUpdate
from plantia.utils.taxon import species_name
from plantia.services import ai_meter, pix, stripe_billing
from plantia.services.gemini_service import GeminiService, GeminiUnavailable, PROMPT, calibrar_confianza
from plantia.services.planta_service import PlantaService
from plantia.utils.jinja_filters import detalle_json_fields

PACKAGE_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = PACKAGE_DIR / "templates"
STATIC_DIR = PACKAGE_DIR / "static"

router = APIRouter()
def navigation_context(request):
    """Logo target: the admin domain for authorised staff, the home page for everyone else."""
    state = request.state
    if getattr(state, "admin_site", False):
        return {"public_origin_url": os.getenv("PLANET_PUBLIC_ORIGIN", "").strip().rstrip("/")}
    owner = getattr(state, "account_id", None)
    origin = admin_origin()
    if not owner or not origin:
        return {}
    with get_engine().connect() as db:
        staff = commercial.role(db, owner) in {"admin", "auditor"}
    return {"admin_entry_url": origin + "/admin/entrar"} if staff else {}


def install_context(request):
    """Address given in the installation guides, for copying or opening in another browser."""
    if getattr(request.state, "admin_site", False):
        # The staff panel installs from its own address; it never points to the subscribers' app.
        return {"install_url": admin_origin() + "/"}
    origin = os.getenv("PLANET_PUBLIC_ORIGIN", "").strip().rstrip("/") or str(request.base_url).rstrip("/")
    return {"install_url": origin + "/instalar"}


def quota_context(request):
    owner = request.state.account_id
    path = request.url.path
    if not owner or request.state.admin_site:
        return {}
    if path not in {"/", "/identificar", "/assinatura"} and not path.startswith(("/plantas/", "/enciclopedia/")):
        return {}
    with get_engine().connect() as db:
        quota = commercial.allowance(db, owner)
        config = commercial.rules(db)
        available = {tier: commercial.benefits(config, tier) for tier in ("free", "plus", "premium")}
        return {"ai_quota": quota, "feature_plans": {
            feature: [tier for tier, features in available.items() if features[feature]]
            for feature in commercial.FEATURES
        }}


def origin_context(request):
    """Footer link and, on the sign-up form, the campaign of the link (no notice, no cookie)."""
    if getattr(request.state, "admin_site", False):
        return {}
    context = {"privacy_prefs": origin.enabled() or ads_pixel.enabled()}
    if origin.active(request) and (found := origin.from_request(request)):
        context["origin_carry"] = urlencode([(f, found[f]) for f in origin.FIELDS if f in found])
    return context


def ads_context(request):
    """Advertising pixel after a valid consent; empty (page unchanged) while the feature is off."""
    return ads_pixel.context(request)


templates = Jinja2Templates(directory=str(TEMPLATES_DIR), context_processors=[translations, quota_context, navigation_context, install_context, origin_context, ads_context])
templates.env.globals["image_url"] = lambda path: f"/uploads/{Path(path).name}"


def _official_contact():
    from plantia import support as _support
    return _support.contact_email(None)


templates.env.globals["official_contact"] = _official_contact


def _seller_identity():
    from plantia import seller as _seller
    return _seller.identity()


templates.env.globals["seller_identity"] = _seller_identity


def _assistente_no_app(request, locale):
    if getattr(request.state, "admin_site", False) or not getattr(request.state, "account_id", None):
        return False
    from plantia import atendimento_planet
    return atendimento_planet.disponivel_no_app(locale)


templates.env.globals["assistente_no_app"] = _assistente_no_app


def _contexto_detalle(planta, *, mensaje: str | None, focus_cuaderno: bool, luna) -> dict:
    return {
        "planta": planta,
        "mensaje": mensaje,
        "focus_cuaderno": focus_cuaderno,
        "luna": luna,
        **detalle_json_fields(planta),
    }


def _planta_to_response(planta) -> PlantaResponse:
    response = PlantaResponse.model_validate(planta)
    return response.model_copy(update={"image_path": Path(planta.image_path).name, "toxicidad_perros": "", "toxicidad_gatos": ""})


def _pagina_lista(pagina, q: str) -> PlantaListResponse:
    return PlantaListResponse(
        items=[_planta_to_response(p) for p in pagina.items],
        total=pagina.total,
        page=pagina.page,
        page_size=pagina.page_size,
        total_pages=pagina.total_pages,
    )


async def _leer_imagen(file: UploadFile) -> tuple[bytes, str]:
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(400, "Choose a JPEG, PNG or WebP image")
    content = await file.read(MAX_IMAGE_SIZE_BYTES + 1)
    if len(content) > MAX_IMAGE_SIZE_BYTES:
        raise HTTPException(413, "File or request too large")
    if not content:
        raise HTTPException(400, "The image is empty")
    return content, file.content_type


_IDENTIFICATION_LOCKS = tuple(Lock() for _ in range(32))


def _identify(content, mime_type, owner, locale):
    ai_meter.check_access(owner, "identify")
    prepared, actual_type = GeminiService.preparar_imagen(content, mime_type)
    try:
        model = get_gemini_model()
    except ValueError as exc:
        raise GeminiUnavailable("Invalid server model configuration") from exc
    context = f"{owner}\0{locale}\0{model}\0{actual_type}\0{PROMPT}\0"
    cache_key = hashlib.sha256(context.encode() + prepared).hexdigest()
    with _IDENTIFICATION_LOCKS[int(cache_key[:8], 16) % len(_IDENTIFICATION_LOCKS)]:
        cached = PlantaService.find_cached_identification(owner, cache_key)
        if cached and (UPLOADS_DIR / Path(cached.image_path).name).is_file():
            return cached
        with ai_meter.measure(owner, "identify"):
            result = calibrar_confianza(
                GeminiService.identificar(prepared, actual_type, LANGUAGES[locale][1], already_prepared=True))
            if (result.estado_identificacion == "inconclusive" or result.confianza == "bajo"
                    or not result.nombre_comun.strip() or not species_name(result.nombre_cientifico)):
                raise HTTPException(422, "botany.inconclusive")
            path = PlantaService.guardar_imagen(prepared, PlantaService.extension_desde_mime(actual_type))
            try:
                return PlantaService.crear_desde_identificacion(result, path, owner, cache_key)
            except Exception:
                Path(path).unlink(missing_ok=True)
                raise


@router.get("/health")
def health():
    from sqlalchemy.exc import SQLAlchemyError
    try:
        with get_engine().connect() as db:
            db.exec_driver_sql("SELECT id FROM accounts LIMIT 1")
        if not UPLOADS_DIR.is_dir():
            raise OSError("Uploads directory unavailable")
    except (SQLAlchemyError, OSError):
        return JSONResponse({"status": "unavailable"}, status_code=503, headers={"Cache-Control": "no-store"})
    return JSONResponse({"status": "ok"}, headers={"Cache-Control": "no-store"})


@router.get("/sw.js")
def service_worker():
    return FileResponse(STATIC_DIR / "pwa/sw.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})


@router.post("/idioma")
def set_language(request: Request, language: str = Form(...), page: str = Form("/")):
    if language not in LANGUAGES:
        raise HTTPException(400, "Invalid language")
    allowed = {"/", "/inicio", "/plantas", "/enciclopedia", "/enciclopedia/pessoal", "/jardim", "/assinatura", "/admin/comercial", "/conta/entrar", "/conta/cadastro", "/conta/recuperar", "/conta/redefinir", "/conta/verificar", "/privacidade", "/termos", "/cancelamento-e-reembolso", "/instalar", "/suporte", "/admin/suporte", "/admin/suporte/modelos", "/admin/entrar", "/admin/verificar"}
    allowed.update(f"/assinatura?plano={plan}" for plan in commercial.PAID)
    response = RedirectResponse(page if page in allowed or re.fullmatch(r"/(?:(?:plantas|enciclopedia|jardim)/[0-9]+|plantas/[0-9]+/saude|enciclopedia/especies/[a-z0-9-]+|(?:admin/suporte/ficha|suporte)/PI-[A-F0-9]{16})", page) else "/", 303)
    response.set_cookie("planet_language", language, max_age=31536000, httponly=True,
                        secure=secure_cookie(), samesite="lax")
    return response


@router.get("/uploads/{filename}")
def private_upload(request: Request, filename: str):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}\.(jpg|jpeg|png|webp)", filename):
        raise HTTPException(404, "Not found")
    path = PlantaService.photo_for_owner(filename, request.state.account_id)
    if path is None or not path.is_file() or path.is_symlink():
        raise HTTPException(404, "Not found")
    return FileResponse(path)


# --- Páginas HTML ---


def _introduction_video():
    with get_engine().connect() as db:
        return commercial.introduction_video(db)


def _public_home(owner=None, request=None):
    with get_engine().connect() as db:
        config = commercial.rules(db)
        market = markets.for_request(request, db, owner) if request is not None else markets.DEFAULT
        sub = commercial.current_subscription(db, owner) if owner else None
        paid_subscription = commercial.entitled(sub)
        current_plan = sub["plan"] if paid_subscription else ("free" if owner else None)
        # Visitors and unconfirmed accounts see the promotion they would get as new
        # subscribers; it stays hidden only where a new subscription is not possible.
        ready = stripe_billing.ready()
        can_see_intro = bool(
            (owner is None or not (paid_subscription or stripe_billing.blocks_checkout(sub) or pix.pending(db, owner)))
            and ready
            and stripe_billing.premium_intro_coupon(market)
        )
        pix_ready = pix.enabled()
        prices = markets.prices(db, market)
        offers = {"plus": [], "premium": []}
        for price in prices:
            plan = price["plan"]
            if plan not in commercial.PAID or not getattr(config, plan + "_enabled") or not stripe_billing.new_checkout_price(price):
                continue
            intro = can_see_intro and price["stripe_price"] and stripe_billing.premium_intro(price)
            offers[commercial.tier(plan)].append({
                **commercial.public_price(price),
                "term": "annual" if plan.endswith("annual") else "monthly",
                "intro_amount": price["amount"] - stripe_billing.intro_discount(price) if intro else None,
                "methods": (["card"] if ready and price["stripe_price"] else [])
                           + (["pix"] if pix_ready and pix.offer(price) else []),
            })
        return {
            "market": market, "markets": list(markets.MARKETS),
            "current_plan": current_plan, "current_tier": commercial.tier(current_plan) if current_plan else None,
            "paid_subscription": paid_subscription, "offers": offers, "free_limit": config.free_limit, "plus_limit": config.plus_limit,
            "benefits": {tier: commercial.benefits(config, tier) for tier in ("free", "plus", "premium")},
            "introduction_video": commercial.introduction_video(db),
        }


@router.get("/inicio", response_class=HTMLResponse)
async def pagina_publica(request: Request):
    return templates.TemplateResponse(
        request, "public_home.html", await run_in_threadpool(_public_home, request.state.account_id, request),
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/instalar", response_class=HTMLResponse)
def pagina_instalar(request: Request):
    """Permanent installation help; public, no account needed."""
    return templates.TemplateResponse(request, "install.html", {}, headers={"Cache-Control": "private, no-store"})


@router.get("/", response_class=HTMLResponse)
async def pagina_inicio(request: Request):
    if request.state.admin_site:
        return RedirectResponse("/admin/central" if request.state.account_id else "/admin/entrar", 303)
    owner = request.state.account_id
    if owner is None:
        return await pagina_publica(request)
    identify_available = (await run_in_threadpool(ai_meter.available_features, owner))["identify"]
    return templates.TemplateResponse(
        request,
        "index.html",
        {"planta": None, "error": None, "mensaje": None, "focus_cuaderno": False, "identify_available": identify_available,
         "introduction_video": await run_in_threadpool(_introduction_video)},
    )


@router.post("/identificar", response_class=HTMLResponse)
async def identificar_planta(request: Request, file: UploadFile = File(...)):
    try:
        content, mime_type = await _leer_imagen(file)
        planta = await run_in_threadpool(_identify, content, mime_type, request.state.account_id, locale_for(request))
        return templates.TemplateResponse(
            request, "index.html", {"planta": planta, "focus_cuaderno": True, "identify_available": True,
             "introduction_video": await run_in_threadpool(_introduction_video)}
        )
    except HTTPException:
        raise
    except ValueError:
        raise HTTPException(400, "Could not identify this image") from None
    except GeminiUnavailable:
        raise HTTPException(503, "Plant identification is temporarily unavailable") from None
    except Exception:
        logging.getLogger(__name__).error("Plant identification failed")
        raise HTTPException(500, "Could not process the image") from None


@router.get("/plantas", response_class=HTMLResponse)
def pagina_historial(
    request: Request,
    q: str = Query("", alias="q"),
    page: int = Query(1, ge=1),
    orden: str = Query("recientes", alias="orden"),
    mensaje: str = Query("", alias="mensaje"),
):
    pagina = PlantaService.listar(request.state.account_id, termino=q, page=page, orden=orden)
    if orden not in PlantaService.ORDENES_VALIDOS:
        orden = "recientes"
    return templates.TemplateResponse(
        request,
        "historial.html",
        {
            "plantas": pagina.items,
            "q": q,
            "orden": orden,
            "page": pagina.page,
            "total": pagina.total,
            "total_pages": pagina.total_pages,
            "page_size": pagina.page_size,
            "mensaje": "Plant deleted" if mensaje == "Plant deleted" else None,
        },
    )


@router.get("/plantas/{planta_id}", response_class=HTMLResponse)
def pagina_detalle(request: Request, planta_id: int):
    from plantia.utils.moon import moon_info

    planta = PlantaService.obtener_por_id(planta_id, request.state.account_id)
    if planta is None:
        raise HTTPException(status_code=404, detail="Not found")
    return templates.TemplateResponse(
        request,
        "detalle.html",
        _contexto_detalle(
            planta,
            mensaje=None,
            focus_cuaderno=False,
            luna=moon_info(),
        ),
    )


@router.post("/plantas/{planta_id}/notas", response_class=HTMLResponse)
def guardar_notas(
    request: Request,
    planta_id: int,
    notas_usuario: str = Form(""),
    redirect: str = Form("detalle"),
):
    planta = PlantaService.actualizar_notas(planta_id, notas_usuario, request.state.account_id)
    if planta is None:
        raise HTTPException(status_code=404, detail="Not found")
    # Post/Redirect/Get: recarregar a página não reenvia o formulário nem cai num 405.
    return RedirectResponse(f"/plantas/{planta_id}?aviso=nota_salva#cuaderno-planta", status_code=303)


@router.post("/plantas/{planta_id}/eliminar")
def eliminar_planta(request: Request, planta_id: int):
    if not PlantaService.eliminar(planta_id, request.state.account_id):
        raise HTTPException(status_code=404, detail="Not found")
    return RedirectResponse(
        url="/plantas?mensaje=Plant+deleted",
        status_code=303,
    )


# --- API REST ---


@router.post("/api/plantas/identificar", response_model=PlantaResponse)
async def api_identificar(request: Request, file: UploadFile = File(...)):
    try:
        content, mime_type = await _leer_imagen(file)
        planta = await run_in_threadpool(_identify, content, mime_type, request.state.account_id, locale_for(request))
        return _planta_to_response(planta)
    except ValueError:
        raise HTTPException(400, "Could not identify this image") from None
    except GeminiUnavailable:
        raise HTTPException(503, "Plant identification is temporarily unavailable") from None
    except HTTPException:
        raise
    except Exception:
        logging.getLogger(__name__).error("Plant identification failed")
        raise HTTPException(500, "Could not process the image") from None


@router.get("/api/plantas", response_model=PlantaListResponse)
def api_listar(
    request: Request,
    q: str = Query("", alias="q"),
    page: int = Query(1, ge=1),
    page_size: int = Query(PAGE_SIZE, ge=1, le=100),
    orden: str = Query("recientes", alias="orden"),
):
    pagina = PlantaService.listar(request.state.account_id, termino=q, page=page, page_size=page_size, orden=orden)
    return _pagina_lista(pagina, q)


@router.get("/api/plantas/{planta_id}", response_model=PlantaResponse)
def api_detalle(request: Request, planta_id: int):
    planta = PlantaService.obtener_por_id(planta_id, request.state.account_id)
    if planta is None:
        raise HTTPException(status_code=404, detail="Not found")
    return _planta_to_response(planta)


@router.patch("/api/plantas/{planta_id}", response_model=PlantaResponse)
def api_actualizar(request: Request, planta_id: int, datos: PlantaUpdate):
    if datos.notas_usuario is None:
        raise HTTPException(status_code=400, detail="No changes provided")
    planta = PlantaService.actualizar_notas(planta_id, datos.notas_usuario, request.state.account_id)
    if planta is None:
        raise HTTPException(status_code=404, detail="Not found")
    return _planta_to_response(planta)


@router.post("/api/plantas/{planta_id}/notas", response_model=PlantaResponse)
def api_guardar_notas(request: Request, planta_id: int, datos: PlantaUpdate):
    """Guardar notas del cuaderno (alternativa POST para clientes móviles)."""
    if datos.notas_usuario is None:
        raise HTTPException(status_code=400, detail="No changes provided")
    planta = PlantaService.actualizar_notas(planta_id, datos.notas_usuario, request.state.account_id)
    if planta is None:
        raise HTTPException(status_code=404, detail="Not found")
    return _planta_to_response(planta)


@router.delete("/api/plantas/{planta_id}", status_code=204)
def api_eliminar(request: Request, planta_id: int):
    if not PlantaService.eliminar(planta_id, request.state.account_id):
        raise HTTPException(status_code=404, detail="Not found")


def create_app():
    """Crea y configura la aplicación FastAPI."""
    from fastapi import FastAPI

    ensure_directories()
    init_database()

    accounts.initialize_accounts()
    from plantia import verification_outbox
    from plantia.database import get_engine

    with get_engine().begin() as db:
        verification_outbox.initialize(db)
    commercial.init()
    pix.init()
    support.init()
    from plantia import atendimento_planet
    atendimento_planet.init()
    refunds.init()
    origin.init()
    central_bridge.init()
    ads_pixel.init()
    accounts.clean_deleted_photos()
    async def retry_support_mail():
        while True:
            await asyncio.sleep(60)
            try:
                await run_in_threadpool(support.notify_due)
            except Exception:
                logging.getLogger(__name__).warning("Support outbox retry unavailable")

    async def retry_pix():
        while True:
            await asyncio.sleep(20)
            try:
                await run_in_threadpool(pix.tick)
            except Exception:
                logging.getLogger(__name__).warning("PLANET-IA Sandbox Pix worker retry")

    async def retry_card():
        while True:
            await asyncio.sleep(20)
            for operation in (stripe_billing.refresh_card, stripe_billing.refresh_subscription,
                              stripe_billing.sync_catalog_tick):
                try:
                    await run_in_threadpool(operation)
                except Exception:
                    logging.getLogger(__name__).warning("Stripe card reconciliation retry")

    async def retry_refunds():
        while True:
            await asyncio.sleep(5)
            try:
                await run_in_threadpool(refunds.process_one)
            except Exception:
                logging.getLogger(__name__).warning("Refund worker retry unavailable")

    @asynccontextmanager
    async def lifespan(_app):
        async with verification_outbox.lifespan(_app):
            async with admin_lifespan(_app):
                yield

    @asynccontextmanager
    async def admin_lifespan(_app):
        workers = [asyncio.create_task(job()) for job in (retry_support_mail, retry_refunds, retry_pix, retry_card)]
        try:
            yield
        finally:
            for worker in workers:
                worker.cancel()
            with suppress(asyncio.CancelledError):
                await asyncio.gather(*workers)

    app = FastAPI(
        lifespan=lifespan,
        docs_url=None, redoc_url=None, openapi_url=None,
        title="PLANET-IA",
        description="PLANET-IA",
        version="0.1.0",
    )
    from fastapi.exceptions import RequestValidationError
    from starlette.exceptions import HTTPException as StarletteHTTPException

    # An error inside a section offers the way back to it, not only to the home page.
    ERROR_SECTIONS = (("/assinatura", "commercial.title"), ("/suporte", "support.title"), ("/jardim", "garden.title"),
                      ("/enciclopedia", "botany.title"), ("/plantas", "Mis plantas"))

    async def error_handler(request, exc):
        status = exc.status_code if isinstance(exc, StarletteHTTPException) else 422
        key = exc.detail if isinstance(exc, StarletteHTTPException) and isinstance(exc.detail, str) else "Invalid request"
        if request.url.path.startswith(("/api/", "/uploads/")):
            body = {"detail": catalog(locale_for(request)).get(key, key)}
            if key == "commercial.quota":
                with get_engine().connect() as db:
                    quota = commercial.allowance(db, request.state.account_id)
                locale = locale_for(request)
                body["detail"] = (catalog(locale)["quota.exhausted"] + " "
                                  + format_date(quota["renews_on"], locale) + " (UTC).")
                body["plans_url"] = "/assinatura#planos"
            if key == "commercial.verify_to_continue":
                body["verify_url"] = "/conta/verificar"
            if key == "botany.inconclusive":
                body["code"] = "identification_inconclusive"
            return JSONResponse(body, status)
        section = next((item for item in ERROR_SECTIONS if request.url.path.startswith(item[0])), None)
        return templates.TemplateResponse(request, "error.html", {
            "message_key": key, "back_url": section[0] if section else None,
            "back_label": section[1] if section else None}, status_code=status)

    app.add_exception_handler(StarletteHTTPException, error_handler)
    app.add_exception_handler(RequestValidationError, error_handler)
    app.middleware("http")(enforce_security)
    app.middleware("http")(origin.middleware)
    app.middleware("http")(ads_pixel.middleware)
    app.include_router(admin_router)
    app.include_router(owner_router)
    app.include_router(auth_router)
    app.include_router(origin_router)
    app.include_router(ads_router)
    app.include_router(commercial_router)
    app.include_router(support_router)
    app.include_router(atendimento_router)
    app.include_router(health_router)
    app.include_router(garden_router)
    app.include_router(encyclopedia_router)
    app.include_router(router)
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    return app
