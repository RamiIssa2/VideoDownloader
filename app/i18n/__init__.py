"""Languages of the app. English is the source language: every text in the code
is English, and a language file (app/i18n/ar.py) maps each English text to its
translation. Nothing here uses Qt, so the translations can be tested alone.

The language is chosen in Settings and applied at start-up (a change asks for a
restart). t("text") gives the translation (or the text itself when there is
none); Qt texts written as self.tr("text") are translated the same way, through
app.ui.translator.
"""

import importlib

LANGUAGES = {"en": "English", "ar": "العربية"}
RIGHT_TO_LEFT = {"ar"}   # only for the alignment of texts; the layout is not mirrored

_current = "en"
_texts: dict[str, str] = {}


def set_language(code: str) -> str:
    """Make `code` the language ("en" if it is unknown). Returns the code used."""
    global _current, _texts
    if code not in LANGUAGES or code == "en":
        _current, _texts = "en", {}
        return "en"
    module = importlib.import_module(f"app.i18n.{code}")
    _current = code
    _texts = dict(module.TEXTS)
    return code


def current() -> str:
    return _current


def lookup(text: str) -> str | None:
    """The translation, or None if there is none."""
    return _texts.get(text)


def t(text: str) -> str:
    """The text in the chosen language (the English text if it has no translation)."""
    return _texts.get(text, text)


def text_is_rtl() -> bool:
    """Is the language written right to left? (Its paragraphs are then aligned
    to the right, so their indent must be on the right too.)"""
    return _current in RIGHT_TO_LEFT
