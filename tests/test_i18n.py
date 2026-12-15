"""The language files: every text that is shown is translated, and the
placeholders ({}) of a translation match the English text."""

import ast
import re
from pathlib import Path

import pytest

from app import i18n
from app.i18n import ar

ROOT = Path(__file__).resolve().parent.parent / "app"
PLACEHOLDER = re.compile(r"\{[^{}]*\}")


def shown_texts() -> dict[str, str]:
    """Every English text passed to .tr("...") or t("...") in the app."""
    found = {}
    for path in sorted(ROOT.rglob("*.py")):
        if "i18n" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and node.args):
                continue
            name = (node.func.attr if isinstance(node.func, ast.Attribute)
                    else getattr(node.func, "id", ""))
            first = node.args[0]
            if name in ("tr", "t") and isinstance(first, ast.Constant) \
                    and isinstance(first.value, str):
                found.setdefault(first.value, f"{path.name}:{node.lineno}")
    return found


def test_every_shown_text_has_an_arabic_translation():
    missing = [f"{where}: {text[:60]!r}" for text, where in shown_texts().items()
               if text not in ar.TEXTS]
    assert not missing, "No Arabic text for:\n" + "\n".join(missing)


def test_translations_keep_the_placeholders():
    wrong = [text[:60] for text, arabic in ar.TEXTS.items()
             if sorted(PLACEHOLDER.findall(text)) != sorted(PLACEHOLDER.findall(arabic))]
    assert not wrong, f"Placeholders differ in: {wrong}"


def test_translations_keep_the_line_breaks_and_are_not_empty():
    for text, arabic in ar.TEXTS.items():
        assert arabic.strip(), text
        assert text.count("\n") == arabic.count("\n"), text


def test_english_is_the_default_and_an_unknown_language_falls_back():
    try:
        assert i18n.set_language("fr") == "en"
        assert i18n.t("Downloads") == "Downloads"
        assert i18n.set_language("ar") == "ar"
        assert i18n.t("Downloads") == "التنزيلات"
        assert i18n.t("Not translated at all") == "Not translated at all"
        assert i18n.lookup("Not translated at all") is None
    finally:
        i18n.set_language("en")


def test_labels_kept_in_enums_and_constants_are_translated():
    """Texts that are not written inside a t("...") call but shown to the user."""
    from app.core import messages, output
    from app.core.models import DownloadMode
    from app.core.playlist_view import Marker
    from app.core.table_view import Action
    from app.engine.errors import ErrorKind

    texts = [k.value for k in ErrorKind] + [a.value for a in Action]
    texts += [m.value for m in DownloadMode] + [m.value for m in Marker]
    texts += list(output.LABELS.values())
    texts += [messages._VPN_HINT, messages._CANT_RESUME, messages._RATE_LIMITED]
    texts += ["Starting", "Combining/Saving", "Cancelling", "Downloading",
              "Pausing", "Waiting", "On hold", "Paused", "Error", "Complete",
              "File not found"]
    missing = [text[:60] for text in texts if text not in ar.TEXTS]
    assert not missing, missing


def test_help_and_guide_are_translated():
    from app.ui.help_content import GUIDE, HELP
    texts = [x for pair in HELP for x in pair]
    for section in GUIDE:
        texts.append(section.title)
        for step in section.steps:
            texts += [step.title, step.text] + [m.label for m in step.marks]
    missing = [text[:50] for text in texts if text not in ar.TEXTS]
    assert not missing, missing
