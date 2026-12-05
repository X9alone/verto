"""Small runtime translation helper for user-facing backend messages.

The interface itself is translated in the browser, but job stages, logs and
generated reports also reach the user. ``tr`` picks the English variant when
the app language is English and otherwise keeps the Russian text.
"""
from __future__ import annotations

from .config import app_lang


def is_en() -> bool:
    return app_lang() == "en"


def tr(ru: str, en: str) -> str:
    return en if is_en() else ru
