"""Getting, checking and repairing the tools (yt-dlp, ffmpeg, deno). No UI code.

The installer does not contain the tools: the app downloads them on the first
start (or when one is missing or damaged), from the official pages listed in
tool_sources.py. Each download is checked against the checksum published with
it. A stopped download is continued, not started again.

tools\\tools.json remembers what was installed (sizes and hashes), so the
start can notice a missing or cut-off file in a fraction of a millisecond; the
slow content check only runs when asked. A tools folder without that file (the
developer's own) counts as fine as long as the programs are there.
"""

import hashlib
import json
import logging
import re
import shutil
import threading
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.i18n import t
from app.core.models import ConnectionMode
from app.infra import tool_sources as src

log = logging.getLogger(__name__)

COMPONENTS = ("yt-dlp", "ffmpeg", "deno")
LABELS = {"yt-dlp": "yt-dlp", "ffmpeg": "ffmpeg", "deno": "deno"}
REQUIRED = {
    "yt-dlp": ("yt-dlp.exe",),
    "ffmpeg": ("ffmpeg.exe", "ffprobe.exe"),
    "deno": ("deno.exe",),
}
MANIFEST = "tools.json"
DOWNLOAD_DIR = "_download"
CHUNK = 64 * 1024
TIMEOUT_SECONDS = 30
ATTEMPTS = 5                       # a dropped connection continues where it stopped

OK, MISSING, DAMAGED = "ok", "missing", "damaged"

# progress(component, bytes_done, bytes_total) while downloading; total 0 = unknown
Progress = Callable[[str, int, int], None]
# open_url(url, start_byte) -> a response with .status, .headers, .read(n), .close()
Opener = Callable[[str, int], object]


class ToolError(Exception):
    """Something that didn't work; the text is safe to show."""


class Cancelled(ToolError):
    pass


# ----- the record of what was installed -----

def read_manifest(tools_dir: Path) -> dict:
    try:
        data = json.loads((tools_dir / MANIFEST).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_manifest(tools_dir: Path, data: dict) -> None:
    (tools_dir / MANIFEST).write_text(json.dumps(data, indent=1), encoding="utf-8")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


# ----- checking -----

def check_tools(tools_dir: Path, deep: bool = False) -> dict[str, str]:
    """{component: ok | missing | damaged}.

    Quick (the start of the app): the programs exist, and the files that were
    installed still have their recorded size. deep=True also reads every file
    and compares its hash (a second or two). yt-dlp.exe updates itself, so
    only its presence is checked."""
    recorded = read_manifest(tools_dir).get("components", {})
    result: dict[str, str] = {}
    for name in COMPONENTS:
        if any(not (tools_dir / exe).is_file() for exe in REQUIRED[name]):
            result[name] = MISSING
            continue
        state = OK
        for rel, info in recorded.get(name, {}).get("files", {}).items():
            path = tools_dir / rel
            try:
                size = path.stat().st_size
            except OSError:
                state = DAMAGED
                break
            if rel == src.YTDLP_FILE:
                if size == 0:
                    state = DAMAGED
                    break
                continue
            if size != info.get("size"):
                state = DAMAGED
                break
            if deep and sha256_file(path) != info.get("sha256"):
                state = DAMAGED
                break
        result[name] = state
    return result


def problems(status: dict[str, str]) -> list[str]:
    return [name for name in COMPONENTS if status.get(name, OK) != OK]


# ----- reading checksum files -----

_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
_ANYWHERE = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])")


def find_hash(text: str, name: str) -> str | None:
    """The hash of `name` in a checksum file ("hash  name" lines). A file that
    holds only one hash (a .sha256sum next to its zip) gives that one."""
    entries = []
    for line in text.splitlines():
        parts = line.split()
        if parts and _HEX64.match(parts[0]):
            listed = parts[-1].lstrip("*").removeprefix("./") if len(parts) > 1 else None
            entries.append((parts[0].lower(), listed))
    for digest, listed in entries:
        if listed == name:
            return digest
    if len(entries) == 1:
        return entries[0][0]
    # Another layout (for example "SHA256 (file) = hash"): a text that holds
    # exactly one hash anywhere is the hash of its single file.
    found = {m.lower() for m in _ANYWHERE.findall(text)}
    return found.pop() if len(found) == 1 and len(entries) == 0 else None


