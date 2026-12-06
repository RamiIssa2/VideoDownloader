"""Small saved preferences, stored as JSON outside the project folder."""

import json
import logging
import os
from pathlib import Path

from app.core.output import AUDIO_FORMATS, VIDEO_FORMATS

log = logging.getLogger(__name__)


def default_settings_file() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / ".config"
    return root / "VideoDownloader" / "settings.json"


class Settings:
    def __init__(self, path: Path) -> None:
        self._path = path

    def _read(self) -> dict:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            log.warning("Settings file couldn't be read; using defaults")
            return {}
        return data if isinstance(data, dict) else {}

    def reset(self) -> None:
        """Back to the defaults: every saved setting is forgotten."""
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._path.with_suffix(".tmp")
            temporary.write_text("{}", encoding="utf-8")
            temporary.replace(self._path)
        except OSError:
            log.warning("Settings couldn't be reset", exc_info=True)

    def _write(self, key: str, value: object) -> None:
        data = {**self._read(), key: value}
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._path.with_suffix(".tmp")
            temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
            temporary.replace(self._path)  # never leaves a half-written file
        except OSError:
            log.warning("Settings couldn't be saved", exc_info=True)

    @property
    def download_folder(self) -> Path:
        value = self._read().get("download_folder")
        if isinstance(value, str) and value:
            return Path(value)
        return Path.home() / "Downloads"

    @download_folder.setter
    def download_folder(self, folder: Path) -> None:
        self._write("download_folder", str(folder))

    @property
    def last_source(self) -> str:
        value = self._read().get("last_source")
        return value if isinstance(value, str) else ""

    @last_source.setter
    def last_source(self, source_id: str) -> None:
        self._write("last_source", source_id)

    @property
    def auto_retry(self) -> bool:
        # Off unless explicitly turned on.
        return self._read().get("auto_retry") is True

    @auto_retry.setter
    def auto_retry(self, enabled: bool) -> None:
        self._write("auto_retry", bool(enabled))

    @property
    def audio_mp3(self) -> bool:
        # On unless explicitly turned off.
        return self._read().get("audio_mp3") is not False

    @audio_mp3.setter
    def audio_mp3(self, enabled: bool) -> None:
        self._write("audio_mp3", bool(enabled))

    @property
    def audio_format(self) -> str:
        """The format audio-only downloads start with. Settings saved by earlier
        versions only know the MP3 checkbox."""
        value = self._read().get("audio_format")
        if value in AUDIO_FORMATS:
            return value
        return "mp3" if self.audio_mp3 else "original"

    @audio_format.setter
    def audio_format(self, value: str) -> None:
        self._write("audio_format", value if value in AUDIO_FORMATS else "mp3")

    @property
    def video_format(self) -> str:
        value = self._read().get("video_format")
        return value if value in VIDEO_FORMATS else "original"

    @video_format.setter
    def video_format(self, value: str) -> None:
        self._write("video_format", value if value in VIDEO_FORMATS else "original")

    def _number(self, key: str, default: int, low: int, high: int) -> int:
        value = self._read().get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return max(low, min(high, value))
        return default

    @property
    def gap_seconds(self) -> int:
        """Wait between downloads from the same website (10-120, default 30)."""
        return self._number("gap_seconds", 30, 10, 120)

    @gap_seconds.setter
    def gap_seconds(self, seconds: int) -> None:
        self._write("gap_seconds", int(seconds))

    @property
    def playlist_page_size(self) -> int:
        """Videos shown on one page of a playlist (5-50, default 15)."""
        return self._number("playlist_page_size", 15, 5, 50)

    @playlist_page_size.setter
    def playlist_page_size(self, count: int) -> None:
        self._write("playlist_page_size", int(count))

    @property
    def details_wait(self) -> bool:
        """Wait a few seconds between reading videos' details (default: yes)."""
        value = self._read().get("details_wait")
        return value if isinstance(value, bool) else True

    @details_wait.setter
    def details_wait(self, enabled: bool) -> None:
        self._write("details_wait", bool(enabled))

    @property
    def folded_groups(self) -> list[int]:
        """The playlist groups folded in the Downloads list (by their key)."""
        value = self._read().get("folded_groups")
        if isinstance(value, list):
            return [v for v in value if isinstance(v, int) and not isinstance(v, bool)]
        return []

    @folded_groups.setter
    def folded_groups(self, keys) -> None:
        self._write("folded_groups", sorted(int(k) for k in keys))

    @property
    def keep_history(self) -> bool:
        # On unless explicitly turned off.
        return self._read().get("keep_history") is not False

    @keep_history.setter
    def keep_history(self, keep: bool) -> None:
        self._write("keep_history", bool(keep))

    @property
    def youtube_remember_direct(self) -> bool:
        # Only an explicit true turns it on.
        return self._read().get("youtube_remember_direct") is True

    @youtube_remember_direct.setter
    def youtube_remember_direct(self, remember: bool) -> None:
        self._write("youtube_remember_direct", bool(remember))
