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
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path

from app.i18n import t
from app.core.filenames import sanitize_filename
from app.core.formatting import format_size
from app.core.naming import name_in_use
from app.core.output import LABELS, default_for, extension, formats_for, valid_for
from app.core.selection import available_modes, estimate_size, qualities
from app.core.models import (
    ConnectionMode,
    DownloadMode,
    PlaylistEntry,
    PlaylistInfo,
    PlaylistItem,
    VideoInfo,
)

QUALITIES = (2160, 1440, 1080, 720, 480, 360, 240, 144)   # "best available up to"
DEFAULT_QUALITY = 1080
BIG_LIST = 30    # above this many ticked videos, say how long it takes
BEST = 0         # a video's own quality choice: the best available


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
            return t("Repeat of #{}").format(self.repeat_of)
        return t(self.marker.value) if self.marker else ""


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
        # Choices for single videos; a video without one follows the list.
        self._modes: dict[int, DownloadMode] = {}
        self._caps: dict[int, int] = {}              # a height, or BEST
        self._outputs: dict[int, str] = {}           # a format (core.output)
        self._details: dict[int, tuple[VideoInfo, float]] = {}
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
        return t("Page {} of {} · videos {}-{} of {}").format(
            self.page + 1, self.page_count, start + 1, end, total)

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

    # ----- one video's own type and quality, and its details -----

    def set_mode(self, position: int, mode: DownloadMode | None) -> None:
        """None: follow the list."""
        if mode is None:
            self._modes.pop(position, None)
        else:
            self._modes[position] = mode

    def mode_of(self, position: int) -> DownloadMode | None:
        return self._modes.get(position)

    def set_cap(self, position: int, cap: int | None) -> None:
        """A height, BEST for the best available, None: follow the list."""
        if cap is None:
            self._caps.pop(position, None)
        else:
            self._caps[position] = cap

    def cap_of(self, position: int) -> int | None:
        return self._caps.get(position)

    def set_output(self, position: int, output: str | None) -> None:
        """A format for this video; None: same as the list."""
        if output is None:
            self._outputs.pop(position, None)
        else:
            self._outputs[position] = output

    def output_of(self, position: int) -> str | None:
        return self._outputs.get(position)

    def effective_output(self, position: int, list_mode: DownloadMode,
                         list_output: str, audio_default: str = "mp3") -> str:
        """The format this video is saved as: its own choice if it suits its
        type, else the list's choice when the type is the list's, else the
        default for its type."""
        mode = self._modes.get(position, list_mode)
        own = self._outputs.get(position)
        if own in formats_for(mode):
            return own
        if mode is list_mode:
            return valid_for(mode, list_output)
        return default_for(mode, audio_default)

    def set_details(self, position: int, info: VideoInfo,
                    read_at: float | None = None) -> None:
        self._details[position] = (info, time.time() if read_at is None else read_at)
        # A choice the video doesn't offer is dropped.
        mode = self._modes.get(position)
        if mode is not None and mode not in available_modes(info):
            del self._modes[position]
        cap = self._caps.get(position)
        if cap not in (None, BEST) and cap not in info.video_qualities:
            del self._caps[position]

    def details_of(self, position: int) -> VideoInfo | None:
        found = self._details.get(position)
        return found[0] if found else None

    def effective(self, position: int, list_mode: DownloadMode,
                  list_cap: int | None) -> tuple[DownloadMode, int | None]:
        """The type and quality limit this video will be downloaded with."""
        mode = self._modes.get(position, list_mode)
        cap = self._caps.get(position)
        if cap is None:
            cap = list_cap
        elif cap == BEST:
            cap = None
        return mode, (None if mode is DownloadMode.AUDIO_ONLY else cap)

    def describe(self, position: int, list_mode: DownloadMode,
                 list_cap: int | None, list_output: str = "original",
                 audio_default: str = "mp3") -> str:
        """What was read about the video, for the line under its options."""
        info = self.details_of(position)
        if info is None:
            return ""
        mode, cap = self.effective(position, list_mode, list_cap)
        output = self.effective_output(position, list_mode, list_output,
                                       audio_default)
        return describe_details(info, mode, cap, output)

    # ----- what to add -----

    def items(
        self, source_id: str, folder: Path, mode: DownloadMode,
        max_quality: int | None, output: str, connection: ConnectionMode,
        numbered: bool, audio_default: str = "mp3",
    ) -> list[PlaylistItem]:
        """The ticked videos in playlist order, ready for the queue. A video
        with its own type or quality uses it; the others use the list's."""
        total = len(self._rows)
        items = []
        for row in self._rows:
            position = row.entry.position
            if position not in self._ticked:
                continue
            video_mode, video_cap = self.effective(position, mode, max_quality)
            found = self._details.get(position)
            items.append(PlaylistItem(
                source_id=source_id, url=row.entry.url, title=row.entry.title,
                name=self.file_name(position, numbered), folder=folder,
                mode=video_mode, max_quality=video_cap,
                output=self.effective_output(position, mode, output,
                                             audio_default),
                connection=connection, playlist_id=self.info.playlist_id,
                playlist_title=self.info.title, position=position, total=total,
                info=found[0] if found else None,
                info_read_at=found[1] if found else 0.0))
        return items


