"""Talk to yt-dlp.exe. Nothing outside the engine builds yt-dlp commands."""

import hashlib
import json
import logging
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

from app.core.combine import ProgressCombiner
from app.core.filenames import sanitize_filename
from app.core.formatting import format_size
from app.core.models import (
    ConnectionMode,
    DownloadMode,
    DownloadRequest,
    DownloadResult,
    FormatInfo,
    PlaylistEntry,
    PlaylistInfo,
    Progress,
    StreamPin,
    VideoInfo,
)
from app.engine.errors import EngineError, ErrorKind, classify, classify_download
from app.engine.hidden import hide_folder
from app.engine.process import (
    ProcessResult,
    ProcessStopped,
    run_process,
    stream_process,
)

log = logging.getLogger(__name__)

INFO_TIMEOUT_SECONDS = 180
PLAYLIST_LIMIT = 200   # videos taken from one playlist
REQUIRED_TOOLS = ("yt-dlp.exe", "ffmpeg.exe", "ffprobe.exe", "deno.exe")

# Stop a download only after this long with no output (merging can be quiet).
IDLE_TIMEOUT_SECONDS = 600
# One extra attempt, for temporary network failures only.
MAX_ATTEMPTS = 2
RETRY_DELAY_SECONDS = 10
RETRYABLE = (ErrorKind.NETWORK, ErrorKind.TIMEOUT, ErrorKind.SERVER_UNAVAILABLE)
INCOMPLETE_DIR = ".incomplete"
STAGING_DIR = "finished"

_PROGRESS = "PROGRESS|"
_FINAL = "FINALPATH|"
_MERGED = "CHOSENPARTS|"   # the parts of a video+audio download
_SINGLE = "CHOSEN|"        # the chosen format as a whole
_NAMECHECK = "NAMECHECK|"
NAME_CHECK_TIMEOUT_SECONDS = 60
# Nothing listens here. The name check works from details already read; if
# yt-dlp ever tried to contact a website, it would fail instead.
_NO_NETWORK_PROXY = "--proxy=http://127.0.0.1:9"
# The site says "too many requests": stop at once instead of letting yt-dlp retry.
_TOO_MANY = ("http error 429", "too many requests")
_PROBLEM_LINES = ("[download] Got error:", "ERROR:", "WARNING:")
# Audio extensions yt-dlp keeps as they are with --extract-audio, and the
# extension it gives to other sources, by codec (from yt-dlp's source).
_KEPT_AUDIO = ("aiff", "alac", "flac", "m4a", "mka", "mp3", "ogg", "opus",
               "wav", "wma")
_AUDIO_BY_CODEC = (("mp4a", "m4a"), ("aac", "m4a"), ("opus", "opus"),
                   ("vorbis", "ogg"), ("mp3", "mp3"), ("flac", "flac"),
                   ("alac", "m4a"))
_BLOCKED_MOVE = re.compile(r'out of temporary directory since "(.+)" already exists')

# Called with (command, timeout[, stop]) and (command, on_line, timeout[, stop]).
Runner = Callable[..., ProcessResult]
Streamer = Callable[..., int]


def validate_url(url: str) -> str:
    url = url.strip()
    try:
        parts = urlsplit(url)
        valid = parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        valid = False
    if not valid or any(c.isspace() for c in url):
        raise EngineError(ErrorKind.INVALID_URL)
    return url


