"""English and Hebrew locale selection helpers."""

from __future__ import annotations

from flask import Flask, request, session
from flask_babel import Babel

SUPPORTED_LOCALES = ("en", "he")
DEFAULT_LOCALE = "en"
RTL_LOCALES = frozenset({"he"})

def init_i18n(app: Flask) -> None:
    """Initialize Babel and template locale helpers."""

    babel = Babel()
    babel.init_app(app, locale_selector=select_locale)
    app.jinja_env.globals.update(
        current_locale=select_locale,
        text_direction=text_direction,
        supported_locales=SUPPORTED_LOCALES,
    )


def select_locale() -> str:
    """Select a supported locale from the session or browser preferences."""

    selected = session.get("locale")
    if selected in SUPPORTED_LOCALES:
        return selected
    match = request.accept_languages.best_match(SUPPORTED_LOCALES)
    return match or DEFAULT_LOCALE


def text_direction(locale: str | None = None) -> str:
    """Return the document direction for a locale."""

    active_locale = locale or select_locale()
    return "rtl" if active_locale in RTL_LOCALES else "ltr"
