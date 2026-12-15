"""Checking for a newer yt-dlp and installing it. No UI code.

Only yt-dlp is updated, and only when the person asks (or has switched the
automatic check on). The update is done by yt-dlp's own updater, which checks the
file's hash. The old file is copied to tools\\backup first and put back if the new
one doesn't run. ffmpeg and deno are only shown.
"""

import json
import logging
import shutil
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from app.i18n import t
from app.core.models import ConnectionMode
from app.engine.process import ProcessResult, run_process

log = logging.getLogger(__name__)

RELEASE_URL = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
CHECK_TIMEOUT_SECONDS = 20
UPDATE_TIMEOUT_SECONDS = 900          # slow connections need time
BACKUP_DIR = "backup"
GAPS = ("day", "week", "month")

Runner = Callable[..., ProcessResult]


class UpdateError(Exception):
    """A check or an update that didn't work; the text is safe to show."""


def parse_version(text: str) -> tuple[int, ...]:
    """"2026.11.23" -> (2026, 11, 23). Anything that isn't a number is dropped."""
    numbers = []
    for part in text.strip().lstrip("vV").split("."):
        digits = "".join(c for c in part if c.isdigit())
        if not digits:
            break
        numbers.append(int(digits))
    return tuple(numbers)


def is_newer(latest: str, current: str) -> bool:
    new, old = parse_version(latest), parse_version(current)
    return bool(new) and bool(old) and new > old


def is_due(last_check: float, gap: str, now: datetime) -> bool:
    """Is it time for the automatic check? "day": the first start on a new day.
    "week" and "month" (30 days): that long after the last check."""
    if last_check <= 0:
        return True
    last = datetime.fromtimestamp(last_check)
    if gap == "week":
        return (now - last).days >= 7
    if gap == "month":
        return (now - last).days >= 30
    return last.date() < date(now.year, now.month, now.day)


def fetch_latest(connection: ConnectionMode, timeout: float = CHECK_TIMEOUT_SECONDS) -> str:
    """The newest stable yt-dlp version. One public request to GitHub; nothing
    about the person is sent. Direct skips any proxy."""
    handlers = ([urllib.request.ProxyHandler({})]
                if connection is ConnectionMode.DIRECT else [])
    opener = urllib.request.build_opener(*handlers)
    request = urllib.request.Request(
        RELEASE_URL, headers={"User-Agent": "VideoDownloader",
                              "Accept": "application/vnd.github+json"})
    try:
        with opener.open(request, timeout=timeout) as response:
            data = json.load(response)
        tag = str(data["tag_name"])
    except Exception as error:               # network, timeout, bad answer
        log.warning("Update check failed: %s", type(error).__name__)
        raise UpdateError(t("The check didn't work. Try again later.")) from error
    if not parse_version(tag):
        raise UpdateError(t("The answer wasn't understood. Try again later."))
    return tag


# ----- versions of the tools -----

def _first_line(result: ProcessResult) -> str:
    lines = (result.stdout or "").strip().splitlines()
    return lines[0].strip() if lines else ""


def ytdlp_version(tools_dir: Path, runner: Runner = run_process) -> str | None:
    try:
        result = runner([str(tools_dir / "yt-dlp.exe"), "--version"], 30)
    except Exception:
        return None
    line = _first_line(result)
    return line if result.returncode == 0 and parse_version(line) else None


def _word_after(line: str, word: str) -> str | None:
    parts = line.split()
    return parts[parts.index(word) + 1] if word in parts[:-1] else None


def tool_versions(tools_dir: Path, runner: Runner = run_process) -> dict[str, str | None]:
    """yt-dlp, ffmpeg and deno, each None if it doesn't run. Local only."""
    found: dict[str, str | None] = {"yt-dlp": ytdlp_version(tools_dir, runner)}
    for name, args, word in (("ffmpeg", ["-version"], "version"),
                             ("deno", ["--version"], "deno")):
        try:
            result = runner([str(tools_dir / f"{name}.exe"), *args], 30)
            found[name] = _word_after(_first_line(result), word)
        except Exception:
            found[name] = None
    return found


