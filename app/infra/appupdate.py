"""Updating the app itself from its GitHub releases. No UI code.

The newest release of RELEASES_REPO is read (one public request). If it is
newer, the person can download its installer: the file is checked against the
SHA-256 published in the same release, then started silently while the app
closes. Nothing is downloaded or installed without a click.

A release holds two files:  VideoDownloader-Setup-<version>.exe  and
VideoDownloader-Setup-<version>.exe.sha256  (made by scripts\\make_installer.ps1).
The release tag is the version, with or without a leading "v".
"""

import json
import logging
import subprocess
import sys
import threading
import urllib.error
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.i18n import t
from app.core.models import ConnectionMode
from app.infra import toolsetup
from app.infra.updates import is_newer, parse_version
from app.version import RELEASES_REPO

log = logging.getLogger(__name__)

SETUP_PREFIX = "VideoDownloader-Setup-"
NOTES_LIMIT = 3000                 # characters of release notes that are kept
# Windows process flags: DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
_DETACHED = 0x00000008 | 0x00000200 | 0x08000000


class AppUpdateError(Exception):
    """Something that didn't work; the text is safe to show."""


@dataclass(frozen=True)
class Release:
    version: str       # "0.9"
    setup_url: str
    sums_url: str
    size: int          # bytes, 0 if unknown
    page_url: str
    notes: str = ""    # the release description, plain text, shortened


def fetch_latest_release(connection: ConnectionMode, repo: str = RELEASES_REPO,
                         open_url: toolsetup.Opener | None = None) -> Release:
    """The newest published (not draft, not pre-release) release. Raises
    AppUpdateError with a message that is safe to show."""
    open_url = open_url or toolsetup.make_opener(connection)
    api = f"https://api.github.com/repos/{repo}/releases/latest"
    try:
        response = open_url(api, 0)
        try:
            data = json.loads(response.read(1024 * 1024).decode("utf-8", "replace"))
        finally:
            response.close()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise AppUpdateError(t("No release has been published yet.")) from error
        log.warning("App update check failed: HTTP %s", error.code)
        raise AppUpdateError(t("The check didn't work. Try again later.")) from error
    except Exception as error:
        log.warning("App update check failed: %s", type(error).__name__)
        raise AppUpdateError(t("The check didn't work. Try again later.")) from error
    try:
        tag = str(data["tag_name"])
        version = tag.strip().lstrip("vV")
        if not parse_version(version):
            raise ValueError(tag)
        assets = {a["name"]: a["browser_download_url"] for a in data["assets"]}
        page = str(data.get("html_url", ""))
        sizes = {a["name"]: int(a.get("size") or 0) for a in data["assets"]}
    except (KeyError, TypeError, ValueError) as error:
        raise AppUpdateError(t("The answer wasn't understood. Try again later.")) from error
    name = f"{SETUP_PREFIX}{version}.exe"
    safe = f"https://github.com/{repo}/releases/download/"
    setup, sums = assets.get(name), assets.get(name + ".sha256")
    if not setup or not sums:
        raise AppUpdateError(t("Version {} has no installer yet.").format(version))
    if not (setup.startswith(safe) and sums.startswith(safe)):
        raise AppUpdateError(t("The update isn't on the official release page."))
    return Release(version, setup, sums, sizes.get(name, 0), page,
                   _short_notes(data.get("body")))


def _short_notes(body: object) -> str:
    """The release description as plain text, cut to a sensible length. It is
    only ever shown as text: no links or formatting are followed."""
    if not isinstance(body, str):
        return ""
    text = body.replace("\r\n", "\n").strip()
    if len(text) > NOTES_LIMIT:
        text = (text[:NOTES_LIMIT].rstrip()
                + "…\n\n(Shortened. See the full notes on the release page.)")
    return text


def is_newer_than(release: Release, current: str) -> bool:
    return is_newer(release.version, current)


def download_setup(release: Release, folder: Path, connection: ConnectionMode,
                   progress: Callable[[int, int], None], cancelled: threading.Event,
                   open_url: toolsetup.Opener | None = None,
                   sleep: Callable[[float], None] | None = None) -> Path:
    """Download the installer (a stopped download continues) and check its
    hash. Raises AppUpdateError / toolsetup.Cancelled."""
    open_url = open_url or toolsetup.make_opener(connection)
    name = f"{SETUP_PREFIX}{release.version}.exe"
    try:
        digest = toolsetup.find_hash(toolsetup.fetch_text(open_url, release.sums_url), name)
        if not digest:
            raise AppUpdateError(t("The checksum of the update could not be found."))
        target = folder / name
        if target.is_file() and toolsetup.sha256_file(target) == digest:
            return target                          # downloaded and checked before
        plan = toolsetup.Plan("app", release.setup_url, digest,
                              version=release.version, size=release.size)
        kwargs = {"sleep": sleep} if sleep else {}
        return toolsetup.download(plan, folder, open_url,
                                  lambda _c, done, total: progress(done, total),
                                  cancelled, **kwargs)
    except toolsetup.Cancelled:
        raise
    except toolsetup.ToolError as error:
        raise AppUpdateError(str(error)) from error


def cleanup_old(folder: Path, current: str) -> None:
    """Delete downloaded installers that are not newer than this version."""
    if not folder.is_dir():
        return
    for file in folder.glob(SETUP_PREFIX + "*"):
        stem = file.name.removeprefix(SETUP_PREFIX)
        version = stem.removesuffix(".part").removesuffix(".sha256").removesuffix(".exe")
        if not is_newer(version, current):
            try:
                file.unlink()
            except OSError:
                pass


def start_installer(setup: Path, popen=subprocess.Popen) -> None:
    """Start the installer silently (it shows only its progress) and let it
    start the app again afterwards. The caller closes the app right after."""
    command = [str(setup), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
               "/CLOSEAPPLICATIONS", "/LAUNCH=1"]
    extra = {"creationflags": _DETACHED} if sys.platform == "win32" else {}
    popen(command, close_fds=True, stdin=subprocess.DEVNULL,
          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **extra)
