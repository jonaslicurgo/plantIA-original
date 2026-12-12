"""Web locale negotiation and translation catalog."""

from datetime import date
from functools import lru_cache
from pathlib import Path
import json

LANGUAGES = {
    "pt-BR": ("Português (Brasil)", "Brazilian Portuguese"),
    "en": ("English", "English"),
    "es": ("Español", "Spanish"),
    "fr": ("Français", "French"),
    "de": ("Deutsch", "German"),
    "it": ("Italiano", "Italian"),
    "hi": ("हिन्दी", "Hindi"),
    "id": ("Bahasa Indonesia", "Indonesian"),
    "ar": ("العربية", "Arabic"),
    "ja": ("日本語", "Japanese"),
    "ko": ("한국어", "Korean"),
    "zh-Hans": ("简体中文", "Simplified Chinese"),
}


def locale_for(request):
    chosen = request.query_params.get("lang")
    if request.method in {"GET", "HEAD"} and chosen in LANGUAGES:
        return chosen
    preference = request.cookies.get("planet_language")
    if preference in LANGUAGES:
        return preference
    weighted = []
    aliases = {code.split("-")[0]: code for code in LANGUAGES}
    for item in request.headers.get("accept-language", "")[:2048].split(","):
        tag, _, weight = item.strip().lower().partition(";q=")
        try:
            score = float(weight) if weight else 1
        except ValueError:
            continue
        code = aliases.get(tag.split("-")[0])
        if code and 0 < score <= 1:
            weighted.append((score, code))
    return max(weighted, key=lambda pair: pair[0])[1] if weighted else "pt-BR"


@lru_cache(maxsize=len(LANGUAGES))
def catalog(locale):
    path = Path(__file__).with_name("locales") / f"{locale}.json"
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=len(LANGUAGES))
def legal_catalog(locale):
    path = Path(__file__).with_name("locales") / "legal" / f"{locale}.json"
    return json.loads(path.read_text(encoding="utf-8"))


_EN_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def format_date(value, locale, with_time=False):
    """Numeric date in the order each language expects (no locale database needed)."""
    if value is None or value == "":
        return ""
    if isinstance(value, str):
        value = date.fromisoformat(value[:10])
    if locale == "en":
        text = f"{_EN_MONTHS[value.month - 1]} {value.day}, {value.year}"
    elif locale == "de":
        text = value.strftime("%d.%m.%Y")
    elif locale in ("ja", "zh-Hans"):
        text = value.strftime("%Y/%m/%d")
    elif locale == "ko":
        text = f"{value.year}. {value.month}. {value.day}."
    else:
        text = value.strftime("%d/%m/%Y")
    if with_time and hasattr(value, "hour"):
        text += value.strftime(" · %H:%M")
    return text


def translations(request):
    locale = locale_for(request)
    messages = catalog(locale)
    return {"locale": locale, "languages": LANGUAGES,
            "tr": lambda key: messages.get(key, key),
            "format_date": lambda value, with_time=False: format_date(value, locale, with_time),
            "rtl": locale == "ar"}