# ----- the backup and the update -----

def backup_version(tools_dir: Path) -> str | None:
    """The version of the yt-dlp kept in the backup folder, if there is one."""
    folder = tools_dir / BACKUP_DIR
    for file in sorted(folder.glob("yt-dlp-*.exe")) if folder.is_dir() else []:
        return file.stem[len("yt-dlp-"):]
    return None


@dataclass(frozen=True)
class UpdateResult:
    ok: bool
    message: str


def _proxy(connection: ConnectionMode) -> list[str]:
    return ["--proxy="] if connection is ConnectionMode.DIRECT else []


def restorable(tools_dir: Path, current: str) -> str | None:
    """The backed-up version, if it is older than the one in use (otherwise
    there is nothing to go back to)."""
    version = backup_version(tools_dir)
    if version is None or not current or not is_newer(current, version):
        return None
    return version


def _make_backup(tools_dir: Path, version: str) -> Path:
    folder = tools_dir / BACKUP_DIR
    folder.mkdir(exist_ok=True)
    for old in folder.glob("yt-dlp-*.exe"):          # one backup is kept
        old.unlink()
    target = folder / f"yt-dlp-{version}.exe"
    shutil.copy2(tools_dir / "yt-dlp.exe", target)
    return target


def update_ytdlp(tools_dir: Path, tag: str, connection: ConnectionMode,
                 runner: Runner = run_process) -> UpdateResult:
    """Update yt-dlp.exe to this release. If the new file doesn't run, the old
    one is put back."""
    before = ytdlp_version(tools_dir, runner)
    if before is None:
        return UpdateResult(False, t("yt-dlp doesn't run, so it can't be updated."))
    try:
        backup = _make_backup(tools_dir, before)
    except OSError:
        log.warning("Backup failed", exc_info=True)
        return UpdateResult(False, t("The old version couldn't be saved first, so "
                                     "nothing was changed."))
    command = [str(tools_dir / "yt-dlp.exe"), *_proxy(connection),
               "--update-to", f"stable@{tag}"]
    timed_out = False
    try:
        result = runner(command, UPDATE_TIMEOUT_SECONDS)
        code = result.returncode
    except Exception as error:
        log.warning("Update didn't finish: %s", type(error).__name__)
        timed_out = "Timeout" in type(error).__name__
        code = -1
    after = ytdlp_version(tools_dir, runner)
    if after is None:                                  # the new file is broken
        _put_back(tools_dir, backup)
        log.warning("Update gave a broken yt-dlp; the old one was put back")
        return UpdateResult(False, t("The new file didn't run, so yt-dlp {} was put back."
                                     ).format(before))
    if parse_version(after) >= parse_version(tag):
        log.info("yt-dlp updated from %s to %s", before, after)
        return UpdateResult(True, t("yt-dlp is now {}.").format(after))
    log.warning("Update didn't change yt-dlp (exit %s)", code)
    if timed_out:
        return UpdateResult(False, t("The update took too long. yt-dlp is still {}. "
                                     "Try again with a better connection."
                                     ).format(after))
    return UpdateResult(False, t("The update didn't work. yt-dlp is still {}.").format(after))


def restore_backup(tools_dir: Path, runner: Runner = run_process) -> UpdateResult:
    """Put the backed-up yt-dlp back, if it runs."""
    version = backup_version(tools_dir)
    if version is None:
        return UpdateResult(False, t("There is no earlier version saved."))
    backup = tools_dir / BACKUP_DIR / f"yt-dlp-{version}.exe"
    try:
        _put_back(tools_dir, backup)
    except OSError:
        log.warning("Restore failed", exc_info=True)
        return UpdateResult(False, t("The earlier version couldn't be put back."))
    now = ytdlp_version(tools_dir, runner)
    if now is None:
        return UpdateResult(False, t("The earlier version doesn't run."))
    log.info("yt-dlp restored to %s", now)
    return UpdateResult(True, t("yt-dlp is back to {}.").format(now))


def _put_back(tools_dir: Path, backup: Path) -> None:
    shutil.copy2(backup, tools_dir / "yt-dlp.exe")