class YtDlpEngine:
    def __init__(
        self,
        tools_dir: Path,
        runner: Runner = run_process,
        streamer: Streamer = stream_process,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._tools_dir = tools_dir
        self._runner = runner
        self._streamer = streamer
        self._sleep = sleep
        self.rate_limit_kb = 0        # KB/s for the next downloads (0: no limit)

    def _check_tools(self) -> None:
        missing = [n for n in REQUIRED_TOOLS if not (self._tools_dir / n).is_file()]
        if missing:
            raise EngineError(ErrorKind.TOOL_MISSING, ", ".join(missing))

    def _base_command(
        self, connection: ConnectionMode, extra_args: tuple[str, ...] = (),
        playlist: bool = False,
    ) -> list[str]:
        tools = self._tools_dir
        # "--proxy=" (empty value) means a direct connection.
        proxy = ["--proxy="] if connection is ConnectionMode.DIRECT else []
        return [
            str(tools / "yt-dlp.exe"),
            "--ignore-config",       # same behavior on every PC
            "--no-js-runtimes",      # then enable only our bundled Deno
            "--js-runtimes", f"deno:{tools / 'deno.exe'}",
            "--ffmpeg-location", str(tools),
            "--encoding", "utf-8",   # keeps non-English titles intact
            "--color", "never",
            "--socket-timeout", "30",
            *proxy,
            # Fewer requests: retry known extraction errors once (default is 3).
            "--extractor-retries", "1",
            *extra_args,             # options that belong to one source
            # A link with a video and a playlist gives the video, unless the
            # person chose the playlist. A pure playlist link gives its list.
            "--yes-playlist" if playlist else "--no-playlist",
            "--flat-playlist",       # list the videos, don't process them
        ]

    def build_info_command(
        self,
        url: str,
        connection: ConnectionMode = ConnectionMode.SYSTEM_PROXY,
        extra_args: tuple[str, ...] = (),
        playlist: bool = False,
    ) -> list[str]:
        return [
            *self._base_command(connection, extra_args, playlist),
            # One more than the limit, to know whether a list was cut.
            "--playlist-end", str(PLAYLIST_LIMIT + 1),
            "--dump-single-json",
            "--",                    # the URL can never be read as an option
            url,
        ]

    def build_download_command(self, request: DownloadRequest) -> list[str]:
        home, temp = output_folders(request)
        if request.name is None:
            # The id keeps different videos with the same title apart.
            template = "%(title).150B [%(id)s].%(ext)s"
        else:
            template = f"{sanitize_filename(request.name)}.%(ext)s"
        return [
            *self._base_command(request.connection, request.extra_args),
            "--paths", f"home:{home}",
            "--paths", f"temp:{temp}",
            "--output", template,
            "--windows-filenames",
            "--no-overwrites",
            "--continue",
            *(["--limit-rate", f"{self.rate_limit_kb}K"]
              if self.rate_limit_kb > 0 else []),
            "--retries", "5",
            "--fragment-retries", "5",
            "--retry-sleep", "exp=1:20",
            "--retry-sleep", "fragment:exp=1:20",
            "--abort-on-unavailable-fragments",  # never save a file with gaps
            *_format_args(request),
            "--newline",
            "--progress",
            "--progress-template",
            f"download:{_PROGRESS}%(progress.downloaded_bytes)s|"
            "%(progress.total_bytes)s|%(progress.total_bytes_estimate)s|"
            "%(progress.speed)s|%(progress.eta)s|%(info.format_id)s|"
            "%(progress.status)s",
            # Printed before any data arrives. Only IDs and sizes: no addresses.
            "--print", f"before_dl:{_MERGED}%(requested_formats.:.{{format_id,filesize}})j",
            "--print", f"before_dl:{_SINGLE}%(.{{format_id,filesize}})j",
            "--print", f"after_move:{_FINAL}%(filepath)s",
            "--no-simulate",         # --print must not turn this into a dry run
            "--no-quiet",
            "--",
            request.url,
        ]

    def download(
        self,
        request: DownloadRequest,
        on_progress: Callable[[Progress], None] = lambda progress: None,
        on_status: Callable[[str], None] = lambda message: None,
        stop: threading.Event | None = None,
        info_json: str | None = None,
        on_streams: Callable[[tuple[StreamPin, ...]], None] = lambda pins: None,
        resume: bool = False,
        fresh: bool = False,
        quick_server_retry: bool = True,
    ) -> DownloadResult:
        """Download one video. Raises EngineError, or ProcessStopped.

        info_json (VideoInfo.raw_json) lets the first attempt reuse details that
        were just read, instead of asking the website for them again.

        on_streams reports the streams yt-dlp chose. A request that already has
        streams only continues if the website still offers exactly those.
        fresh means a new download: leftover partial data is deleted, not continued.
        quick_server_retry=False skips the extra attempt after a server error.
        """
        request = _normalize(request)
        if request.name is not None and not sanitize_filename(request.name):
            raise EngineError(ErrorKind.FILE_PROBLEM, "That file name can't be used.")
        if any(c in str(request.folder) for c in "%$"):
            raise EngineError(ErrorKind.FILE_PROBLEM,
                              "Choose a folder whose path has no % or $.")
        self._check_tools()
        try:
            request.folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            log.exception("Could not create the download folder")
            raise EngineError(ErrorKind.FILE_PROBLEM, str(exc)) from exc

        if resume and not request.streams and has_partial_data(request):
            log.warning("Partial files exist, but not which streams made them")
            raise EngineError(ErrorKind.CANT_RESUME)
        if fresh and has_partial_data(request) and not self.discard_partial(request):
            raise EngineError(
                ErrorKind.FILE_PROBLEM,
                "Old partial files couldn't be deleted. Close any program using "
                "them.")
        _make_hidden_folder(request.folder / INCOMPLETE_DIR)

        sizes: dict[str, int | None] = {}  # expected size of each stream
        combiner = ProgressCombiner([])

        def combined(progress: Progress) -> None:
            on_progress(combiner.combine(progress))

        def remember(pins: tuple[StreamPin, ...]) -> None:
            nonlocal request, combiner
            combiner = ProgressCombiner(
                [(p.format_id, p.size or sizes.get(p.format_id)) for p in pins])
            if not request.streams:
                # A retry must continue with these, not choose again.
                request = replace(request, streams=pins)
                on_streams(pins)

        for attempt in range(1, MAX_ATTEMPTS + 1):
            log.info("Download attempt %d (%s, %s, max quality %s): %s",
                     attempt, request.connection.value, request.mode.value,
                     request.max_quality, request.url)
            saved_info: Path | None = None
            # Later attempts read the details again: media URLs can expire.
            details = info_json if attempt == 1 else None
            try:
                if request.streams:
                    if details is None:
                        on_status("Checking that the same streams are available...")
                        details = self.get_video_info(
                            request.url, request.connection, stop,
                            request.extra_args).raw_json
                    check_streams(details, request.streams)
                sizes.clear()
                sizes.update(_stream_sizes(details))
                combiner = ProgressCombiner([])
                command = self.build_download_command(request)
                if details:
                    saved_info = _write_temp_json(details)
                    command = [*command[:-2], "--load-info-json", str(saved_info)]
                log.debug("yt-dlp command: %s", " ".join(command))
                result = self._download_once(
                    command, combined, on_status, stop, remember)
                if _is_staged(request):
                    result = _deliver(request, result)
            except EngineError as exc:
                if request.streams and exc.kind is ErrorKind.FORMAT_UNAVAILABLE:
                    raise EngineError(ErrorKind.CANT_RESUME, exc.detail) from exc
                server = exc.kind is ErrorKind.SERVER_UNAVAILABLE
                if (exc.kind not in RETRYABLE or attempt == MAX_ATTEMPTS
                        or (server and not quick_server_retry)):
                    raise
                log.warning("Temporary failure (%s); retrying", exc.kind.name)
                problem = "Server or proxy unavailable" if server else "Network problem"
                on_status(f"{problem}. Trying again in "
                          f"{RETRY_DELAY_SECONDS} seconds...")
                if stop is None:
                    self._sleep(RETRY_DELAY_SECONDS)
                elif stop.wait(RETRY_DELAY_SECONDS):
                    raise ProcessStopped from None
            else:
                _remove_empty_dirs(request)
                log.info("Download finished, file is at: %s", result.path)
                return result
            finally:
                if saved_info is not None:
                    saved_info.unlink(missing_ok=True)
        raise AssertionError("unreachable")

    def find_existing(
        self,
        request: DownloadRequest,
        info_json: str,
        stop: threading.Event | None = None,
    ) -> Path | None:
        """The file this download would clash with, if it already exists.

        Works from details already read, without contacting the website. Returns
        None if there's no such file or the name can't be worked out; the
        download itself still never replaces a file unasked.
        """
        request = _normalize(request)
        if not request.folder.is_dir():
            return None
        saved_info = None
        try:
            self._check_tools()
            saved_info = _write_temp_json(info_json)
            command = self.build_name_command(request, saved_info)
            extra = () if stop is None else (stop,)
            result = self._runner(command, NAME_CHECK_TIMEOUT_SECONDS, *extra)
            name = expected_name(result.stdout, request.mode,
                                 request.output)
        except (EngineError, OSError, subprocess.TimeoutExpired):
            log.warning("The file name couldn't be checked in advance",
                        exc_info=True)
            return None
        finally:
            if saved_info is not None:
                saved_info.unlink(missing_ok=True)
        if name is None:
            log.warning("The file name couldn't be checked in advance (exit %s)",
                        result.returncode)
            return None
        target = request.folder / name
        return target if target.exists() else None

    def build_name_command(
        self, request: DownloadRequest, info_file: Path
    ) -> list[str]:
        """Ask yt-dlp only what the file would be called. Downloads nothing."""
        template = ("%(title).150B [%(id)s].%(ext)s" if request.name is None
                    else f"{sanitize_filename(request.name)}.%(ext)s")
        return [
            *self._base_command(ConnectionMode.SYSTEM_PROXY, request.extra_args),
            _NO_NETWORK_PROXY,
            "--paths", f"home:{request.folder}",
            "--output", template,
            "--windows-filenames",
            *_format_args(request),
            "--simulate",
            "--print", f"{_NAMECHECK}%(.{{ext,acodec,filename}})j",
            "--load-info-json", str(info_file),
        ]

    def discard_partial(self, request: DownloadRequest) -> bool:
        """Delete one download's partial files. Finished files are never touched."""
        folder = partial_dir(_normalize(request))
        try:
            if folder.exists():
                shutil.rmtree(folder)
        except OSError:
            log.exception("Could not delete partial files")
            return False
        try:
            folder.parent.rmdir()  # only succeeds when empty
        except OSError:
            pass
        log.info("Partial files deleted")
        return True

    def _download_once(
        self,
        command: list[str],
        on_progress: Callable[[Progress], None],
        on_status: Callable[[str], None],
        stop: threading.Event | None,
        on_streams: Callable[[tuple[StreamPin, ...]], None],
    ) -> DownloadResult:
        merged = False
        final_path: Path | None = None
        already_existed = False
        staged_path: Path | None = None
        blocked_move = False
        is_playlist = False
        recent: deque[str] = deque(maxlen=40)  # context for the log on failure
        errors: list[str] = []

        def handle(line: str) -> None:
            nonlocal final_path, already_existed, is_playlist, staged_path
            nonlocal blocked_move, merged
            if line.startswith(_PROGRESS):
                progress = parse_progress(line)
                if progress is not None:
                    on_progress(progress)
                return
            if line.startswith(_FINAL):
                final_path = Path(line.removeprefix(_FINAL))
                return
            if line.startswith(_MERGED):
                pins = parse_streams(line.removeprefix(_MERGED))
                if pins:
                    merged = True
                    on_streams(pins)
                return
            if line.startswith(_SINGLE):
                pins = parse_streams(line.removeprefix(_SINGLE))
                if pins and not merged:
                    on_streams(pins)
                return
            log.debug("yt-dlp output: %s", line)
            recent.append(line)
            if line.startswith(_PROBLEM_LINES) and any(
                    text in line.lower() for text in _TOO_MANY):
                # Raising here makes the streamer stop the whole process tree.
                log.error("Too many requests; stopped yt-dlp:\n%s",
                          "\n".join(recent))
                raise EngineError(ErrorKind.RATE_LIMITED, line)
            blocked = _BLOCKED_MOVE.search(line)
            if blocked and Path(blocked[1]).parent.name == STAGING_DIR:
                staged_path = Path(blocked[1])
                blocked_move = True
            if line.startswith("WARNING:"):
                log.warning("yt-dlp: %s", line.removeprefix("WARNING:").strip())
            elif line.startswith("ERROR:"):
                errors.append(line)
            elif line.startswith("[download] Destination:"):
                on_status("Downloading a stream...")
            elif line.startswith("[download] Resuming download at byte"):
                position = line.rsplit(" ", 1)[-1]
                if position.isdigit():
                    on_status(f"Resuming from {format_size(int(position))}...")
            elif line.startswith("[ExtractAudio]"):
                on_status("Saving the audio...")
            elif line.startswith("[Merger]"):
                on_status("Combining video and audio...")
            elif line.endswith("has already been downloaded"):
                # A finished partial stream (e.g. after a retry) doesn't count.
                if INCOMPLETE_DIR not in line:
                    already_existed = True
                else:
                    text = line.removeprefix("[download] ")
                    staged_path = Path(
                        text.removesuffix(" has already been downloaded"))
            elif line.startswith("[download] Downloading playlist:"):
                is_playlist = True

        try:
            extra = () if stop is None else (stop,)
            returncode = self._streamer(command, handle, IDLE_TIMEOUT_SECONDS, *extra)
        except subprocess.TimeoutExpired:
            log.error("No output for %s seconds; stopped", IDLE_TIMEOUT_SECONDS)
            raise EngineError(ErrorKind.TIMEOUT) from None
        except OSError as exc:
            log.exception("Could not run yt-dlp")
            raise EngineError(ErrorKind.TOOL_PROBLEM, str(exc)) from exc

        output = "\n".join(recent)
        if returncode != 0:
            kind = classify_download("\n".join(errors), output)
            log.error("Download failed (exit %s, %s):\n%s",
                      returncode, kind.name, output)
            raise EngineError(kind, errors[-1] if errors else "")
        if is_playlist:
            log.warning("Playlist link given; not supported yet")
            raise EngineError(ErrorKind.PLAYLIST)
        # While overwriting, a finished file can be waiting in the staging folder
        # (e.g. the old file was open in a player on the previous attempt).
        if ((final_path is None or blocked_move) and staged_path is not None
                and staged_path.parent.name == STAGING_DIR):
            final_path = staged_path
        if final_path is None and not already_existed:
            log.error("yt-dlp finished without reporting a file:\n%s", output)
            raise EngineError(ErrorKind.UNKNOWN, "No file was reported.")
        log.info("yt-dlp finished: %s (already existed: %s)",
                 final_path, already_existed)
        return DownloadResult(final_path, already_existed)

    def get_video_info(
        self,
        url: str,
        connection: ConnectionMode = ConnectionMode.SYSTEM_PROXY,
        stop: threading.Event | None = None,
        extra_args: tuple[str, ...] = (),
        playlist: bool = False,
    ) -> VideoInfo:
        """Read a video's details without downloading it. Raises EngineError.
        For a playlist link the error has kind PLAYLIST and carries the list."""
        url = validate_url(url)
        self._check_tools()
        log.info("Reading video details (%s): %s", connection.value, url)

        try:
            command = self.build_info_command(url, connection, extra_args, playlist)
            log.debug("yt-dlp command: %s", " ".join(command))
            extra = () if stop is None else (stop,)
            result = self._runner(command, INFO_TIMEOUT_SECONDS, *extra)
        except subprocess.TimeoutExpired:
            log.error("Timed out after %s seconds", INFO_TIMEOUT_SECONDS)
            raise EngineError(ErrorKind.TIMEOUT) from None
        except OSError as exc:
            log.exception("Could not start yt-dlp")
            raise EngineError(ErrorKind.TOOL_PROBLEM, str(exc)) from exc

        for line in result.stderr.splitlines():
            if line.startswith("WARNING:"):
                log.warning("yt-dlp: %s", line.removeprefix("WARNING:").strip())

        if result.returncode != 0:
            detail = result.stderr.strip()
            error_lines = [s for s in detail.splitlines() if s.startswith("ERROR:")]
            kind = classify("\n".join(error_lines) or detail)
            log.error("yt-dlp failed (exit %s, %s):\n%s",
                      result.returncode, kind.name, detail)
            raise EngineError(kind, error_lines[-1] if error_lines else detail)

        info = parse_video_info(result.stdout)
        log.info("Details read: id=%s, formats=%d", info.video_id, len(info.formats))
        return info


def _format_args(request: DownloadRequest) -> list[str]:
    """Which streams to download. yt-dlp's own ranking puts the original audio
    language first when the site says which one it is."""
    if request.streams:  # continue with exactly what was started
        args = ["--format", "+".join(p.format_id for p in request.streams)]
        if request.mode is DownloadMode.AUDIO_ONLY:
            args += ["--extract-audio", *_audio_args(request)]
        else:
            args += _container_args(request)
        return args
    if request.mode is DownloadMode.AUDIO_ONLY:
        # The best audio-only stream; if the site has none, the smallest video
        # that has sound. Without --audio-format, -x keeps the source's audio
        # codec (copying it out of the video).
        return ["--format", "ba/w", "--extract-audio", *_audio_args(request)]
    selector = "bv" if request.mode is DownloadMode.VIDEO_ONLY else "bv*+ba/b"
    args = ["--format", selector]
    sort = []
    if request.output == "mp4":
        # The streams most players accept: H.264 video, then AAC sound.
        sort.append("vcodec:h264")
    if request.max_quality is not None:
        # Prefer the best quality up to this; else the smallest available.
        sort.append(f"res:{request.max_quality}")
    elif request.output == "mp4":
        sort.append("res")
    if request.output == "mp4":
        sort.append("acodec:aac")
    if sort:
        args += ["--format-sort", ",".join(sort)]
    return args + _container_args(request)


def _container_args(request: DownloadRequest) -> list[str]:
    """Repackage the streams in MP4 or MKV (nothing is re-encoded). A stream
    that doesn't fit makes yt-dlp fail, which is shown to the person."""
    if request.output in ("mp4", "mkv"):
        return ["--merge-output-format", request.output,
                "--remux-video", request.output]
    return []


def _audio_args(request: DownloadRequest) -> list[str]:
    if request.output == "mp3":
        # Quality 0 is the best variable bit rate (about 245 kbps).
        return ["--audio-format", "mp3", "--audio-quality", "0"]
    if request.output in ("m4a", "opus"):
        # Values above 10 are a bit rate in kbps. Used only when re-encoding.
        return ["--audio-format", request.output, "--audio-quality", "192"]
    return []


def expected_name(output: str, mode: DownloadMode,
                  chosen: str = "original") -> str | None:
    """The final file name, from the name check's output."""
    for line in output.splitlines():
        if not line.startswith(_NAMECHECK):
            continue
        try:
            data = json.loads(line.removeprefix(_NAMECHECK))
            # Accept both Windows and other path separators.
            name = re.split(r"[\\/]", data["filename"])[-1]
        except (ValueError, KeyError, TypeError):
            return None
        if mode is not DownloadMode.AUDIO_ONLY:
            if chosen in ("mp4", "mkv") and name and "." in name:
                return f"{name.rsplit('.', 1)[0]}.{chosen}"
            return name or None
        # The audio is saved after downloading, which can change the extension.
        extension = chosen if chosen != "original" else str(data.get("ext") or "")
        if extension not in _KEPT_AUDIO:
            codec = str(data.get("acodec") or "")
            extension = next((ext for prefix, ext in _AUDIO_BY_CODEC
                              if codec.startswith(prefix)), "")
        if not extension or "." not in name:
            return None
        return f"{name.rsplit('.', 1)[0]}.{extension}"
    return None


def _stream_sizes(info_json: str | None) -> dict[str, int | None]:
    """Expected size of each stream, from the details (may be estimates)."""
    if not info_json:
        return {}
    try:
        info = parse_video_info(info_json)
    except (EngineError, TypeError, AttributeError):
        return {}
    return {f.format_id: f.size_bytes for f in info.formats}


def parse_streams(text: str) -> tuple[StreamPin, ...]:
    """Read the chosen-stream lines: one JSON object, or a list of them."""
    try:
        data = json.loads(text)
    except ValueError:  # yt-dlp writes "NA" when there is nothing to report
        return ()
    items = data if isinstance(data, list) else [data]
    pins = []
    for item in items:
        if not isinstance(item, dict) or not item.get("format_id"):
            return ()
        pins.append(StreamPin(str(item["format_id"]), item.get("filesize")))
    return tuple(pins)


def check_streams(info_json: str, pins: tuple[StreamPin, ...]) -> None:
    """Raise CANT_RESUME unless every started stream is still offered, with the
    same exact size where both are known. This lowers the risk of joining data
    from different files; it can't prove the data is identical."""
    try:
        data = json.loads(info_json)
        formats = {str(f.get("format_id")): f
                   for f in data.get("formats") or [data]}
    except (ValueError, AttributeError) as exc:
        raise EngineError(ErrorKind.TOOL_PROBLEM, "Unreadable output") from exc
    for pin in pins:
        found = formats.get(pin.format_id)
        if found is None:
            log.warning("Stream %s is no longer offered", pin.format_id)
            raise EngineError(ErrorKind.CANT_RESUME)
        size = found.get("filesize")
        if pin.size and size and size != pin.size:
            log.warning("Stream %s changed size: %s, was %s",
                        pin.format_id, size, pin.size)
            raise EngineError(ErrorKind.CANT_RESUME)


def has_partial_data(request: DownloadRequest) -> bool:
    folder = partial_dir(request)
    return folder.is_dir() and any(p.is_file() for p in folder.rglob("*"))


def _make_hidden_folder(folder: Path) -> None:
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log.exception("Could not create the partial-files folder")
        raise EngineError(ErrorKind.FILE_PROBLEM, str(exc)) from exc
    hide_folder(folder)


def _normalize(request: DownloadRequest) -> DownloadRequest:
    return replace(request, url=validate_url(request.url),
                   folder=request.folder.expanduser().resolve())


def partial_dir(request: DownloadRequest) -> Path:
    """Each link, type and quality gets its own folder for partial files, so a
    download can never resume from other data just because the names match."""
    # The type and quality are part of the key: partial video data must never be
    # continued with audio data, or with another quality's data.
    quality = (None if request.mode is DownloadMode.AUDIO_ONLY
               else request.max_quality)
    identity = f"{request.url}\n{request.mode.name}\n{quality}"
    key = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:12]
    return request.folder / INCOMPLETE_DIR / key


