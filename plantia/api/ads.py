"""Advertising measurement choice, made on the privacy preferences page (only active with PLANET_TIKTOK_PIXEL=1 or PLANET_META_PIXEL=1)."""

from typing import Literal

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from plantia import ads_pixel

router = APIRouter()


@router.post("/publicidade")
def choose(request: Request, choice: Literal["accept", "reject"] = Form(...), next: str = Form("/preferencias-privacidade"),
           ttclid: str = Form("", max_length=512), ttp: str = Form("", max_length=128),
           fbclid: str = Form("", max_length=512), fbp: str = Form("", max_length=128)):
    if not ads_pixel.enabled() or request.state.admin_site:
        raise HTTPException(404, "Not found")
    response = RedirectResponse(ads_pixel.safe_next(next), 303)
    ads_pixel.decide(response, request, choice == "accept", ttclid, ttp, fbclid=fbclid, fbp=fbp)
    return response
