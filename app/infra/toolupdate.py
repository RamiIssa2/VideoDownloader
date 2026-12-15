"""Versions of the tools, the oldest versions the app accepts, and the update
of ffmpeg and deno. No UI code.

Every tool is shown as x.y.z (ffmpeg "n9.1-34-g0cad07" -> 9.1.0, deno
"deno 2.9.9" -> 2.9.9). yt-dlp keeps the date version it reports. Updating is
manual: Check the tools looks up the newest versions (two small requests to
GitHub), and Update tools downloads, with the old files saved in tools\\backup.
"""

import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from app.i18n import t
from app.core.models import ConnectionMode
from app.engine.process import ProcessResult, run_process
from app.infra import tool_sources as src
from app.infra import toolsetup as ts
from app.infra import updates

log = logging.getLogger(__name__)

Runner = Callable[..., ProcessResult]
_NUMBERS = re.compile(r"^[nNvV]?(\d+)\.(\d+)(?:\.(\d+))?")


def unify(component: str, raw: str | None) -> str | None:
    """The version as x.y.z; the text unchanged if it has another shape (for
    example an ffmpeg development build), None if there is nothing."""
    if not raw:
        return None
    if component == "yt-dlp":
        return raw
    match = _NUMBERS.match(raw.strip())
    if not match:
        return raw
    return f"{match.group(1)}.{match.group(2)}.{match.group(3) or 0}"


def as_tuple(version: str | None) -> tuple[int, ...]:
    """(9, 1, 0), or () if the text is not a version number."""
    match = _NUMBERS.match((version or "").strip())
    if not match:
        return ()
    return tuple(int(g or 0) for g in match.groups())


def installed_versions(tools_dir: Path, runner: Runner = run_process) -> dict[str, str | None]:
    """{"yt-dlp": ..., "ffmpeg": "9.1.0", "deno": "2.9.9"}; None = doesn't run."""
    raw = updates.tool_versions(tools_dir, runner)
    return {name: unify(name, value) for name, value in raw.items()}


def too_old(versions: dict[str, str | None]) -> list[str]:
    """The tools older than the app accepts (src.MINIMUM_VERSIONS)."""
    old = []
    for name, minimum in src.MINIMUM_VERSIONS.items():
        found = as_tuple(versions.get(name))
        if found and found < as_tuple(minimum):
            old.append(name)
    return old


@dataclass
class ToolsReport:
    installed: dict[str, str | None]
    latest: dict[str, str] = field(default_factory=dict)
    too_old: list[str] = field(default_factory=list)
    newer: list[str] = field(default_factory=list)
    lookup_failed: bool = False

    @property
    def to_update(self) -> list[str]:
        """Too old first, then the ones with a newer version, once each."""
        return list(dict.fromkeys(self.too_old + self.newer))


def check_for_updates(tools_dir: Path, open_url: ts.Opener,
                      runner: Runner = run_process) -> ToolsReport:
    """Read the installed versions and look up the newest ones. A lookup that
    fails only sets lookup_failed (the local result is still given)."""
    report = ToolsReport(installed=installed_versions(tools_dir, runner))
    report.too_old = too_old(report.installed)
    lookups = {"ffmpeg": ts.ffmpeg_latest_version, "deno": ts.deno_latest_version}
    for name, look in lookups.items():
        try:
            latest = look(open_url)
        except ts.ToolError:
            latest = None
        if latest:
            report.latest[name] = latest
            have, new = as_tuple(report.installed.get(name)), as_tuple(latest)
            if have and new > have:
                report.newer.append(name)
        else:
            report.lookup_failed = True
    return report


def update_tools(components, tools_dir: Path, connection: ConnectionMode,
                 progress: ts.Progress, cancelled: threading.Event,
                 open_url: ts.Opener | None = None,
                 sleep: Callable[[float], None] = time.sleep,
                 runner: Runner = run_process) -> ts.SetupResult:
    """Update the given tools (ffmpeg, deno). The old files are saved first; a
    new tool that doesn't run is replaced by the old one again."""
    components = [c for c in components if c in ts.BACKED_UP]
    before = installed_versions(tools_dir, runner)
    result = ts.get_tools(components, tools_dir, connection, progress, cancelled,
                          open_url, sleep, keep_backup=True,
                          labels={n: before.get(n) or "" for n in components})
    after = installed_versions(tools_dir, runner)
    broken = [n for n in result.done if after.get(n) is None]
    for name in broken:
        log.warning("The new %s does not run; putting the old one back", name)
        try:
            ts.restore_component(tools_dir, name)
        except ts.ToolError:
            log.warning("Could not put back %s", name, exc_info=True)
    if broken:
        return ts.SetupResult(False, t("The new {} didn't run, so the old version was "
                                       "put back.").format(" and ".join(broken)), result.done)
    if not result.ok:
        return result
    parts = []
    for name in result.done:
        old, new = before.get(name), after.get(name)
        parts.append(f"{name} {new}" if old == new else f"{name} {old} → {new}")
    return ts.SetupResult(True, t("Updated: {}.").format(", ".join(parts)) if parts
                          else t("Nothing to update."), result.done)


def restore_tools(tools_dir: Path, runner: Runner = run_process) -> updates.UpdateResult:
    """Put the saved ffmpeg and deno back (the ones that have a backup)."""
    saved = ts.backups(tools_dir)
    if not saved:
        return updates.UpdateResult(False, t("There is no earlier version saved."))
    try:
        for name in saved:
            ts.restore_component(tools_dir, name)
    except (ts.ToolError, OSError) as error:
        log.warning("Restoring the tools failed: %s", error)
        return updates.UpdateResult(False, str(error) if isinstance(error, ts.ToolError)
                                    else t("The earlier versions couldn't be put back."))
    now = installed_versions(tools_dir, runner)
    shown = ", ".join(f"{n} {now.get(n) or t('not found')}" for n in saved)
    return updates.UpdateResult(True, t("Back to: {}.").format(shown))
