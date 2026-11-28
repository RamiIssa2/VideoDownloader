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

    @property
    def download_folder(self) -> Path:
        value = self._read().get("download_folder")
        if isinstance(value, str) and value:
            return Path(value)
        return Path.home() / "Downloads"

    @download_folder.setter
    def download_folder(self, folder: Path) -> None:
        data = {**self._read(), "download_folder": str(folder)}
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._path.with_suffix(".tmp")
            temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
            temporary.replace(self._path)  # never leaves a half-written file
        except OSError:
            log.warning("Settings couldn't be saved", exc_info=True)