def _write_temp_json(text: str) -> Path:
    with tempfile.NamedTemporaryFile(
        "w", suffix=".info.json", delete=False, encoding="utf-8"
    ) as file:
        file.write(text)
    return Path(file.name)


def output_folders(request: DownloadRequest) -> tuple[Path, Path]:
    """Where yt-dlp puts the finished file, and where it puts partial files."""
    partial = partial_dir(request)
    if request.overwrite:
        # Download elsewhere first, so the old file survives until the new one
        # is complete.
        return partial / "overwrite" / STAGING_DIR, partial / "overwrite"
    if request.mode is DownloadMode.AUDIO_ONLY:
        # yt-dlp must never see the user's files here: with --extract-audio it
        # takes a same-named video for its download, converts it and deletes it.
        return partial / STAGING_DIR, partial
    return request.folder, partial


def _is_staged(request: DownloadRequest) -> bool:
    return request.overwrite or request.mode is DownloadMode.AUDIO_ONLY


def _deliver(request: DownloadRequest, result: DownloadResult) -> DownloadResult:
    """Move a finished staged file into the download folder. An old file is
    replaced only if the user chose to overwrite it."""
    staging, _ = output_folders(request)
    if result.path is None or result.path.parent != staging:
        log.error("Finished file was not where expected: %s", result.path)
        raise EngineError(ErrorKind.UNKNOWN, "The new file couldn't be found.")
    target = request.folder / result.path.name
    try:
        if request.overwrite:
            result.path.replace(target)
        elif target.exists():
            result.path.unlink(missing_ok=True)
            log.info("A file with this name already exists: %s", target)
            return DownloadResult(target, already_existed=True)
        else:
            result.path.rename(target)
    except OSError as exc:
        log.exception("Could not move the finished file")
        raise EngineError(
            ErrorKind.FILE_PROBLEM,
            "The finished file couldn't be moved into your folder. Close any "
            "program using a file with this name, then try again.") from exc
    return DownloadResult(target)


