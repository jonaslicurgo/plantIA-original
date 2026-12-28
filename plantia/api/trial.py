"""Public page to try one identification before creating an account (see plantia/trial.py)."""

import logging
from urllib.parse import urlencode

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from plantia import ads_pixel, origin, trial
from plantia.services.gemini_service import GeminiUnavailable

router = APIRouter()


def _carried(request):
    """Campaign and ad click ids of the address, to keep on the way to the sign-up."""
    values = {}
    if origin.active(request):
        values.update(origin.from_request(request))
    values.update(ads_pixel.carried(request))
    return urlencode(values)


def _go(request, path):
    values = _carried(request)
    return RedirectResponse(path + ("?" + values if values else ""), 303)


def _page(request, token="", *, message=None, status=200, limited=False):
    from plantia.api.routes import templates
    result = trial.result(token or trial.device(request)[0])
    carried = _carried(request)
    if limited and result:
        status = 200  # this device already has its result: show it again with the invitation
    suffix = "?" + carried if carried else ""
    return templates.TemplateResponse(request, "try.html", {
        "result": result, "message_key": message,
        "limited": not result and (limited or not trial.available(request)),
        "action_url": trial.PATH + suffix, "signup_url": "/conta/cadastro" + suffix,
        "login_url": "/conta/entrar" + suffix, "ttl_hours": trial.ttl_hours(),
    }, status_code=status)


@router.get(trial.PATH, response_class=HTMLResponse)
def page(request: Request):
    if request.state.account_id:
        return _go(request, "/")
    if not trial.enabled():
        # Campaign links never break: with the trial off they lead to the free sign-up.
        return _go(request, "/conta/cadastro")
    return _page(request)


@router.post(trial.PATH, response_class=HTMLResponse)
async def identify(request: Request, file: UploadFile = File(...)):
    from plantia.api.routes import _leer_imagen
    if request.state.account_id:
        return _go(request, "/")
    if not await run_in_threadpool(trial.enabled):
        return _go(request, "/conta/cadastro")
    used = trial.device(request)[1]
    try:
        content, mime_type = await _leer_imagen(file)
        token = await run_in_threadpool(trial.identify, request, content, mime_type)
    except trial.LimitReached:
        return await run_in_threadpool(_page, request, status=429, limited=True)
    except HTTPException as error:
        return await run_in_threadpool(_page, request, message=str(error.detail), status=error.status_code)
    except ValueError:
        return await run_in_threadpool(_page, request, message="Could not identify this image", status=400)
    except GeminiUnavailable:
        return await run_in_threadpool(_page, request, message="Plant identification is temporarily unavailable",
                                       status=503)
    except Exception:
        logging.getLogger(__name__).error("Trial identification failed")
        return await run_in_threadpool(_page, request, message="Could not process the image", status=500)
    response = await run_in_threadpool(_page, request, token)
    trial.set_device(response, token, used + 1)
    return response
