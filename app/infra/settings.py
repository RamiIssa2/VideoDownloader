"""Small saved preferences, stored as JSON outside the project folder."""

import json
import logging
import os
from pathlib import Path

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
