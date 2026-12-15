"""Consent and preferences for origin measurement (only active with PLANET_ORIGIN_TRACKING=1)."""

from typing import Literal

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from plantia import origin

router = APIRouter()


@router.get("/medicao-origem", response_class=HTMLResponse)
def preferences(request: Request):
    if not origin.enabled() or request.state.admin_site:
        raise HTTPException(404, "Not found")
    from plantia.api.routes import templates
    return templates.TemplateResponse(request, "origin_preferences.html", {"origin_choice": origin.consent(request)},
                                      headers={"Cache-Control": "private, no-store"})


@router.post("/medicao-origem")
def choose(request: Request, choice: Literal["accept", "reject"] = Form(...), next: str = Form("/"),
           utm_source: str = Form(""), utm_medium: str = Form(""), utm_campaign: str = Form(""),
           utm_content: str = Form(""), ref: str = Form("")):
    if not origin.enabled() or request.state.admin_site:
        raise HTTPException(404, "Not found")
    accepted = choice == "accept"
    found = origin.parse([("utm_source", utm_source), ("utm_medium", utm_medium), ("utm_campaign", utm_campaign),
                          ("utm_content", utm_content), ("ref", ref)])
    response = RedirectResponse(origin.safe_next(next), 303)
    origin.decide(response, request, accepted, found)
    if not accepted and request.state.account_id:
        origin.withdraw(request.state.account_id)
    return response
