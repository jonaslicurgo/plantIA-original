"""Privacy preferences (footer): internal campaign measurement and advertising measurement.

Where the choices can be changed at any time. The advertising choice is also offered by the
entrance notice (templates/partials/consent_banner.html). Details are in the privacy policy.
"""

from typing import Literal

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from plantia import ads_pixel, origin

router = APIRouter()
PAGE = "/preferencias-privacidade"


def available(request):
    return not request.state.admin_site and (origin.enabled() or ads_pixel.enabled())


@router.get(PAGE, response_class=HTMLResponse)
def preferences(request: Request):
    if not available(request):
        raise HTTPException(404, "Not found")
    from plantia.api.routes import templates
    return templates.TemplateResponse(request, "privacy_preferences.html", {
        "origin_on": origin.enabled() and origin.consent(request), "origin_available": origin.enabled(),
        "ads_available": ads_pixel.enabled(), "ads_choice": ads_pixel.consent(request) if ads_pixel.enabled() else None,
    }, headers={"Cache-Control": "private, no-store"})


@router.get("/medicao-origem")
@router.get("/publicidade")
def old_pages(request: Request):
    """Earlier addresses of the two preference pages."""
    if not available(request):
        raise HTTPException(404, "Not found")
    return RedirectResponse(PAGE, 303)


@router.post("/medicao-origem")
def choose(request: Request, choice: Literal["on", "off", "accept", "reject"] = Form(...), next: str = Form(PAGE)):
    if not origin.enabled() or request.state.admin_site:
        raise HTTPException(404, "Not found")
    response = RedirectResponse(origin.safe_next(next), 303)
    origin.decide(response, request, choice in ("on", "accept"))
    return response
