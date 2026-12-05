"""Free file names: "name (1)", "name (2)" and so on. No UI code."""

import re
from pathlib import Path

_NUMBER = re.compile(r" \(\d+\)$")


def without_number(name: str) -> str:
    """"Holiday (2)" -> "Holiday"."""
    return _NUMBER.sub("", name) or name


def name_in_use(folder: Path, name: str, extension: str | None = None) -> bool:
    """Is there a file in the folder called this? With an extension given, only
    a file with that extension counts; otherwise any extension does."""
    wanted = name.casefold()
    suffix = f".{extension.casefold()}" if extension else None
    try:
        for entry in folder.iterdir():
            if (entry.is_file() and entry.stem.casefold() == wanted
                    and (suffix is None or entry.suffix.casefold() == suffix)):
                return True
    except OSError:
        return False
    return False


def numbered_name(base: str, taken) -> str:
    """The first of "base (1)", "base (2)"... for which taken(name) is False."""
    base = without_number(base)
    number = 1
    while taken(f"{base} ({number})"):
        number += 1
    return f"{base} ({number})"