def effective_quality(info: VideoInfo, mode: DownloadMode,
                      cap: int | None) -> int | None:
    """The height a video is downloaded at for a limit (None: best available):
    the best up to the limit, or the lowest if all are above it."""
    heights = qualities(info, mode)
    if not heights:
        return None
    if cap is None:
        return heights[0]
    return next((h for h in heights if h <= cap), heights[-1])


def describe_details(info: VideoInfo, mode: DownloadMode, cap: int | None,
                     output: str = "original") -> str:
    """"Qualities: 1080p, 720p · about 85.0 MiB (1080p, video with audio, MP4)".
    The format is named when it isn't Original."""
    heights = qualities(info, mode)
    parts = []
    if heights:
        parts.append(t("Qualities: {}").format(", ".join(f"{h}p" for h in heights)))
    size = estimate_size(info, mode, effective_quality(info, mode, cap), output)
    chosen = effective_quality(info, mode, cap)
    what = t(mode.value) if chosen is None else f"{chosen}p, {t(mode.value)}"
    if output != "original":
        what += f", {t(LABELS[output]).split(' (')[0]}"
    if not heights and not size:
        return t("This website gives no quality or size details for this video.")
    parts.append(t("about {} ({})").format(format_size(size), what) if size
                 else t("size unknown ({})").format(what))
    return " · ".join(parts)


def clashing(items: list[PlaylistItem]) -> list[PlaylistItem]:
    """The videos whose file already exists in their folder, with the same name
    and format (for Original, any extension counts)."""
    return [i for i in items
            if name_in_use(i.folder, i.name, extension(i.output))]


def resolve_clashes(items: list[PlaylistItem], choice: str) -> list[PlaylistItem]:
    """Apply the person's choice for the clashing videos: "rename" keeps them
    (they get a number when they start), "overwrite" marks them to replace the
    old file, "skip" leaves them out."""
    clash = {i.position for i in clashing(items)}
    if choice == "skip":
        return [i for i in items if i.position not in clash]
    if choice == "overwrite":
        return [replace(i, overwrite=True) if i.position in clash else i
                for i in items]
    return list(items)


def minutes_text(count: int, gap_seconds: int) -> str | None:
    """"About 18 minutes ..." for a long selection; None for a short one."""
    if count <= BIG_LIST or gap_seconds <= 0:
        return None
    minutes = math.ceil(count * gap_seconds / 60)
    return t("About {} minutes of waiting in total, because of the {} s wait "
             "between downloads (plus the downloads themselves)."
             ).format(minutes, gap_seconds)
