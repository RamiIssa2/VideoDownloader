"""Small saved preferences, stored as JSON outside the project folder."""

import json
import logging
from pathlib import Path

from app.core.output import AUDIO_FORMATS, VIDEO_FORMATS
from app.infra.paths import user_data_dir

log = logging.getLogger(__name__)


def default_settings_file() -> Path:
    return user_data_dir() / "settings.json"



class Settings:
    def __init__(self, path: Path) -> None:
        self._path = path
        # Not saved: a forgotten "shut down" must never act on a later day.
        self.after_queue = "nothing"        # nothing, close or shutdown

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
        """Back to the defaults: every saved setting is forgotten, except that the
        first-run guide was seen (it is shown again only from the Help page)."""
        self.after_queue = "nothing"
        keep = {"guide_seen": True} if self.guide_seen else {}
        if self.language != "en":
            keep["language"] = self.language      # a reset must not switch language
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._path.with_suffix(".tmp")
            temporary.write_text(json.dumps(keep), encoding="utf-8")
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

    # ----- first-run guide

    @property
    def language(self) -> str:
        """The language of the app ("en" or "ar"); takes effect at the next start."""
        value = self._read().get("language")
        return value if value in ("en", "ar") else "en"

    @language.setter
    def language(self, code: str) -> None:
        self._write("language", code if code in ("en", "ar") else "en")

    @property
    def tray_hint_seen(self) -> bool:
        return self._read().get("tray_hint_seen") is True

    @tray_hint_seen.setter
    def tray_hint_seen(self, value: bool) -> None:
        self._write("tray_hint_seen", bool(value))

    @property
    def guide_seen(self) -> bool:
        return self._read().get("guide_seen") is True

    @guide_seen.setter
    def guide_seen(self, value: bool) -> None:
        self._write("guide_seen", bool(value))

    # ----- yt-dlp update check

    @property
    def speed_limit(self) -> int:
        """Download speed limit in KB/s: 0 (no limit) or 300 to 2000, in steps
        of 100."""
        value = self._read().get("speed_limit")
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            return 0
        return min(2000, max(300, round(value / 100) * 100))

    @speed_limit.setter
    def speed_limit(self, kb: int) -> None:
        self._write("speed_limit", int(kb))

    @property
    def start_with_windows(self) -> bool:
        """Start the app when the person signs in to Windows (off by default).
        The Run entry itself is written by app.infra.autostart."""
        return self._read().get("start_with_windows") is True

    @start_with_windows.setter
    def start_with_windows(self, value: bool) -> None:
        self._write("start_with_windows", bool(value))

    @property
    def parallel_downloads(self) -> int:
        """How many downloads may run at the same time: 1 to 3 (default 1)."""
        value = self._read().get("parallel_downloads")
        if not isinstance(value, int) or isinstance(value, bool):
            return 1
        return min(3, max(1, value))

    @parallel_downloads.setter
    def parallel_downloads(self, count: int) -> None:
        self._write("parallel_downloads", int(count))

    @property
    def notify(self) -> bool:
        """Tell the person (a Windows notification) when the queue finished."""
        return self._read().get("notify") is True

    @notify.setter
    def notify(self, value: bool) -> None:
        self._write("notify", bool(value))

    @property
    def detailed_logs(self) -> bool:
        return self._read().get("detailed_logs") is True

    @detailed_logs.setter
    def detailed_logs(self, value: bool) -> None:
        self._write("detailed_logs", bool(value))

    @property
    def theme(self) -> str:
        """dark (the default), light, or system (follows Windows)."""
        value = self._read().get("theme")
        return value if value in ("dark", "light", "system") else "dark"

    @theme.setter
    def theme(self, value: str) -> None:
        self._write("theme", value if value in ("dark", "light", "system") else "dark")

    @property
    def text_size(self) -> str:
        value = self._read().get("text_size")
        return value if value in ("small", "normal", "large") else "normal"

    @text_size.setter
    def text_size(self, value: str) -> None:
        self._write("text_size",
                    value if value in ("small", "normal", "large") else "normal")

    @property
    def auto_update_check(self) -> bool:
        return self._read().get("auto_update_check") is True      # off at first

    @auto_update_check.setter
    def auto_update_check(self, value: bool) -> None:
        self._write("auto_update_check", bool(value))

    @property
    def update_gap(self) -> str:
        value = self._read().get("update_gap")
        return value if value in ("day", "week", "month") else "day"

    @update_gap.setter
    def update_gap(self, value: str) -> None:
        self._write("update_gap", value if value in ("day", "week", "month") else "day")

    @property
    def update_direct(self) -> bool:
        """Check over the Direct connection (else the system proxy)."""
        return self._read().get("update_direct") is True

    @update_direct.setter
    def update_direct(self, value: bool) -> None:
        self._write("update_direct", bool(value))

    @property
    def last_update_check(self) -> float:
        value = self._read().get("last_update_check")
        return float(value) if isinstance(value, (int, float)) else 0.0

    @last_update_check.setter
    def last_update_check(self, value: float) -> None:
        self._write("last_update_check", float(value))

    @property
    def known_update(self) -> str:
        """The newer yt-dlp version found by the last check, or ""."""
        value = self._read().get("known_update")
        return value if isinstance(value, str) else ""

    @known_update.setter
    def known_update(self, value: str) -> None:
        self._write("known_update", value or "")

    @property
    def known_app_update(self) -> str:
        """The newer app version found by the last check, or ""."""
        value = self._read().get("known_app_update")
        return value if isinstance(value, str) else ""

    @known_app_update.setter
    def known_app_update(self, value: str) -> None:
        self._write("known_app_update", value or "")

    # ----- folders: recent ones, a default per source, the last used per source

    MAX_RECENT_FOLDERS = 5

    @property
    def recent_folders(self) -> list[str]:
        """The folders used last, newest first (at most five)."""
        value = self._read().get("recent_folders")
        if not isinstance(value, list):
            return []
        return [v for v in value if isinstance(v, str) and v][:self.MAX_RECENT_FOLDERS]

    def existing_recent_folders(self) -> list[str]:
        """The recent folders that still exist, for the dropdowns."""
        return [f for f in self.recent_folders if Path(f).is_dir()]

    def default_folder(self, source_id: str) -> str | None:
        """The folder chosen as this source's default; None: the last used one."""
        value = self._dict("default_folders").get(source_id)
        return value if isinstance(value, str) and value else None

    def set_default_folder(self, source_id: str, folder: str | None) -> None:
        chosen = self._dict("default_folders")
        if folder:
            chosen[source_id] = str(Path(folder))     # one spelling: C:\a\b
        else:
            chosen.pop(source_id, None)
        self._write("default_folders", chosen)

    def last_folder(self, source_id: str) -> Path | None:
        value = self._dict("last_folders").get(source_id)
        return Path(value) if isinstance(value, str) and value else None

    def folder_for(self, source_id: str) -> Path:
        """Where a new download of this source starts: its default folder if one
        was chosen, else the folder it used last, else the folder that was in
        use before folders were kept per source."""
        chosen = self.default_folder(source_id)
        if chosen:
            return Path(chosen)
        return self.last_folder(source_id) or self.download_folder

    def folder_key(self, source_id: str) -> tuple:
        """Changes whenever the folder a new download starts in changes."""
        return (self.default_folder(source_id), str(self.last_folder(source_id)))

    def remember_folder(self, source_id: str, folder: Path) -> None:
        """A download or playlist went to this folder: it is now the last used
        one of the source and the newest of the recent folders."""
        last = self._dict("last_folders")
        last[source_id] = str(Path(folder))
        self._write("last_folders", last)
        text = str(Path(folder))
        recent = [text] + [f for f in self.recent_folders
                           if f.casefold() != text.casefold()]
        self._write("recent_folders", recent[:self.MAX_RECENT_FOLDERS])

    def add_recent_folder(self, folder: Path) -> None:
        text = str(Path(folder))
        recent = [text] + [f for f in self.recent_folders
                           if f.casefold() != text.casefold()]
        self._write("recent_folders", recent[:self.MAX_RECENT_FOLDERS])

    def _dict(self, key: str) -> dict:
        value = self._read().get(key)
        return dict(value) if isinstance(value, dict) else {}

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
        """Wait between downloads from the same website (0 = off, up to 55 s,
        default 10)."""
        return self._number("gap_seconds", 10, 0, 55)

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
