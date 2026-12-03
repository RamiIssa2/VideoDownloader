"""Remembers which videos each playlist had when it was last read, so a video
added to the playlist since then can be marked "New". Kept on this PC only:
playlist ids, video ids and nothing else."""

import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)

MAX_PLAYLISTS = 100


class SeenPlaylists:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path          # None: remembered only while the app runs
        self._data: dict[str, list[str]] = {}
        if path is not None:
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self._data = {str(k): [str(i) for i in v]
                                  for k, v in loaded.items() if isinstance(v, list)}
            except (OSError, ValueError):
                pass

    def update(self, playlist_id: str, video_ids: list[str]) -> set[str] | None:
        """Remember the videos now in the playlist. Returns the ones it had the
        last time, or None if this playlist was never read before."""
        if not playlist_id:
            return None
        before = self._data.pop(playlist_id, None)
        self._data[playlist_id] = list(video_ids)   # newest read goes last
        while len(self._data) > MAX_PLAYLISTS:
            del self._data[next(iter(self._data))]
        self._save()
        return None if before is None else set(before)

    def _save(self) -> None:
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._path.with_suffix(".tmp")
            temporary.write_text(json.dumps(self._data), encoding="utf-8")
            temporary.replace(self._path)
        except OSError:
            log.warning("The list of known playlists couldn't be saved", exc_info=True)
