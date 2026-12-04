"""Search and filters for the Downloads list. No UI code, so it can be tested.

Rules (approved for 5C):
- The search text looks in the title, the file name, the website name and the
  playlist name and the playlist's folder name.
- Each filter group (website, status, type, file format) lets a row through
  when it matches ANY chosen value of that group; every active group must let
  it through, and so must the search text.
- Unfinished rows stay visible whatever the filters say (unless the person
  turns that off). A row that causes a queue warning (such as a 429) is always
  visible, because its warning card is on the screen anyway.
"""

from dataclasses import dataclass, field

from app.core.manager import DownloadManager
from app.core.models import DownloadRecord, RecordState
from app.sites.info import website

COMPLETE = "Complete"
MISSING = "File not found"
DOWNLOADING = "Downloading"
WAITING = "Waiting"
ON_HOLD = "On hold"
PAUSED = "Paused"
ERROR = "Error"
STATUSES = (DOWNLOADING, WAITING, ON_HOLD, PAUSED, ERROR, COMPLETE, MISSING)


def status_group(record: DownloadRecord, manager: DownloadManager,
                 missing: bool = False) -> str:
    """The row's status as one of the filter choices."""
    if not record.is_unfinished:
        return MISSING if missing else COMPLETE
    if record.id == manager.active_id:
        return DOWNLOADING
    if manager.is_waiting(record.id):
        return ON_HOLD if manager.hold_for(record) is not None else WAITING
    if manager.retry_waiting(record.id):
        return WAITING
    return ERROR if record.state is RecordState.ERROR else PAUSED


def file_format(record: DownloadRecord) -> str | None:
    """"webm", "mp4"...: known once the file exists."""
    if record.file_path is None or not record.file_path.suffix:
        return None
    return record.file_path.suffix.lstrip(".").casefold()


def site_name(record: DownloadRecord) -> str:
    return website(record.request.url)[1]


def type_name(record: DownloadRecord) -> str:
    return record.request.mode.value


@dataclass
class RecordFilter:
    text: str = ""
    sites: set[str] = field(default_factory=set)
    statuses: set[str] = field(default_factory=set)
    types: set[str] = field(default_factory=set)
    formats: set[str] = field(default_factory=set)
    keep_unfinished: bool = True

    @property
    def groups_on(self) -> int:
        """How many filter groups have a choice (the search text is separate)."""
        return sum(bool(g) for g in
                   (self.sites, self.statuses, self.types, self.formats))

    @property
    def is_active(self) -> bool:
        return bool(self.text.strip()) or self.groups_on > 0

    def clear(self) -> None:
        """Remove the search and the choices; the keep-visible box stays."""
        self.text = ""
        self.sites.clear()
        self.statuses.clear()
        self.types.clear()
        self.formats.clear()

    def matches(self, record: DownloadRecord, manager: DownloadManager,
                missing: bool = False) -> bool:
        """Does the search text and every active group let the row through?"""
        needle = self.text.strip().casefold()
        if needle:
            haystack = " ".join((record.title, record.file_name,
                                 record.request.name or "", site_name(record),
                                 record.playlist_title or "",
                                 record.request.folder.name
                                 if record.playlist_id else ""))
            if needle not in haystack.casefold():
                return False
        if self.sites and site_name(record) not in self.sites:
            return False
        if self.statuses and status_group(record, manager, missing) not in self.statuses:
            return False
        if self.types and type_name(record) not in self.types:
            return False
        if self.formats and file_format(record) not in self.formats:
            return False
        return True

    def shows(self, record: DownloadRecord, manager: DownloadManager,
              missing: bool = False) -> bool:
        """Is the row in the list?"""
        if not self.is_active:
            return True
        if self.causes_warning(record, manager):
            return True
        if self.keep_unfinished and record.is_unfinished:
            return True
        return self.matches(record, manager, missing)

    @staticmethod
    def causes_warning(record: DownloadRecord, manager: DownloadManager) -> bool:
        return any(hold.record_id == record.id and manager.waiting_on(hold)
                   for hold in manager.active_holds())


def options(records: list[DownloadRecord], manager: DownloadManager,
            missing: set[int]) -> dict[str, list[str]]:
    """The choices to offer: only values that exist in the list."""
    sites = sorted({site_name(r) for r in records}, key=str.casefold)
    present = {status_group(r, manager, r.id in missing) for r in records}
    types = sorted({type_name(r) for r in records})
    formats = sorted({f for r in records if (f := file_format(r))})
    return {"sites": sites,
            "statuses": [s for s in STATUSES if s in present],
            "types": types, "formats": formats}
