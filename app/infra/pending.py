"""Save the one unfinished download, so it survives closing the app.

Saved: the link the user pasted, the folder, name and choices, and the IDs and
sizes of the chosen streams. Never saved: media addresses or cookies.
"""

import json
import logging
from pathlib import Path

from app.core.models import (
    ConnectionMode,
    DownloadMode,
    DownloadRequest,
    PendingDownload,
    StreamPin,
)

log = logging.getLogger(__name__)

_VERSION = 1


class PendingStore:
    def __init__(self, path: Path) -> None:
        self._path = path

    def save(self, pending: PendingDownload) -> None:
        request = pending.request
        data = {
            "version": _VERSION,
            "source_id": pending.source_id,
            "title": pending.title,
            "url": request.url,
            "folder": str(request.folder),
            "name": request.name,
            "mode": request.mode.name,
            "max_quality": request.max_quality,
            "connection": request.connection.name,
            "overwrite": request.overwrite,
            "streams": [[p.format_id, p.size] for p in request.streams],
            "output": request.output,
            "audio_mp3": request.audio_mp3,
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._path.with_suffix(".tmp")
            temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
            temporary.replace(self._path)  # never leaves a half-written file
        except OSError:
            log.warning("The unfinished download couldn't be saved", exc_info=True)

    def load(self) -> PendingDownload | None:
        """The saved download, without source options (the app adds those)."""
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if data["version"] != _VERSION:
                raise ValueError("unknown version")
            quality = data["max_quality"]
            name = data["name"]
            texts = [data["url"], data["folder"], data["source_id"], data["title"]]
            if not all(isinstance(t, str) for t in texts) or not all(texts[:3]):
                raise ValueError("missing text")
            if not data["url"].startswith(("http://", "https://")):
                raise ValueError("not a web link")
            if not (name is None or isinstance(name, str)):
                raise ValueError("bad name")
            if not (quality is None or isinstance(quality, int)):
                raise ValueError("bad quality")
            if not isinstance(data["overwrite"], bool):
                raise ValueError("bad overwrite")
            request = DownloadRequest(
                url=data["url"],
                folder=Path(data["folder"]),
                name=name,
                max_quality=quality,
                connection=ConnectionMode[data["connection"]],
                overwrite=data["overwrite"],
                mode=DownloadMode[data["mode"]],
                streams=tuple(StreamPin(str(i), s) for i, s in data["streams"]),
                output=_output(data),
            )
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError):
            log.warning("The saved download couldn't be read; ignoring it",
                        exc_info=True)
            return None
        return PendingDownload(data["source_id"], data["title"], request)

    def clear(self) -> None:
        try:
            self._path.unlink(missing_ok=True)
        except OSError:
            log.warning("The saved download couldn't be removed", exc_info=True)


def _output(data: dict) -> str:
    """The saved format; older files only know whether MP3 was wanted."""
    value = data.get("output")
    if isinstance(value, str) and value:
        return value
    return "mp3" if data.get("audio_mp3") is True else "original"
