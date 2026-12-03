"""What is ticked in a playlist, which page is shown, and the names to use.
No UI code, so it can be tested.

Rules (approved for Milestone 6):
- Private and deleted videos can't be ticked. A video that appears again later
  in the list is shown as a repeat of the first one and can't be ticked.
- A video that is already waiting or running in the folder can't be ticked
  either. One that was downloaded before, or whose file is in the folder, is
  marked but can still be ticked for another copy.
- Videos are shown a page at a time.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from app.core.filenames import sanitize_filename
from app.core.models import (
    ConnectionMode,
    DownloadMode,
    PlaylistEntry,
    PlaylistInfo,
    PlaylistItem,
)

QUALITIES = (2160, 1440, 1080, 720, 480, 360)   # "best available up to"
DEFAULT_QUALITY = 1080
BIG_LIST = 30    # above this many ticked videos, say how long it takes


class Marker(Enum):
    IN_LIST = "Already in the list"
    DOWNLOADED = "Downloaded before"
    ELSEWHERE = "Downloaded in another folder"
    FILE = "File found"
    NEW = "New"


# Marks a video: given the entry and the playlist folder, say what is known.
MarkerFinder = Callable[[PlaylistEntry, Path], Marker | None]

# Videos ticked at first, and those left unticked.
_WANTED = (None, Marker.NEW, Marker.ELSEWHERE)
_SKIPPED = (Marker.DOWNLOADED, Marker.FILE)
_SKIPPED_OR_LISTED = (Marker.DOWNLOADED, Marker.FILE, Marker.IN_LIST)


@dataclass(frozen=True)
class PlaylistRow:
    entry: PlaylistEntry
    repeat_of: int | None        # the position of the first copy
    marker: Marker | None
    selectable: bool

    @property
    def note(self) -> str:
        """The short text shown at the end of the row."""
        if self.entry.unavailable:
            return self.entry.unavailable
        if self.repeat_of is not None:
            return f"Repeat of #{self.repeat_of}"
        return self.marker.value if self.marker else ""


def planned_name(position: int, total: int, title: str, video_id: str,
                 numbered: bool) -> str:
    """The file name (without extension) a playlist video is saved under."""
    base = sanitize_filename(title) or sanitize_filename(video_id) or f"video {position}"
    if not numbered:
        return base
    return f"{position:0{max(2, len(str(total)))}d} - {base}"


class PlaylistChoice:
    def __init__(self, info: PlaylistInfo, folder: Path, find_marker: MarkerFinder,
                 page_size: int = 15) -> None:
        self.info = info
        self._find_marker = find_marker
        self.page_size = max(1, page_size)
        self.page = 0
        self._names: dict[int, str] = {}
        self._rows: list[PlaylistRow] = []
        self._ticked: set[int] = set()
        self._touched: set[int] = set()   # ticked or unticked by hand
        self.set_folder(folder, reset_ticks=True)

    # ----- the rows -----

    def set_folder(self, folder: Path, reset_ticks: bool = False) -> None:
        """The playlist folder changed: markers are looked up again. Ticks stay,
        except for videos that can no longer be ticked."""
        self.folder = folder
        first: dict[str, int] = {}
        rows = []
        for entry in self.info.entries:
            repeat = None if not entry.video_id else first.get(entry.video_id)
            if entry.video_id and repeat is None:
                first[entry.video_id] = entry.position
            marker = None
            if entry.unavailable is None and repeat is None:
                marker = self._find_marker(entry, folder)
            selectable = (entry.unavailable is None and repeat is None
                          and marker is not Marker.IN_LIST)
            rows.append(PlaylistRow(entry, repeat, marker, selectable))
        before = {r.entry.position: r.marker for r in self._rows}
        self._rows = rows
        usable = {r.entry.position for r in rows if r.selectable}
        if reset_ticks:
            self._ticked = {r.entry.position for r in rows
                            if r.selectable and r.marker in _WANTED}
        else:
            self._ticked &= usable
            # The screen should match a fresh read: a video that is now marked
            # as downloaded or found is unticked; one that is no longer marked
            # is ticked again unless it was ticked or unticked by hand.
            for row in rows:
                position = row.entry.position
                was = before.get(position)
                if (row.marker in _SKIPPED and was != row.marker):
                    self._ticked.discard(position)
                elif (row.selectable and row.marker in _WANTED
                      and was in _SKIPPED_OR_LISTED and position not in self._touched):
                    self._ticked.add(position)

    @property
    def rows(self) -> list[PlaylistRow]:
        return self._rows

    # ----- pages -----

    @property
    def page_count(self) -> int:
        return max(1, math.ceil(len(self._rows) / self.page_size))

    def set_page_size(self, size: int) -> None:
        first = self.page * self.page_size
        self.page_size = max(1, size)
        self.page = min(first // self.page_size, self.page_count - 1)

    def go_to_page(self, page: int) -> None:
        self.page = max(0, min(page, self.page_count - 1))

    def page_rows(self) -> list[PlaylistRow]:
        start = self.page * self.page_size
        return self._rows[start:start + self.page_size]

    def page_text(self) -> str:
        total = len(self._rows)
        if not total:
            return ""
        start = self.page * self.page_size
        end = min(total, start + self.page_size)
        return f"Page {self.page + 1} of {self.page_count} · videos {start + 1}-{end} of {total}"

    # ----- ticking -----

    def is_ticked(self, position: int) -> bool:
        return position in self._ticked

    def tick(self, position: int, on: bool) -> None:
        row = next((r for r in self._rows if r.entry.position == position), None)
        if row is None or not row.selectable:
            return
        (self._ticked.add if on else self._discard)(position)
        self._touched.add(position)

    def _discard(self, position: int) -> None:
        self._ticked.discard(position)

    def select_all(self) -> None:
        """Every video that can be ticked, on every page, except those already
        downloaded or found in this folder (tick those by hand for a copy)."""
        self._set_ticks(lambda r: r.marker not in (Marker.DOWNLOADED, Marker.FILE))

    def select_none(self) -> None:
        self._set_ticks(lambda r: False)

    def select_new(self) -> None:
        """Only the videos with no mark, or marked as new or as downloaded in
        another folder."""
        self._set_ticks(lambda r: r.marker in _WANTED)

    def _set_ticks(self, wanted) -> None:
        self._ticked = {r.entry.position for r in self._rows
                        if r.selectable and wanted(r)}
        self._touched.clear()

    @property
    def selected_count(self) -> int:
        return len(self._ticked)

    @property
    def selectable_count(self) -> int:
        return sum(1 for r in self._rows if r.selectable)

    def counter_text(self) -> str:
        return f"{self.selected_count} of {len(self._rows)} selected"

    # ----- names -----

    def set_name(self, position: int, text: str) -> None:
        text = text.strip()
        default = self._entry(position).title
        if text and text != default:
            self._names[position] = text
        else:
            self._names.pop(position, None)

    def name_text(self, position: int) -> str:
        """What the name box shows: the video's own title unless changed."""
        return self._names.get(position, self._entry(position).title)

    def number_text(self, position: int) -> str:
        """The number put before the name when numbering is on, e.g. "03"."""
        return f"{position:0{max(2, len(str(len(self._rows))))}d}"

    def file_name(self, position: int, numbered: bool) -> str:
        entry = self._entry(position)
        return planned_name(position, len(self._rows), self.name_text(position),
                            entry.video_id, numbered)

    def _entry(self, position: int) -> PlaylistEntry:
        return self._rows[position - 1].entry

    # ----- what to add -----

    def items(
        self, source_id: str, folder: Path, mode: DownloadMode,
        max_quality: int | None, audio_mp3: bool, connection: ConnectionMode,
        numbered: bool,
    ) -> list[PlaylistItem]:
        """The ticked videos in playlist order, ready for the queue."""
        total = len(self._rows)
        return [
            PlaylistItem(
                source_id=source_id, url=row.entry.url, title=row.entry.title,
                name=self.file_name(row.entry.position, numbered), folder=folder,
                mode=mode,
                max_quality=None if mode is DownloadMode.AUDIO_ONLY else max_quality,
                audio_mp3=audio_mp3 and mode is DownloadMode.AUDIO_ONLY,
                connection=connection, playlist_id=self.info.playlist_id,
                playlist_title=self.info.title, position=row.entry.position,
                total=total)
            for row in self._rows if row.entry.position in self._ticked]


def minutes_text(count: int, gap_seconds: int) -> str | None:
    """"About 18 minutes ..." for a long selection; None for a short one."""
    if count <= BIG_LIST:
        return None
    minutes = math.ceil(count * gap_seconds / 60)
    return (f"About {minutes} minutes of waiting in total, because of the "
            f"{gap_seconds} s wait between downloads (plus the downloads "
            "themselves).")