# ----- the network -----

class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise urllib.error.URLError("a redirect to an unsafe address was refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def make_opener(connection: ConnectionMode) -> Opener:
    """The real opener. Direct skips any proxy. Only https is followed."""
    handlers: list = [_HttpsOnly()]
    if connection is ConnectionMode.DIRECT:
        handlers.append(urllib.request.ProxyHandler({}))
    opener = urllib.request.build_opener(*handlers)

    def open_url(url: str, start: int = 0):
        if not url.lower().startswith("https://"):
            raise ToolError(t("Only secure (https) addresses are used."))
        headers = {"User-Agent": "VideoDownloader"}
        if start > 0:
            headers["Range"] = f"bytes={start}-"
        request = urllib.request.Request(url, headers=headers)
        return opener.open(request, timeout=TIMEOUT_SECONDS)

    return open_url


def _fetch_text(open_url: Opener, url: str) -> str:
    try:
        response = open_url(url, 0)
        try:
            return response.read(1024 * 1024).decode("utf-8", "replace")
        finally:
            response.close()
    except ToolError:
        raise
    except Exception as error:
        log.warning("Could not read %s: %s", url, type(error).__name__)
        raise ToolError(t("A download page could not be reached.")) from error


fetch_text = _fetch_text            # used by the app self-update too


# ----- what to download -----

@dataclass(frozen=True)
class Plan:
    component: str
    url: str
    sha256: str
    version: str = ""
    size: int = 0              # bytes if known, else 0
    archive: bool = False      # a zip to open (else the file itself)


def _no_hash(what: str, text: str) -> ToolError:
    log.warning("The %s checksum text was not understood (%d characters): %r",
                what, len(text), text[:160])
    return ToolError(t("The {} checksum could not be found.").format(what))


def _ffmpeg_newest(open_url: Opener):
    """({asset name: asset}, (major, minor, name)) of the newest ffmpeg build."""
    try:
        release = json.loads(_fetch_text(open_url, src.FFMPEG_RELEASE_API))
        assets = {a["name"]: a for a in release["assets"]}
    except (ValueError, KeyError, TypeError) as error:
        raise ToolError(t("The ffmpeg download list was not understood.")) from error
    pattern = re.compile(src.FFMPEG_NAME_PATTERN)
    found = [(int(m.group(1)), int(m.group(2)), name)
             for name in assets if (m := pattern.match(name))]
    if not found or src.FFMPEG_SUMS_NAME not in assets:
        raise ToolError(t("No ffmpeg download was found on the official page."))
    return assets, max(found)


def ffmpeg_latest_version(open_url: Opener) -> str:
    """The newest ffmpeg as "9.1.0" (the builds are named by major.minor)."""
    _assets, (major, minor, _name) = _ffmpeg_newest(open_url)
    return f"{major}.{minor}.0"


def deno_latest_version(open_url: Opener) -> str | None:
    """The newest deno as "2.9.9", or None if the page could not be read."""
    try:
        tag = str(json.loads(_fetch_text(open_url, src.DENO_RELEASE_API))["tag_name"])
    except (ToolError, ValueError, KeyError, TypeError):
        return None
    tag = tag.lstrip("vV")
    return tag if re.fullmatch(r"\d+\.\d+\.\d+", tag) else None


def make_plan(component: str, open_url: Opener) -> Plan:
    """Find the file and its published hash. Small requests only."""
    if component == "yt-dlp":
        sums = _fetch_text(open_url, src.YTDLP_SUMS_URL)
        digest = find_hash(sums, src.YTDLP_FILE)
        if not digest:
            raise _no_hash("yt-dlp", sums)
        return Plan("yt-dlp", src.YTDLP_URL, digest)
    if component == "deno":
        text = _fetch_text(open_url, src.DENO_SUM_URL)
        digest = find_hash(text, src.DENO_NAME)
        if not digest:
            raise _no_hash("deno", text)
        return Plan("deno", src.DENO_URL, digest, archive=True,
                    version=deno_latest_version(open_url) or "")
    if component == "ffmpeg":
        assets, (major, minor, name) = _ffmpeg_newest(open_url)
        sums = _fetch_text(open_url, assets[src.FFMPEG_SUMS_NAME]["browser_download_url"])
        digest = find_hash(sums, name)
        if not digest:
            raise _no_hash("ffmpeg", sums)
        return Plan("ffmpeg", assets[name]["browser_download_url"], digest,
                    version=f"{major}.{minor}.0", size=int(assets[name].get("size") or 0),
                    archive=True)
    raise ValueError(component)


# ----- downloading (continues a stopped download) -----

def _total_size(response, start: int) -> int:
    headers = response.headers
    content_range = headers.get("Content-Range") or ""
    if "/" in content_range:
        tail = content_range.rsplit("/", 1)[1]
        if tail.isdigit():
            return int(tail)
    length = headers.get("Content-Length") or ""
    return int(length) + (start if response.status == 206 else 0) if length.isdigit() else 0


def download(plan: Plan, folder: Path, open_url: Opener, progress: Progress,
             cancelled: threading.Event, sleep: Callable[[float], None] = time.sleep) -> Path:
    """Download the plan's file into `folder` and check its hash. A part that
    is already there is continued. Raises ToolError (Cancelled if stopped; the
    part is kept, so the next try continues)."""
    folder.mkdir(parents=True, exist_ok=True)
    name = plan.url.rsplit("/", 1)[-1]
    part = folder / (name + ".part")
    last_error: Exception | None = None
    for attempt in range(ATTEMPTS):
        if cancelled.is_set():
            raise Cancelled("Stopped.")
        start = part.stat().st_size if part.exists() else 0
        try:
            response = open_url(plan.url, start)
        except urllib.error.HTTPError as error:
            if error.code == 416 and start:            # nothing more to send
                break
            last_error = error
            sleep(2 * (attempt + 1))
            continue
        except ToolError:
            raise
        except Exception as error:
            last_error = error
            sleep(2 * (attempt + 1))
            continue
        try:
            if start and response.status != 206:       # it restarted: so do we
                start = 0
            total = _total_size(response, start)
            if total:
                free = shutil.disk_usage(folder).free
                if free < total * 3:
                    raise ToolError(
                        t("Not enough free disk space (about {} MB needed)."
                          ).format(total * 3 // 2**20))
            with part.open("ab" if start else "wb") as out:
                done = start
                progress(plan.component, done, total)
                while True:
                    if cancelled.is_set():
                        raise Cancelled("Stopped.")
                    chunk = response.read(CHUNK)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    progress(plan.component, done, total)
            if total and done < total:
                raise OSError("the connection was cut")
            last_error = None
            break
        except (ToolError, Cancelled):
            raise
        except Exception as error:
            last_error = error
            log.info("Download interrupted (%s); continuing", type(error).__name__)
            sleep(2 * (attempt + 1))
        finally:
            response.close()
    if last_error is not None:
        raise ToolError(t("The download stopped. Try again; it continues where it stopped."))
    if sha256_file(part) != plan.sha256:
        part.unlink(missing_ok=True)
        raise ToolError(t("The downloaded file does not match its published checksum, "
                          "so it was not used. Try again."))
    target = folder / name
    part.replace(target)
    return target


# ----- installing -----

def _install_file(source: Path, target: Path) -> None:
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        source.replace(target)
    except PermissionError as error:
        raise ToolError(t("{} is in use. Close the app's downloads and try again."
                      ).format(target.name)) from error


def _extract(archive: Path, tools_dir: Path, wanted: Callable[[str], str | None]) -> list[str]:
    """Copy the zip members that `wanted` accepts (it returns the file name to
    use, or None) into tools_dir. Names inside the zip are never used as paths."""
    staging = tools_dir / DOWNLOAD_DIR / "_unpack"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    names = []
    try:
        with zipfile.ZipFile(archive) as z:
            for member in z.infolist():
                if member.is_dir():
                    continue
                target_name = wanted(member.filename)
                if not target_name:
                    continue
                with z.open(member) as source, (staging / target_name).open("wb") as out:
                    shutil.copyfileobj(source, out)
                names.append(target_name)
    except zipfile.BadZipFile as error:
        raise ToolError(t("The downloaded zip file is damaged. Try again.")) from error
    for name in names:
        _install_file(staging / name, tools_dir / name)
    shutil.rmtree(staging, ignore_errors=True)
    return names


def _ffmpeg_member(filename: str) -> str | None:
    parts = filename.replace("\\", "/").split("/")
    # <folder>/bin/<file>: only the files directly in bin
    if len(parts) == 3 and parts[1] == "bin" and parts[2] and parts[2] not in src.FFMPEG_SKIP:
        return parts[2]
    return None


def _deno_member(filename: str) -> str | None:
    return "deno.exe" if filename.replace("\\", "/").split("/")[-1] == "deno.exe" else None


def install(plan: Plan, downloaded: Path, tools_dir: Path) -> None:
    """Put the downloaded file in place and record it in tools.json."""
    if plan.component == "yt-dlp":
        _install_file(downloaded, tools_dir / src.YTDLP_FILE)
        names = [src.YTDLP_FILE]
    elif plan.component == "deno":
        names = _extract(downloaded, tools_dir, _deno_member)
    else:
        names = _extract(downloaded, tools_dir, _ffmpeg_member)
    missing = [exe for exe in REQUIRED[plan.component] if exe not in names]
    if missing:
        raise ToolError(t("The download did not contain the expected files."))
    files = {}
    for name in names:
        path = tools_dir / name
        files[name] = {"size": path.stat().st_size, "sha256": sha256_file(path)}
    data = read_manifest(tools_dir)
    data.setdefault("components", {})[plan.component] = {
        "version": plan.version, "files": files}
    _write_manifest(tools_dir, data)
    downloaded.unlink(missing_ok=True)


# ----- the backup of ffmpeg and deno (yt-dlp keeps its own, see updates.py) -----

BACKUP_DIR = "backup"
BACKUP_NOTE = "backup.json"
BACKED_UP = ("ffmpeg", "deno")


def component_files(tools_dir: Path, name: str) -> list[str]:
    """The files that belong to a component: from tools.json, otherwise the
    programs (and, for ffmpeg, the libraries beside them)."""
    recorded = read_manifest(tools_dir).get("components", {}).get(name, {}).get("files")
    if recorded:
        return sorted(recorded)
    files = list(REQUIRED[name])
    if name == "ffmpeg":
        files += sorted(p.name for p in tools_dir.glob("*.dll"))
    return files


def _move(source: Path, target: Path) -> None:
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            target.unlink()
        shutil.move(str(source), str(target))
    except PermissionError as error:
        raise ToolError(t("{} is in use. Close the app's downloads and try again."
                      ).format(source.name)) from error


def backup_component(tools_dir: Path, name: str, version: str = "") -> None:
    """Move the component's files into tools\\backup\\<name>. One backup is
    kept: an older one is deleted. Raises ToolError if a file is in use (then
    everything already moved is put back)."""
    folder = tools_dir / BACKUP_DIR / name
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    entry = read_manifest(tools_dir).get("components", {}).get(name, {})
    moved: list[str] = []
    try:
        for rel in component_files(tools_dir, name):
            if (tools_dir / rel).is_file():
                _move(tools_dir / rel, folder / rel)
                moved.append(rel)
    except ToolError:
        for rel in moved:
            _move(folder / rel, tools_dir / rel)
        shutil.rmtree(folder, ignore_errors=True)
        raise
    note = {"version": version or entry.get("version", ""),
            "files": entry.get("files", {})}
    (folder / BACKUP_NOTE).write_text(json.dumps(note, indent=1), encoding="utf-8")


def backups(tools_dir: Path) -> dict[str, str]:
    """{component: version label} for each saved backup."""
    found = {}
    for name in BACKED_UP:
        note = tools_dir / BACKUP_DIR / name / BACKUP_NOTE
        if note.is_file():
            try:
                found[name] = str(json.loads(note.read_text(encoding="utf-8")).get("version", ""))
            except (OSError, ValueError):
                found[name] = ""
    return found


def restore_component(tools_dir: Path, name: str) -> str:
    """Put the backed-up files back (the current ones are removed first) and
    delete the backup. Returns the restored version label."""
    folder = tools_dir / BACKUP_DIR / name
    note_file = folder / BACKUP_NOTE
    try:
        note = json.loads(note_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ToolError(t("There is no earlier version saved.")) from error
    for rel in component_files(tools_dir, name):
        try:
            (tools_dir / rel).unlink(missing_ok=True)
        except PermissionError as error:
            raise ToolError(t("{} is in use. Close the app's downloads and try again."
                          ).format(rel)) from error
    for file in folder.iterdir():
        if file.name != BACKUP_NOTE:
            _move(file, tools_dir / file.name)
    files = note.get("files") or {}
    if not files:
        files = {rel: {"size": (tools_dir / rel).stat().st_size,
                       "sha256": sha256_file(tools_dir / rel)}
                 for rel in REQUIRED[name] if (tools_dir / rel).is_file()}
    data = read_manifest(tools_dir)
    data.setdefault("components", {})[name] = {
        "version": note.get("version", ""), "files": files}
    _write_manifest(tools_dir, data)
    shutil.rmtree(folder, ignore_errors=True)
    return str(note.get("version", ""))


@dataclass
class SetupResult:
    ok: bool
    message: str
    done: tuple[str, ...] = ()


def get_tools(components, tools_dir: Path, connection: ConnectionMode,
              progress: Progress, cancelled: threading.Event,
              open_url: Opener | None = None,
              sleep: Callable[[float], None] = time.sleep,
              keep_backup: bool = False,
              labels: dict[str, str] | None = None) -> SetupResult:
    """Download and install the given components, one after the other. The
    ones that were finished stay, so a later try only does what is left.
    keep_backup: the old ffmpeg/deno are moved to tools\\backup first, and put
    back if the new ones can't be installed (labels: their version numbers)."""
    open_url = open_url or make_opener(connection)
    tools_dir.mkdir(parents=True, exist_ok=True)
    done: list[str] = []
    try:
        for name in components:
            plan = make_plan(name, open_url)
            log.info("Getting %s", name)
            file = download(plan, tools_dir / DOWNLOAD_DIR, open_url, progress,
                            cancelled, sleep)
            progress(name, 0, -1)                       # -1: installing
            if keep_backup and name in BACKED_UP:
                backup_component(tools_dir, name, (labels or {}).get(name, ""))
                try:
                    install(plan, file, tools_dir)
                except (ToolError, OSError):
                    restore_component(tools_dir, name)
                    raise
            else:
                install(plan, file, tools_dir)
            done.append(name)
    except Cancelled:
        return SetupResult(False, t("Stopped. You can continue later."), tuple(done))
    except ToolError as error:
        log.warning("Getting the tools failed: %s", error)
        return SetupResult(False, str(error), tuple(done))
    except OSError as error:
        log.warning("Getting the tools failed: %s", type(error).__name__)
        return SetupResult(False, t("A file could not be written. Check the folder "
                             "and the free disk space."), tuple(done))
    shutil.rmtree(tools_dir / DOWNLOAD_DIR, ignore_errors=True)
    return SetupResult(True, t("The tools are ready."), tuple(done))