def _remove_empty_dirs(request: DownloadRequest) -> None:
    """Tidy this download's partial-files folders. Non-empty folders are kept."""
    home, temp = output_folders(request)
    partial = partial_dir(request)
    candidates = [home, temp] if _is_staged(request) else []
    for folder in (*candidates, partial, partial.parent):
        try:
            folder.rmdir()
        except OSError:
            pass


def parse_progress(line: str) -> Progress | None:
    parts = line.removeprefix(_PROGRESS).split("|")
    if len(parts) not in (5, 7):
        return None
    part_id, status = parts[5:] if len(parts) == 7 else ("NA", "NA")

    def number(text: str) -> float | None:
        try:
            return float(text)
        except ValueError:  # yt-dlp writes "NA" for unknown values
            return None

    downloaded, total, estimate, speed, eta = map(number, parts[:5])
    is_estimate = not total and bool(estimate)
    total = total or estimate
    return Progress(
        downloaded_bytes=None if downloaded is None else int(downloaded),
        total_bytes=None if not total else int(total),
        speed=speed,
        eta_seconds=None if eta is None else int(eta),
        total_is_estimate=is_estimate,
        part_id=None if part_id in ("NA", "") else part_id,
        finished=status == "finished",
    )


def parse_video_info(output: str) -> VideoInfo:
    try:
        data = json.loads(output)
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
    except ValueError as exc:
        log.error("yt-dlp returned unreadable output: %s", exc)
        raise EngineError(ErrorKind.TOOL_PROBLEM, "Unreadable output") from exc

    if data.get("_type") in ("playlist", "multi_video"):
        playlist = parse_playlist(data)
        log.info("Playlist read: %d videos", len(playlist.entries))
        raise EngineError(ErrorKind.PLAYLIST, playlist=playlist)

    # Some sites return a single format at the top level, with no "formats" list.
    raw_formats = data.get("formats") or [data]
    duration = data.get("duration")
    parsed = (_parse_format(raw, duration) for raw in raw_formats)
    formats = tuple(f for f in parsed if f is not None)
    return VideoInfo(
        video_id=str(data.get("id") or ""),
        title=data.get("title") or "Untitled",
        uploader=data.get("uploader") or data.get("channel"),
        duration_seconds=data.get("duration"),
        website=data.get("extractor_key") or data.get("extractor") or "Unknown",
        formats=formats,
        raw_json=output,
    )


