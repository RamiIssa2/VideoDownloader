"""Plain data objects shared between the engine and (later) the UI."""

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class ConnectionMode(Enum):
    SYSTEM_PROXY = "system proxy"  # yt-dlp's default: follow system settings
    DIRECT = "direct"              # skip the proxy; may expose the real IP address


class DownloadMode(Enum):
    VIDEO_AUDIO = "video with audio"
    AUDIO_ONLY = "audio only"
    VIDEO_ONLY = "video without audio"


@dataclass(frozen=True)
class FormatInfo:
    format_id: str
    extension: str
    height: int | None
    fps: float | None
    has_video: bool
    has_audio: bool
    size_bytes: int | None
    width: int | None = None
    # yt-dlp's values: "none" means the stream is absent, None means unknown.
    vcodec: str | None = None
    acodec: str | None = None
    bitrate: float | None = None
    # How the site ranks this track; higher wins (original language is highest).
    language_preference: float = -1
    source_quality: float = -1

    @property
    def quality(self) -> int | None:
        """The "p" number. For vertical video that is the width: 1080x1920 is 1080p."""
        if self.width and self.height and self.width < self.height:
            return self.width
        return self.height


@dataclass(frozen=True)
class PlaylistEntry:
    """One video of a playlist, as the playlist listing gives it (no details)."""

    position: int                    # 1, 2, 3...
    video_id: str
    title: str
    url: str
    duration_seconds: float | None = None
    unavailable: str | None = None   # "Private video" / "Deleted video"


@dataclass(frozen=True)
class PlaylistItem:
    """A video of a playlist, ready to be added to the Downloads list."""

    source_id: str
    url: str
    title: str
    name: str                        # the file name (without extension)
    folder: Path
    mode: "DownloadMode"
    max_quality: int | None
    output: str
    connection: "ConnectionMode"
    playlist_id: str
    playlist_title: str
    position: int
    total: int
    # Details the person asked to read for this video, kept in memory only so
    # the download needn't ask again (see DownloadSession.prefetched).
    info: "VideoInfo | None" = field(default=None, repr=False, compare=False)
    info_read_at: float = 0.0
    overwrite: bool = False          # replace an existing file once complete


@dataclass(frozen=True)
class PlaylistInfo:
    playlist_id: str
    title: str
    entries: tuple[PlaylistEntry, ...]
    more_than_limit: bool = False    # the list was cut at the limit


@dataclass(frozen=True)
class VideoInfo:
    video_id: str
    title: str
    uploader: str | None
    duration_seconds: float | None
    website: str
    formats: tuple[FormatInfo, ...]
    # yt-dlp's full answer, so a download can reuse it. May contain signed URLs:
    # never log it or keep it on disk longer than needed.
    raw_json: str = field(default="", repr=False, compare=False)

    @property
    def video_qualities(self) -> list[int]:
        """Available video qualities, highest first."""
        return sorted(
            {f.quality for f in self.formats if f.has_video and f.quality},
            reverse=True,
        )

    @property
    def has_audio(self) -> bool:
        return any(f.has_audio for f in self.formats)


@dataclass(frozen=True)
class StreamPin:
    """One stream a download started with. Resuming must use the same one."""

    format_id: str
    size: int | None = None          # exact size, only if the site reports it


@dataclass(frozen=True)
class DownloadRequest:
    url: str
    folder: Path
    name: str | None = None          # without extension; None = use the title
    max_quality: int | None = None   # e.g. 720; None = best available
    connection: ConnectionMode = ConnectionMode.SYSTEM_PROXY
    extra_args: tuple[str, ...] = () # source-specific yt-dlp options
    overwrite: bool = False          # replace an existing file, once complete
    mode: DownloadMode = DownloadMode.VIDEO_AUDIO
    streams: tuple[StreamPin, ...] = ()  # empty until yt-dlp has chosen
    output: str = "original"         # the format to save as (core.output)

    @property
    def audio_mp3(self) -> bool:
        return self.output == "mp3"


@dataclass(frozen=True)
class PendingDownload:
    """The one unfinished download, as saved between runs of the app."""

    source_id: str
    title: str
    request: DownloadRequest


class RecordState(Enum):
    UNFINISHED = "unfinished"        # downloading or paused
    ERROR = "error"                  # unfinished, stopped by a problem
    COMPLETE = "complete"


@dataclass
class DownloadRecord:
    """One row of the Downloads page."""

    source_id: str
    title: str
    request: DownloadRequest
    state: RecordState = RecordState.UNFINISHED
    id: int | None = None
    error_kind: str | None = None    # an ErrorKind name
    error_detail: str = ""
    file_path: Path | None = None    # set when complete
    downloaded: int | None = None    # progress, kept for paused downloads
    total: int | None = None
    total_is_estimate: bool = False
    size: int | None = None          # of the finished file
    created: float = 0.0
    finished: float | None = None
    queue_pos: int = 0               # above 0: waiting in the queue, in this order
    renamed_from: str | None = None  # the name before "(1)" was added
    playlist_id: str | None = None   # set for the videos of a playlist
    playlist_title: str | None = None
    playlist_pos: int = 0            # the video's number in the playlist
    playlist_total: int = 0

    @property
    def is_unfinished(self) -> bool:
        return self.state is not RecordState.COMPLETE

    @property
    def file_name(self) -> str:
        if self.file_path is not None:
            return self.file_path.name
        return self.request.name or self.title

    @property
    def percent(self) -> float | None:
        if self.downloaded is None or not self.total:
            return None
        return min(100.0, 100.0 * self.downloaded / self.total)


@dataclass(frozen=True)
class Progress:
    downloaded_bytes: int | None
    total_bytes: int | None          # may be an estimate
    speed: float | None              # bytes per second
    eta_seconds: int | None
    total_is_estimate: bool = False
    part_id: str | None = None       # which stream this is about
    finished: bool = False           # that stream is complete

    @property
    def percent(self) -> float | None:
        if self.downloaded_bytes is None or not self.total_bytes:
            return None
        return min(100.0, 100.0 * self.downloaded_bytes / self.total_bytes)


@dataclass(frozen=True)
class DownloadResult:
    path: Path | None
    already_existed: bool = False
