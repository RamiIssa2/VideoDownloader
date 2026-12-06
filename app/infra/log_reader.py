"""Reading the app's own log files for the Logs page. No UI code."""

import re
from pathlib import Path

from app.infra.logging_setup import BACKUP_COUNT, LOG_FILE_NAME, redact

MAX_ENTRIES = 1500          # the page shows this many of the newest entries
# An entry starts with a time stamp; a traceback's lines belong to the entry above.
_ENTRY_START = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} ")
_LEVEL = re.compile(r"^\S+ \S+ (\w+)")
WARNING_LEVELS = ("WARNING", "ERROR", "CRITICAL")


def read_entries(logs_dir: Path, max_entries: int = MAX_ENTRIES) -> list[str]:
    """The log entries, oldest first (the last ones if there are many). Reads
    the current file and its backups. Text is redacted again as a safety net."""
    files = [logs_dir / f"{LOG_FILE_NAME}.{n}" for n in range(BACKUP_COUNT, 0, -1)]
    files.append(logs_dir / LOG_FILE_NAME)
    entries: list[str] = []
    for file in files:
        try:
            text = file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            if _ENTRY_START.match(line) or not entries:
                entries.append(line)
            else:
                entries[-1] += "\n" + line
    return [redact(entry) for entry in entries[-max_entries:]]


def level_of(entry: str) -> str:
    found = _LEVEL.match(entry)
    return found.group(1) if found else ""


def only_warnings(entries: list[str]) -> list[str]:
    return [e for e in entries if level_of(e) in WARNING_LEVELS]


def show_text(entries: list[str]) -> str:
    """For the page: the newest entry first, like the downloads list."""
    return "\n".join(reversed(entries))


def copy_text(entries: list[str]) -> str:
    """For the clipboard: oldest first, the usual order for reading a log."""
    return "\n".join(entries)