_UNAVAILABLE_TITLES = {"[private video]": "Private video",
                       "[deleted video]": "Deleted video"}


def parse_playlist(data: dict) -> PlaylistInfo:
    """A playlist from yt-dlp's flat listing: titles, lengths and links only."""
    entries = []
    for raw in data.get("entries") or []:
        if not isinstance(raw, dict):
            continue
        video_id = str(raw.get("id") or "")
        title = str(raw.get("title") or "").strip()
        url = raw.get("url") or raw.get("webpage_url")
        if not url and video_id and str(raw.get("ie_key")) == "Youtube":
            url = f"https://www.youtube.com/watch?v={video_id}"
        reason = _UNAVAILABLE_TITLES.get(title.lower())
        if reason is None and raw.get("availability") == "private":
            reason = "Private video"
        if not str(url or "").startswith(("http://", "https://")):
            if reason is None:
                continue  # nothing to download and nothing to explain
            url = ""
        duration = raw.get("duration")
        entries.append(PlaylistEntry(
            position=len(entries) + 1, video_id=video_id or str(url),
            title=title or "Untitled", url=str(url),
            duration_seconds=duration if isinstance(duration, (int, float)) else None,
            unavailable=reason))
    return PlaylistInfo(
        playlist_id=str(data.get("id") or ""),
        title=str(data.get("title") or "Playlist"),
        entries=tuple(entries[:PLAYLIST_LIMIT]),
        more_than_limit=len(entries) > PLAYLIST_LIMIT)


