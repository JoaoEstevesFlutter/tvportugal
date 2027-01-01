"""Internationalization setup using gettext."""

import gettext
import locale
import os
from pathlib import Path

from . import GETTEXT_DOMAIN

_locale_dir = os.environ.get("TV_PORTUGAL_LOCALEDIR")
if not _locale_dir:
    local_candidate = Path(__file__).resolve().parent.parent / "build-locale"
    if local_candidate.is_dir():
        _locale_dir = str(local_candidate)
    else:
        _locale_dir = "/usr/share/locale"

try:
    locale.bindtextdomain(GETTEXT_DOMAIN, _locale_dir)
    locale.textdomain(GETTEXT_DOMAIN)
except (AttributeError, locale.Error):
    pass

_translation = gettext.translation(
    GETTEXT_DOMAIN, localedir=_locale_dir, fallback=True
)


def set_language(lang: str) -> None:
    """Switch active translation ('system', 'en', or 'pt')."""
    global _translation
    if lang == "en":
        _translation = gettext.NullTranslations()
    elif lang == "pt":
        _translation = gettext.translation(
            GETTEXT_DOMAIN, localedir=_locale_dir, languages=["pt"], fallback=True
        )
    else:
        _translation = gettext.translation(
            GETTEXT_DOMAIN, localedir=_locale_dir, fallback=True
        )


def _(message: str) -> str:
    return _translation.gettext(message)
