"""The Downloads list, saved in a small SQLite database on this PC.

Saved: the link the user pasted, names, folder and choices, stream IDs and sizes,
progress and results. Never saved: media addresses, cookies or thumbnails.
"""

import json
import logging
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

from app.core.models import (
    ConnectionMode,
    DownloadMode,
    DownloadRecord,
    DownloadRequest,
    RecordState,
    StreamPin,
)

log = logging.getLogger(__name__)

_COLUMNS = (
    "source_id", "title", "url", "folder", "name", "mode", "max_quality",
    "connection", "overwrite", "streams", "state", "error_kind", "error_detail",
    "file_path", "downloaded", "total", "total_is_estimate", "size", "created",
    "finished", "queue_pos", "renamed_from", "audio_mp3", "output_format",
    "playlist_id", "playlist_title", "playlist_pos", "playlist_total",
)
_CREATE = (
    "CREATE TABLE IF NOT EXISTS downloads ("
    "id INTEGER PRIMARY KEY AUTOINCREMENT, source_id TEXT, title TEXT, "
    "url TEXT, folder TEXT, name TEXT, mode TEXT, max_quality INTEGER, "
    "connection TEXT, overwrite INTEGER, streams TEXT, state TEXT, "
    "error_kind TEXT, error_detail TEXT, file_path TEXT, downloaded INTEGER, "
    "total INTEGER, total_is_estimate INTEGER, size INTEGER, created REAL, "
    "finished REAL, queue_pos INTEGER DEFAULT 0, renamed_from TEXT, "
    "audio_mp3 INTEGER DEFAULT 0, playlist_id TEXT, playlist_title TEXT, "
    "playlist_pos INTEGER DEFAULT 0, playlist_total INTEGER DEFAULT 0, "
    "output_format TEXT)"
)


class HistoryStore:
    """Opens the database for each operation, so any thread may call it."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        try:
            self._create()
        except sqlite3.OperationalError:  # e.g. locked: leave the file alone
            log.warning("The download history can't be opened", exc_info=True)
        except sqlite3.DatabaseError:  # not a usable database: keep a copy
            log.warning("The download history is damaged; starting a new one",
                        exc_info=True)
            try:
                path.replace(path.with_name(path.name + ".damaged"))
                self._create()
            except (OSError, sqlite3.Error):
                log.warning("A new history couldn't be created", exc_info=True)
        except OSError:
            log.warning("The download history can't be created", exc_info=True)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path, timeout=5)

    def _create(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.execute(_CREATE)
            # Lists made by earlier versions lack the newer columns.
            have = {row[1] for row in db.execute("PRAGMA table_info(downloads)")}
            for column, kind in (("queue_pos", "INTEGER DEFAULT 0"),
                                 ("renamed_from", "TEXT"),
                                 ("audio_mp3", "INTEGER DEFAULT 0"),
                                 ("playlist_id", "TEXT"),
                                 ("playlist_title", "TEXT"),
                                 ("playlist_pos", "INTEGER DEFAULT 0"),
                                 ("playlist_total", "INTEGER DEFAULT 0"),
                                 ("output_format", "TEXT")):
                if column not in have:
                    db.execute(f"ALTER TABLE downloads ADD COLUMN {column} {kind}")

    def save(self, record: DownloadRecord) -> bool:
        """Add or update a record. A new one gets its id. False if not saved."""
        if record.id is not None and record.id < 0:
            return False  # a temporary id: it must not change while in use
        request = record.request
        values = (
            record.source_id, record.title, request.url, str(request.folder),
            request.name, request.mode.name, request.max_quality,
            request.connection.name, int(request.overwrite),
            json.dumps([[p.format_id, p.size] for p in request.streams]),
            record.state.name, record.error_kind, record.error_detail,
            None if record.file_path is None else str(record.file_path),
            record.downloaded, record.total, int(record.total_is_estimate),
            record.size, record.created, record.finished, record.queue_pos,
            record.renamed_from, int(request.audio_mp3), request.output,
            record.playlist_id, record.playlist_title, record.playlist_pos,
            record.playlist_total,
        )
        columns = ", ".join(_COLUMNS)
        marks = ", ".join("?" * len(_COLUMNS))
        try:
            with self._lock, closing(self._connect()) as db, db:
                if record.id is None:
                    cursor = db.execute(
                        f"INSERT INTO downloads ({columns}) VALUES ({marks})",
                        values)
                    record.id = cursor.lastrowid
                else:
                    db.execute(
                        f"INSERT OR REPLACE INTO downloads (id, {columns}) "
                        f"VALUES (?, {marks})", (record.id, *values))
        except sqlite3.Error:
            log.warning("The download list couldn't be saved", exc_info=True)
            return False
        return True

    def delete(self, record_id: int) -> None:
        try:
            with self._lock, closing(self._connect()) as db, db:
                db.execute("DELETE FROM downloads WHERE id = ?", (record_id,))
        except sqlite3.Error:
            log.warning("A history entry couldn't be removed", exc_info=True)

    def load(self) -> list[DownloadRecord]:
        """All records, newest first. Unreadable ones are skipped."""
        try:
            with self._lock, closing(self._connect()) as db:
                db.row_factory = sqlite3.Row
                rows = db.execute(
                    "SELECT * FROM downloads ORDER BY created DESC, id DESC"
                ).fetchall()
        except sqlite3.Error:
            log.warning("The download history couldn't be read", exc_info=True)
            return []
        records = []
        for row in rows:
            try:
                records.append(_record(row))
            except (ValueError, KeyError, TypeError):
                log.warning("Skipped an unreadable history entry (%s)", row["id"])
        return records


def _record(row: sqlite3.Row) -> DownloadRecord:
    url = row["url"]
    if not url.startswith(("http://", "https://")) or not row["folder"]:
        raise ValueError("not a download")
    request = DownloadRequest(
        url=url,
        folder=Path(row["folder"]),
        name=row["name"],
        max_quality=row["max_quality"],
        connection=ConnectionMode[row["connection"]],
        overwrite=bool(row["overwrite"]),
        mode=DownloadMode[row["mode"]],
        streams=tuple(StreamPin(str(i), s) for i, s in json.loads(row["streams"])),
        output=row["output_format"]
        or ("mp3" if row["audio_mp3"] else "original"),
    )
    return DownloadRecord(
        id=row["id"],
        source_id=row["source_id"],
        title=str(row["title"]),
        request=request,
        state=RecordState[row["state"]],
        error_kind=row["error_kind"],
        error_detail=row["error_detail"] or "",
        file_path=Path(row["file_path"]) if row["file_path"] else None,
        downloaded=row["downloaded"],
        total=row["total"],
        total_is_estimate=bool(row["total_is_estimate"]),
        size=row["size"],
        created=float(row["created"] or 0),
        finished=row["finished"],
        queue_pos=int(row["queue_pos"] or 0),
        renamed_from=row["renamed_from"],
        playlist_id=row["playlist_id"],
        playlist_title=row["playlist_title"],
        playlist_pos=int(row["playlist_pos"] or 0),
        playlist_total=int(row["playlist_total"] or 0),
    )