def _estimated_size(raw: dict, duration: float | None) -> int | None:
    """Bitrate times duration, for sites that give no size (yt-dlp leaves it out
    for streaming manifests, where the bitrate is often a maximum)."""
    bitrate = raw.get("tbr")  # in kilobits per second
    if not duration:
        # A manifest may only give the length of each segment.
        parts = [p.get("duration") for p in raw.get("fragments") or []]
        timed = [d for d in parts[1:] if d]
        # The first entry can be a setup segment, which has no length.
        if parts and len(timed) >= len(parts) - 1:
            duration = sum(d for d in parts if d)
    if not bitrate or not duration:
        return None
    return int(duration * bitrate * 125)


def _parse_format(raw: dict, duration: float | None = None) -> FormatInfo | None:
    # In yt-dlp, "none" means the stream is absent; a missing value means unknown.
    vcodec, acodec = raw.get("vcodec"), raw.get("acodec")
    if vcodec == "none" and acodec == "none":
        return None  # e.g. storyboard preview images
    height = raw.get("height")
    has_video = vcodec != "none" and bool(vcodec or height)
    has_audio = acodec != "none" and bool(acodec)
    return FormatInfo(
        format_id=str(raw.get("format_id") or ""),
        extension=raw.get("ext") or "",
        height=height,
        fps=raw.get("fps"),
        has_video=has_video,
        has_audio=has_audio,
        size_bytes=(raw.get("filesize") or raw.get("filesize_approx")
                    or _estimated_size(raw, duration)),
        width=raw.get("width"),
        vcodec=vcodec,
        acodec=acodec,
        bitrate=raw.get("tbr"),
        language_preference=_rank(raw.get("language_preference")),
        source_quality=_rank(raw.get("quality")),
    )


def _rank(value: object) -> float:
    return value if isinstance(value, (int, float)) else -1
