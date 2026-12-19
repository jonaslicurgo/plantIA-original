"""Consent and preferences for advertising measurement (only active with PLANET_TIKTOK_PIXEL=1)."""

from typing import Literal

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from plantia import ads_pixel

router = APIRouter()


@router.get("/publicidade", response_class=HTMLResponse)
def preferences(request: Request):
    if not ads_pixel.enabled() or request.state.admin_site:
        raise HTTPException(404, "Not found")
    from plantia.api.routes import templates
    return templates.TemplateResponse(request, "ads_preferences.html", {"ads_choice": ads_pixel.consent(request)},
                                      headers={"Cache-Control": "private, no-store"})


@router.post("/publicidade")
def choose(request: Request, choice: Literal["accept", "reject"] = Form(...), next: str = Form("/"),
           ttclid: str = Form("", max_length=512), ttp: str = Form("", max_length=128)):
    if not ads_pixel.enabled() or request.state.admin_site:
        raise HTTPException(404, "Not found")
    response = RedirectResponse(ads_pixel.safe_next(next), 303)
    ads_pixel.decide(response, request, choice == "accept", ttclid, ttp)
    return response
