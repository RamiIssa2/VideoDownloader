"""Plain data objects shared between the engine and (later) the UI."""

from dataclasses import dataclass
from enum import Enum


class ConnectionMode(Enum):
    SYSTEM_PROXY = "system proxy"  # yt-dlp's default: follow system settings
    DIRECT = "direct"              # skip the proxy; may expose the real IP address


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

    @property
    def quality(self) -> int | None:
        """The "p" number. For vertical video that is the width: 1080x1920 is 1080p."""
        if self.width and self.height and self.width < self.height:
            return self.width
        return self.height


@dataclass(frozen=True)
class VideoInfo:
    video_id: str
    title: str
    uploader: str | None
    duration_seconds: float | None
    website: str
    formats: tuple[FormatInfo, ...]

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
