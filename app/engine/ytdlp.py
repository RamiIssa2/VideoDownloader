"""Talk to yt-dlp.exe. Nothing outside the engine builds yt-dlp commands."""

import json
import logging
import subprocess
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from app.core.models import ConnectionMode, FormatInfo, VideoInfo
from app.engine.errors import EngineError, ErrorKind, classify
from app.engine.process import ProcessResult, run_process

log = logging.getLogger(__name__)

INFO_TIMEOUT_SECONDS = 180
REQUIRED_TOOLS = ("yt-dlp.exe", "ffmpeg.exe", "ffprobe.exe", "deno.exe")

Runner = Callable[[list[str], float], ProcessResult]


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
    def __init__(self, tools_dir: Path, runner: Runner = run_process) -> None:
        self._tools_dir = tools_dir
        self._runner = runner

    def _check_tools(self) -> None:
        missing = [n for n in REQUIRED_TOOLS if not (self._tools_dir / n).is_file()]
        if missing:
            raise EngineError(ErrorKind.TOOL_MISSING, ", ".join(missing))

    def build_info_command(
        self, url: str, connection: ConnectionMode = ConnectionMode.SYSTEM_PROXY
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
            # Fewer requests: retry known extraction errors once (default is 3)
            # and don't fetch YouTube's extra HLS stream lists. Trade-off: formats
            # offered only through HLS (e.g. some live streams) won't be listed.
            "--extractor-retries", "1",
            "--extractor-args", "youtube:skip=hls",
            "--no-playlist",         # video+playlist link: take the video
            "--flat-playlist",       # pure playlist link: answer quickly
            "--dump-single-json",
            "--",                    # the URL can never be read as an option
            url,
        ]

    def get_video_info(
        self, url: str, connection: ConnectionMode = ConnectionMode.SYSTEM_PROXY
    ) -> VideoInfo:
        """Read a video's details without downloading it. Raises EngineError."""
        url = validate_url(url)
        self._check_tools()
        log.info("Reading video details (%s): %s", connection.value, url)

        try:
            command = self.build_info_command(url, connection)
            result = self._runner(command, INFO_TIMEOUT_SECONDS)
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


def parse_video_info(output: str) -> VideoInfo:
    try:
        data = json.loads(output)
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
    except ValueError as exc:
        log.error("yt-dlp returned unreadable output: %s", exc)
        raise EngineError(ErrorKind.TOOL_PROBLEM, "Unreadable output") from exc

    if data.get("_type") in ("playlist", "multi_video"):
        log.warning("Playlist link given; not supported yet")
        raise EngineError(ErrorKind.PLAYLIST)

    # Some sites return a single format at the top level, with no "formats" list.
    raw_formats = data.get("formats") or [data]
    formats = tuple(f for f in map(_parse_format, raw_formats) if f is not None)
    return VideoInfo(
        video_id=str(data.get("id") or ""),
        title=data.get("title") or "Untitled",
        uploader=data.get("uploader") or data.get("channel"),
        duration_seconds=data.get("duration"),
        website=data.get("extractor_key") or data.get("extractor") or "Unknown",
        formats=formats,
    )


def _parse_format(raw: dict) -> FormatInfo | None:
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
        size_bytes=raw.get("filesize") or raw.get("filesize_approx"),
        width=raw.get("width"),
    )
