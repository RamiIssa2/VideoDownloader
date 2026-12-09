"""Reading the app's own log files for the Logs page. No UI code."""

import math
import re
from dataclasses import dataclass
from pathlib import Path

from app.infra.logging_setup import BACKUP_COUNT, LOG_FILE_NAME, redact

PAGE_SIZE = 500
# An entry starts with a time stamp; the lines after it (a traceback, or a
# message that has several lines) belong to it.
_FIRST_LINE = re.compile(
    r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\d{3} (\w+)\s+(\S+?): (.*)$")
_STARTS_ENTRY = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} ")

# The kinds shown to the person, from the least to the most serious.
DEBUG, INFO, WARNING, ERROR = "debug", "info", "warning", "error"
GROUPS = (DEBUG, INFO, WARNING, ERROR)
_RANK = {DEBUG: 0, INFO: 1, WARNING: 2, ERROR: 3}

SORTS = ("date_desc", "date_asc", "type_desc", "type_asc")


@dataclass(frozen=True)
class LogEntry:
    stamp: str       # for ordering: "2026-12-05 15:06:08,209"
    when: str        # shown: "2026-12-05 15:06:08"
    level: str       # as logged: INFO, WARNING, ERROR ...
    message: str     # all lines of the message
    raw: str         # the entry as written (redacted), for copying

    @property
    def group(self) -> str:
        return group_of(self.level)

    @property
    def first_line(self) -> str:
        """For the table: the first line, cut at a sensible length."""
        line = self.message.split("\n", 1)[0]
        return line if len(line) <= 300 else line[:300] + "…"


def group_of(level: str) -> str:
    """CRITICAL counts as Error."""
    if level in ("ERROR", "CRITICAL"):
        return ERROR
    if level == "WARNING":
        return WARNING
    if level == "DEBUG":
        return DEBUG
    return INFO


def _entry(lines: list[str]) -> LogEntry:
    # The log is redacted when it is written, so nothing is redacted again here
    # (that was slow); text is redacted once more when it is copied.
    raw = "\n".join(lines)
    first = _FIRST_LINE.match(raw.split("\n", 1)[0])
    if first is None:                       # a stray line without a time stamp
        return LogEntry("", "", "", raw, raw)
    when, level, _source, text = first.groups()
    rest = raw.split("\n", 1)[1] if "\n" in raw else ""
    message = text + ("\n" + rest if rest else "")
    return LogEntry(raw[:23], when, level, message, raw)


def _files(logs_dir: Path) -> list[Path]:
    files = [logs_dir / f"{LOG_FILE_NAME}.{n}" for n in range(BACKUP_COUNT, 0, -1)]
    files.append(logs_dir / LOG_FILE_NAME)
    return files


def signature(logs_dir: Path) -> tuple:
    """Changes whenever a log file changes: lets the page skip reading again."""
    found = []
    for file in _files(logs_dir):
        try:
            info = file.stat()
        except OSError:
            continue
        found.append((file.name, info.st_mtime_ns, info.st_size))
    return tuple(found)


def read_entries(logs_dir: Path) -> list[LogEntry]:
    """Every entry in the current file and its backups, oldest first."""
    files = _files(logs_dir)
    entries: list[LogEntry] = []
    for file in files:
        try:
            text = file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        current: list[str] = []
        for line in text.splitlines():
            if _STARTS_ENTRY.match(line) or not current:
                if current:
                    entries.append(_entry(current))
                current = [line]
            else:
                current.append(line)
        if current:
            entries.append(_entry(current))
    return entries


def filter_entries(entries: list[LogEntry], groups: set[str]) -> list[LogEntry]:
    return [e for e in entries if e.group in groups]


def sort_entries(entries: list[LogEntry], how: str) -> list[LogEntry]:
    """Date: by time. Type: by seriousness, the same type in date order, newest
    first. "desc" puts the newest / most serious first."""
    newest_first = sorted(entries, key=lambda e: e.stamp, reverse=True)
    if how == "date_desc":
        return newest_first
    if how == "date_asc":
        return newest_first[::-1]
    return sorted(newest_first, key=lambda e: _RANK[e.group],
                  reverse=(how == "type_desc"))


def page_count(total: int, size: int = PAGE_SIZE) -> int:
    return max(1, math.ceil(total / size))


def page_of(entries: list[LogEntry], page: int, size: int = PAGE_SIZE) -> list[LogEntry]:
    page = min(max(0, page), page_count(len(entries), size) - 1)
    return entries[page * size:(page + 1) * size]


def copy_text(entries: list[LogEntry]) -> str:
    """For the clipboard: oldest first, the usual order for reading a log."""
    return redact("\n".join(e.raw for e in sorted(entries, key=lambda e: e.stamp)))
